"""Score a batch_ingest report against the synthetic corpus' ground truth.

    python demo/eval_bulk.py docs/demo/bulk_run.json
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def main() -> None:
    report = json.loads(Path(sys.argv[1]).read_text(encoding="utf-8"))
    truth = json.loads((ROOT / "demo" / "receipts_bulk" / "ground_truth.json").read_text(encoding="utf-8"))
    rows = [r for r in report["results"] if r["status"] == "saved" and r["file"] in truth]
    checks = {"merchant": 0, "total": 0, "category": 0, "blank_tip_flagged": 0}
    blank = 0
    misses = []
    for r in rows:
        t = truth[r["file"]]
        ok_m = r["merchant"].casefold() == t["merchant"].casefold()
        ok_t = abs(r["total"] - t["total"]) <= 0.02
        ok_c = r["category"] == t["category"]
        checks["merchant"] += ok_m
        checks["total"] += ok_t
        checks["category"] += ok_c
        if t["tip_blank"]:
            blank += 1
            checks["blank_tip_flagged"] += "tip" in r["missing"]
        if not (ok_m and ok_t and ok_c):
            misses.append({"file": r["file"], "got": [r["merchant"], r["total"], r["category"]],
                           "want": [t["merchant"], t["total"], t["category"]]})
    n = len(rows)
    result = {
        "receipts_scored": n,
        "merchant_accuracy": round(checks["merchant"] / n, 3),
        "total_accuracy_within_2c": round(checks["total"] / n, 3),
        "category_accuracy": round(checks["category"] / n, 3),
        "blank_tip_recall": round(checks["blank_tip_flagged"] / blank, 3) if blank else None,
        "misses": misses,
    }
    print(json.dumps(result, indent=2))
    out = Path(sys.argv[1]).with_name("bulk_eval.json")
    out.write_text(json.dumps(result, indent=2), encoding="utf-8")


if __name__ == "__main__":
    main()
