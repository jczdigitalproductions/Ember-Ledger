"""Run Muse Ember over a whole folder of receipts — the "shoebox" job.

Posts every JPG/PNG/WEBP/HEIC/PDF in a folder (recursively) to a running Ember
Ledger API with bounded concurrency, then prints throughput and exact spend
from the server's token trace.

    python scripts/batch_ingest.py ../demo/receipts --concurrency 8
    python scripts/batch_ingest.py D:/scans --api http://127.0.0.1:8001 --max-spend 1.00
"""

from __future__ import annotations

import argparse
import asyncio
import json
import time
from pathlib import Path

import httpx

EXTENSIONS = {".jpg", ".jpeg", ".png", ".webp", ".heic", ".pdf"}
MIME = {".pdf": "application/pdf", ".png": "image/png", ".webp": "image/webp", ".heic": "image/heic"}


async def ingest(path: Path, client: httpx.AsyncClient, api: str, gate: asyncio.Semaphore, stop: asyncio.Event):
    async with gate:
        if stop.is_set():
            return {"file": path.name, "status": "skipped (spend cap)"}
        started = time.perf_counter()
        with path.open("rb") as handle:
            response = await client.post(
                f"{api}/api/expenses/extract",
                files={"file": (path.name, handle.read(), MIME.get(path.suffix.lower(), "image/jpeg"))},
            )
        seconds = time.perf_counter() - started
        body = response.json() if response.headers.get("content-type", "").startswith("application/json") else {}
        if response.status_code == 201:
            trace = body.get("ai_trace") or {}
            result = {
                "file": path.name, "status": "saved", "merchant": body["merchant"], "category": body["category"],
                "total": body["total"], "deductible": body["deductible_amount"],
                "missing": [item["field"] for item in body["missing"]],
                "tokens": trace.get("input_tokens", 0) + trace.get("output_tokens", 0),
                "cost_usd": trace.get("cost_usd", 0), "seconds": round(seconds, 1),
            }
        elif response.status_code == 409:
            result = {"file": path.name, "status": "duplicate — skipped, no model call"}
        else:
            detail = body.get("detail") if isinstance(body, dict) else None
            result = {"file": path.name, "status": f"error {response.status_code}: {detail}"}
            if response.status_code == 402:
                stop.set()
        print(json.dumps(result, ensure_ascii=False), flush=True)
        return result


async def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("folder", type=Path)
    parser.add_argument("--api", default="http://127.0.0.1:8001")
    parser.add_argument("--concurrency", type=int, default=6)
    parser.add_argument("--max-spend", type=float, default=None, help="stop scheduling new files past this USD")
    parser.add_argument("--report", type=Path, default=None, help="write a JSON report here")
    args = parser.parse_args()

    files = sorted(p for p in args.folder.rglob("*") if p.suffix.lower() in EXTENSIONS)
    if not files:
        raise SystemExit(f"No receipts found in {args.folder}")
    async with httpx.AsyncClient(timeout=180) as client:
        before = (await client.get(f"{args.api}/api/usage", params={"recent": 0})).json()
        gate, stop = asyncio.Semaphore(args.concurrency), asyncio.Event()

        async def watch_spend():
            while args.max_spend is not None and not stop.is_set():
                now = (await client.get(f"{args.api}/api/usage", params={"recent": 0})).json()
                if now["spent_usd"] - before["spent_usd"] >= args.max_spend:
                    stop.set()
                await asyncio.sleep(1)

        watcher = asyncio.create_task(watch_spend())
        started = time.perf_counter()
        results = await asyncio.gather(*(ingest(p, client, args.api, gate, stop) for p in files))
        elapsed = time.perf_counter() - started
        stop.set()
        watcher.cancel()
        after = (await client.get(f"{args.api}/api/usage", params={"recent": 0})).json()

    saved = [r for r in results if r["status"] == "saved"]
    spent = after["spent_usd"] - before["spent_usd"]
    calls = after["calls"] - before["calls"]
    report = {
        "files": len(files),
        "saved": len(saved),
        "duplicates_skipped": sum(r["status"].startswith("duplicate") for r in results),
        "errors": [r for r in results if r["status"].startswith("error")],
        "needs_detail": sum(bool(r.get("missing")) for r in saved),
        "model_calls": calls,
        "input_tokens": after["input_tokens"] - before["input_tokens"],
        "output_tokens": after["output_tokens"] - before["output_tokens"],
        "spent_usd": round(spent, 6),
        "usd_per_receipt": round(spent / len(saved), 6) if saved else None,
        "receipts_per_dollar": int(len(saved) / spent) if spent else None,
        "wall_seconds": round(elapsed, 1),
        "receipts_per_minute": round(len(saved) / elapsed * 60, 1) if elapsed else None,
        "deductible_found_usd": round(sum(r["deductible"] for r in saved), 2),
    }
    print("\n" + json.dumps(report, indent=2))
    if args.report:
        args.report.write_text(json.dumps({"summary": report, "results": results}, indent=2), encoding="utf-8")


if __name__ == "__main__":
    asyncio.run(main())
