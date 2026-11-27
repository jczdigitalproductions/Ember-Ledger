"""Render the Muse Ember prompt/token trace as Markdown proof of usage.

    python scripts/export_trace.py                       # -> ../docs/TOKEN_TRACE.md
    python scripts/export_trace.py --out trace.md

Reads backend/traces/muse_trace.jsonl (or MUSE_TRACE_PATH) and the prompt
files in backend/traces/prompts/, and copies both next to the Markdown output
so the evidence is self-contained in the repository.
"""

from __future__ import annotations

import argparse
import json
import shutil
import sys
from pathlib import Path

BACKEND = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(BACKEND))

from lib import usage  # noqa: E402


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--out", type=Path, default=BACKEND.parent / "docs" / "TOKEN_TRACE.md")
    args = parser.parse_args()

    trace = usage.trace_path()
    rows = usage._read_sync()
    if not rows:
        raise SystemExit(f"No trace rows in {trace}")
    out_dir = args.out.parent
    (out_dir / "trace").mkdir(parents=True, exist_ok=True)
    shutil.copyfile(trace, out_dir / "trace" / "muse_trace.jsonl")
    prompts = sorted({row["prompt_id"] for row in rows})
    for prompt in prompts:
        source = trace.parent / "prompts" / f"{prompt}.txt"
        if source.exists():
            shutil.copyfile(source, out_dir / "trace" / f"prompt_{prompt}.txt")

    spent = sum(r["cost_usd"] for r in rows)
    tokens_in = sum(r["input_tokens"] for r in rows)
    tokens_out = sum(r["output_tokens"] for r in rows)
    reasoning = sum(r["reasoning_tokens"] for r in rows)
    ok = [r for r in rows if r["status"] == 200]
    by_task: dict[str, list[dict]] = {}
    for row in rows:
        by_task.setdefault(row["task"], []).append(row)

    lines = [
        "# Muse Ember prompt / token trace",
        "",
        "Proof of usage for the Meta Muse Ember Hackathon. Every model call made by Ember Ledger is",
        "appended by `backend/lib/usage.py` to `muse_trace.jsonl`; this page is generated from that file",
        "by `backend/scripts/export_trace.py`. Cost uses published `muse-ember-1.0` standard pricing",
        "($0.10 / 1M input, $0.004 / 1M cached input, $0.50 / 1M output, <=200K-token tier).",
        "",
        "## Totals",
        "",
        "| Metric | Value |",
        "| --- | ---: |",
        f"| Model calls | {len(rows)} ({len(ok)} succeeded) |",
        f"| Input tokens | {tokens_in:,} |",
        f"| Output tokens (incl. reasoning) | {tokens_out:,} |",
        f"| Reasoning tokens | {reasoning:,} |",
        f"| **Total spend** | **${spent:.4f}** of the $10.00 credit |",
        f"| Average cost per call | ${spent / len(rows):.6f} |",
        f"| Calls per dollar at this rate | {int(len(rows) / spent):,} |" if spent else "| Calls per dollar | n/a |",
        f"| Window | {rows[0]['ts']} → {rows[-1]['ts']} |",
        "",
        "## By task",
        "",
        "| Task | Calls | Input tok | Output tok | Spend |",
        "| --- | ---: | ---: | ---: | ---: |",
    ]
    for task, items in sorted(by_task.items()):
        lines.append(
            f"| {task} | {len(items)} | {sum(r['input_tokens'] for r in items):,} | "
            f"{sum(r['output_tokens'] for r in items):,} | ${sum(r['cost_usd'] for r in items):.5f} |"
        )
    lines += [
        "",
        "## Prompts",
        "",
        *[f"- `{p}` → [trace/prompt_{p}.txt](trace/prompt_{p}.txt)" for p in prompts],
        "",
        "## Every call",
        "",
        "| # | Time (UTC) | Task | Source | Prompt | Effort | Status | In | Out | Reasoning | ms | Cost USD | Response ID |",
        "| ---: | --- | --- | --- | --- | --- | ---: | ---: | ---: | ---: | ---: | ---: | --- |",
    ]
    for index, r in enumerate(rows, 1):
        lines.append(
            f"| {index} | {r['ts'][:19].replace('T', ' ')} | {r['task']} | {r['source']} | `{r['prompt_id']}` | "
            f"{r['reasoning_effort']} | {r['status']} | {r['input_tokens']:,} | {r['output_tokens']:,} | "
            f"{r['reasoning_tokens']:,} | {r['latency_ms']:,} | {r['cost_usd']:.6f} | `{r.get('response_id') or '-'}` |"
        )
    lines += ["", f"Raw machine-readable trace: [trace/muse_trace.jsonl](trace/muse_trace.jsonl)", ""]
    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_text("\n".join(lines), encoding="utf-8")
    print(f"wrote {args.out} ({len(rows)} calls, ${spent:.4f})")


if __name__ == "__main__":
    main()
