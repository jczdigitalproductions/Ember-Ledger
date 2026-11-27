"""Prompt/token trace and spend accounting for every Muse Ember call.

Each call appends one JSON line to ``MUSE_TRACE_PATH`` (default
``backend/traces/muse_trace.jsonl``). Prompts are stored once by content hash
under ``traces/prompts/`` so the trace proves exactly what was sent without
repeating the prompt text (or any receipt content) on every line.
"""

from __future__ import annotations

import asyncio
import hashlib
import json
import os
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

BACKEND = Path(__file__).resolve().parents[1]

# Muse Ember standard-mode pricing, USD per 1M tokens (<=200K input tier / >200K tier).
PRICE = {
    "input": (0.10, 0.30),
    "cached_input": (0.004, 0.012),
    "output": (0.50, 1.50),
}
LONG_CONTEXT_THRESHOLD = 200_000

_lock = asyncio.Lock()


def trace_path() -> Path:
    path = Path(os.getenv("MUSE_TRACE_PATH", BACKEND / "traces" / "muse_trace.jsonl"))
    return path if path.is_absolute() else BACKEND / path


def budget_usd() -> float:
    try:
        return float(os.getenv("MUSE_BUDGET_USD", "10"))
    except ValueError:
        return 10.0


def cost_usd(usage: dict[str, Any] | None) -> float:
    if not usage:
        return 0.0
    input_tokens = int(usage.get("input_tokens") or 0)
    cached = int((usage.get("input_tokens_details") or {}).get("cached_tokens") or 0)
    output_tokens = int(usage.get("output_tokens") or 0)
    tier = 1 if input_tokens > LONG_CONTEXT_THRESHOLD else 0
    return (
        (input_tokens - cached) * PRICE["input"][tier]
        + cached * PRICE["cached_input"][tier]
        + output_tokens * PRICE["output"][tier]
    ) / 1_000_000


def prompt_id(prompt: str) -> str:
    digest = hashlib.sha256(prompt.encode()).hexdigest()[:12]
    path = trace_path().parent / "prompts" / f"{digest}.txt"
    if not path.exists():
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(prompt, encoding="utf-8")
    return digest


def _read_sync() -> list[dict[str, Any]]:
    path = trace_path()
    if not path.exists():
        return []
    rows = []
    with path.open(encoding="utf-8") as file:
        for line in file:
            line = line.strip()
            if line:
                try:
                    rows.append(json.loads(line))
                except json.JSONDecodeError:
                    continue
    return rows


def _append_sync(row: dict[str, Any]) -> None:
    path = trace_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("a", encoding="utf-8") as file:
        file.write(json.dumps(row, ensure_ascii=False) + "\n")


async def record(
    *,
    task: str,
    source: str,
    source_sha256: str,
    prompt_hash: str,
    effort: str,
    status: int,
    latency_ms: int,
    attempts: int,
    response_id: str | None,
    usage: dict[str, Any] | None,
    error: str | None = None,
) -> dict[str, Any]:
    usage = usage or {}
    row = {
        "ts": datetime.now(timezone.utc).isoformat(timespec="milliseconds"),
        "model": "muse-ember-1.0",
        "task": task,
        "source": source,
        "source_sha256": source_sha256[:16],
        "prompt_id": prompt_hash,
        "reasoning_effort": effort,
        "status": status,
        "attempts": attempts,
        "latency_ms": latency_ms,
        "response_id": response_id,
        "input_tokens": int(usage.get("input_tokens") or 0),
        "cached_tokens": int((usage.get("input_tokens_details") or {}).get("cached_tokens") or 0),
        "output_tokens": int(usage.get("output_tokens") or 0),
        "reasoning_tokens": int((usage.get("output_tokens_details") or {}).get("reasoning_tokens") or 0),
        "cost_usd": round(cost_usd(usage), 8),
        **({"error": error} if error else {}),
    }
    async with _lock:
        await asyncio.to_thread(_append_sync, row)
    return row


async def rows() -> list[dict[str, Any]]:
    async with _lock:
        return await asyncio.to_thread(_read_sync)


async def spent_usd() -> float:
    return sum(float(row.get("cost_usd") or 0) for row in await rows())


async def summary(recent: int = 25) -> dict[str, Any]:
    items = await rows()
    ok = [row for row in items if row.get("status") == 200]
    by_task: dict[str, dict[str, float]] = {}
    for row in items:
        bucket = by_task.setdefault(row.get("task", "other"), {"calls": 0, "cost_usd": 0.0, "tokens": 0})
        bucket["calls"] += 1
        bucket["cost_usd"] = round(bucket["cost_usd"] + float(row.get("cost_usd") or 0), 8)
        bucket["tokens"] += int(row.get("input_tokens") or 0) + int(row.get("output_tokens") or 0)
    spent = sum(float(row.get("cost_usd") or 0) for row in items)
    latencies = sorted(int(row.get("latency_ms") or 0) for row in ok)
    return {
        "model": "muse-ember-1.0",
        "calls": len(items),
        "successful_calls": len(ok),
        "input_tokens": sum(int(row.get("input_tokens") or 0) for row in items),
        "cached_tokens": sum(int(row.get("cached_tokens") or 0) for row in items),
        "output_tokens": sum(int(row.get("output_tokens") or 0) for row in items),
        "reasoning_tokens": sum(int(row.get("reasoning_tokens") or 0) for row in items),
        "spent_usd": round(spent, 6),
        "budget_usd": budget_usd(),
        "avg_cost_per_call_usd": round(spent / len(items), 8) if items else 0,
        "p50_latency_ms": latencies[len(latencies) // 2] if latencies else 0,
        "calls_per_dollar": int(len(items) / spent) if spent else 0,
        "by_task": by_task,
        "recent": items[-recent:][::-1],
    }
