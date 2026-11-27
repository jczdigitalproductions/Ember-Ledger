"""Build docs/demo/index.html — the replay page for the recorded live demo.

Bakes in the chapters from record_demo.py, the scale-run report from
batch_ingest.py, the accuracy eval, and the Muse Ember trace totals, so the
page works from GitHub Pages or straight from disk (file://) with no fetches.

    python demo/build_replay.py
"""

from __future__ import annotations

import html
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
DEMO = ROOT / "docs" / "demo"
sys.path.insert(0, str(ROOT / "backend"))

from lib import usage  # noqa: E402


def vtt_time(seconds: float) -> str:
    minutes, sec = divmod(max(seconds, 0), 60)
    return f"00:{int(minutes):02d}:{sec:06.3f}"


def main() -> None:
    chapters = [c for c in json.loads((DEMO / "chapters.json").read_text(encoding="utf-8")) if c["caption"]]
    bulk = json.loads((DEMO / "bulk_run.json").read_text(encoding="utf-8"))["summary"]
    evaluation = json.loads((DEMO / "bulk_eval.json").read_text(encoding="utf-8"))
    rows = usage._read_sync()
    spent = sum(r["cost_usd"] for r in rows)
    tokens = sum(r["input_tokens"] + r["output_tokens"] for r in rows)

    cues = ["WEBVTT", ""]
    for index, chapter in enumerate(chapters):
        end = chapters[index + 1]["t"] if index + 1 < len(chapters) else chapter["t"] + 6
        cues += [f"{vtt_time(chapter['t'])} --> {vtt_time(end)}", chapter["caption"], ""]
    (DEMO / "captions.vtt").write_text("\n".join(cues), encoding="utf-8")

    chapter_items = "\n".join(
        f'<li><button data-t="{c["t"]}"><span class="t">{int(c["t"] // 60)}:{int(c["t"] % 60):02d}</span>'
        f'<span><b>{html.escape(c["title"])}</b>{html.escape(c["caption"])}</span></button></li>'
        for c in chapters
    )
    stat = lambda label, value, note="": (  # noqa: E731
        f'<div class="stat"><span>{label}</span><strong>{value}</strong>{f"<small>{note}</small>" if note else ""}</div>'
    )
    page = f"""<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>Ember Ledger — live demo replay (Muse Ember)</title>
<style>
  :root {{ --paper:#f9f8f5; --panel:#fff; --ink:#1c1917; --muted:#716c65; --line:#e7e5e4; --green:#0f766e; --green-dark:#115e59; --terra:#c2410c;
    --sans: "Manrope", "Segoe UI", system-ui, -apple-system, sans-serif; --mono: "JetBrains Mono", ui-monospace, "Cascadia Mono", Consolas, monospace; }}
  @media (prefers-color-scheme: dark) {{ :root {{ --paper:#161412; --panel:#1f1c19; --ink:#f2efe9; --muted:#a8a29e; --line:#34302b; --green:#2dd4bf; --green-dark:#5eead4; }} }}
  * {{ box-sizing: border-box; }}
  body {{ margin:0; background:var(--paper); color:var(--ink); font:15px/1.55 var(--sans); }}
  main {{ max-width:1240px; margin:0 auto; padding:32px 24px 56px; }}
  header {{ display:flex; flex-wrap:wrap; align-items:end; justify-content:space-between; gap:16px; margin-bottom:22px; }}
  .eyebrow {{ margin:0 0 6px; color:var(--green-dark); font:600 12px var(--mono); letter-spacing:.08em; }}
  h1 {{ margin:0; font-size:clamp(26px,3.4vw,38px); line-height:1.15; letter-spacing:-.035em; text-wrap:balance; }}
  header p {{ margin:8px 0 0; max-width:640px; color:var(--muted); }}
  header a {{ color:var(--green-dark); font-weight:600; }}
  .layout {{ display:grid; grid-template-columns:minmax(0,1fr) 340px; gap:20px; align-items:start; }}
  .player {{ overflow:hidden; border:1px solid var(--line); border-radius:12px; background:#000; }}
  video {{ display:block; width:100%; aspect-ratio:1440/900; }}
  video::cue {{ font:600 15px var(--sans); background:#1c1917e6; }}
  .chapters {{ margin:0; padding:6px; list-style:none; border:1px solid var(--line); border-radius:12px; background:var(--panel); max-height:min(70vh,640px); overflow:auto; }}
  .chapters button {{ display:grid; grid-template-columns:44px 1fr; gap:8px; width:100%; padding:9px 10px; border:0; border-radius:8px; background:none; color:inherit; font:inherit; font-size:13px; text-align:left; cursor:pointer; }}
  .chapters button:hover, .chapters button:focus-visible {{ background:color-mix(in srgb, var(--green) 9%, transparent); outline:none; }}
  .chapters button.active {{ background:color-mix(in srgb, var(--green) 14%, transparent); }}
  .chapters .t {{ color:var(--muted); font:500 12px var(--mono); padding-top:2px; }}
  .chapters b {{ display:block; font-size:13px; }}
  .chapters span span {{ color:var(--muted); }}
  h2 {{ margin:36px 0 12px; font-size:20px; letter-spacing:-.02em; }}
  .stats {{ display:grid; grid-template-columns:repeat(auto-fit,minmax(170px,1fr)); gap:10px; }}
  .stat {{ padding:14px 16px; border:1px solid var(--line); border-radius:10px; background:var(--panel); }}
  .stat span {{ display:block; color:var(--muted); font-size:12px; }}
  .stat strong {{ display:block; margin-top:4px; font:700 22px var(--mono); letter-spacing:-.03em; font-variant-numeric:tabular-nums; }}
  .stat small {{ display:block; margin-top:3px; color:var(--muted); font-size:12px; }}
  .note {{ margin:12px 0 0; color:var(--muted); font-size:13px; max-width:820px; }}
  .note code {{ font:12px var(--mono); }}
  footer {{ margin-top:36px; padding-top:16px; border-top:1px solid var(--line); color:var(--muted); font-size:13px; }}
  @media (max-width: 900px) {{ .layout {{ grid-template-columns:1fr; }} .chapters {{ max-height:none; }} }}
</style>
</head>
<body>
<main>
  <header>
    <div>
      <p class="eyebrow">MUSE EMBER HACKATHON · LIVE DEMO REPLAY</p>
      <h1>Ember Ledger: a shoebox of receipts → an audit-ready tax ledger</h1>
      <p>Recorded against the running app with real <code>muse-ember-1.0</code> calls — no mocks. Click a chapter to jump. Captions are burned in (a text track is also available).</p>
    </div>
    <p><a href="../TOKEN_TRACE.md">Full prompt/token trace →</a></p>
  </header>

  <div class="layout">
    <div class="player">
      <video id="video" controls playsinline preload="metadata">
        <source src="ember-ledger-demo.webm" type="video/webm">
        <track kind="captions" src="captions.vtt" srclang="en" label="English">
        Your browser cannot play WebM video. <a href="ember-ledger-demo.webm">Download the recording</a>.
      </video>
    </div>
    <ol class="chapters" aria-label="Chapters">
{chapter_items}
    </ol>
  </div>

  <h2>Scale run: {bulk["files"]} receipts through the batch CLI</h2>
  <div class="stats">
    {stat("Receipts saved", f'{bulk["saved"]}/{bulk["files"]}', f'{len(bulk["errors"])} errors')}
    {stat("Muse Ember spend", f'${bulk["spent_usd"]:.4f}', f'${bulk["usd_per_receipt"]:.6f} per receipt')}
    {stat("Receipts per dollar", f'{bulk["receipts_per_dollar"]:,}', "at measured cost")}
    {stat("Throughput", f'{bulk["receipts_per_minute"]:.0f}/min', f'{bulk["wall_seconds"]:.0f}s wall clock, 8 parallel')}
    {stat("Total accuracy", f'{evaluation["total_accuracy_within_2c"]:.0%}', "within 2¢ of ground truth")}
    {stat("Merchant accuracy", f'{evaluation["merchant_accuracy"]:.0%}', "exact match")}
    {stat("Category accuracy", f'{evaluation["category_accuracy"]:.1%}', "misses: parking/rail as vehicle vs travel")}
    {stat("Blank tip caught", f'{evaluation["blank_tip_recall"]:.0%}', "flagged for the owner")}
  </div>
  <p class="note">Corpus: synthetic receipts from <code>demo/make_receipts.py</code> (fictional merchants, JPG/PNG/scanned PDF, some rotated or crumpled) with a ground-truth manifest; scored by <code>demo/eval_bulk.py</code>. Every category miss was between two 100%-deductible categories, so deduction amounts were unaffected.</p>

  <h2>Whole project spend so far</h2>
  <div class="stats">
    {stat("Model calls", f"{len(rows):,}", "receipts + voice memos")}
    {stat("Tokens", f"{tokens:,}", "input + output (incl. reasoning)")}
    {stat("Spent", f"${spent:.4f}", "of the $10.00 credit")}
    {stat("Budget used", f"{spent / 10:.2%}", "enforced by MUSE_BUDGET_USD")}
  </div>

  <footer>Ember Ledger · built for the Meta Muse Ember Hackathon. Deduction figures are planning estimates, not tax advice.</footer>
</main>
<script>
  const video = document.getElementById("video");
  const buttons = [...document.querySelectorAll(".chapters button")];
  buttons.forEach((button) => button.addEventListener("click", () => {{ video.currentTime = Number(button.dataset.t); video.play(); }}));
  video.addEventListener("timeupdate", () => {{
    let active = buttons[0];
    for (const button of buttons) if (Number(button.dataset.t) <= video.currentTime + 0.05) active = button;
    buttons.forEach((button) => button.classList.toggle("active", button === active));
  }});
</script>
</body>
</html>
"""
    (DEMO / "index.html").write_text(page, encoding="utf-8")
    print("wrote", DEMO / "index.html")


if __name__ == "__main__":
    main()
