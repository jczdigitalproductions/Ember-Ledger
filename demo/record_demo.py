"""Drive the live app with real Muse Ember calls and record a captioned video.

Prereqs: API on :8001 (with MODEL_API_KEY), Vite on :3000, `pip install playwright`,
`python -m playwright install ffmpeg`, and Google Chrome installed.

    python demo/record_demo.py   # -> docs/demo/ember-ledger-demo.webm + chapters.json
"""

from __future__ import annotations

import json
import re
import shutil
import time
from pathlib import Path

from playwright.sync_api import Page, expect, sync_playwright

ROOT = Path(__file__).resolve().parents[1]
RECEIPTS = sorted((ROOT / "demo" / "receipts").iterdir())
MEMO = ROOT / "demo" / "voice" / "copper_kettle_memo.wav"
OUT = ROOT / "docs" / "demo"
APP = "http://localhost:3000/"
SIZE = {"width": 1440, "height": 900}

CAPTION_JS = """(text) => {
  let el = document.getElementById('demo-caption');
  if (!el) {
    el = document.createElement('div');
    el.id = 'demo-caption';
    el.style.cssText = 'position:fixed;left:50%;bottom:26px;transform:translateX(-50%);z-index:9999;max-width:780px;' +
      'padding:12px 18px;border-radius:10px;background:#1c1917ee;color:#fff;font:600 16px/1.45 Manrope Variable,sans-serif;' +
      'box-shadow:0 10px 30px #0004;text-align:center;pointer-events:none;transition:opacity .25s';
    document.body.appendChild(el);
  }
  el.textContent = text;
  el.style.opacity = text ? '1' : '0';
}"""


class Director:
    def __init__(self, page: Page):
        self.page, self.start, self.chapters = page, time.monotonic(), []

    def scene(self, title: str, caption: str, hold: float = 0):
        self.chapters.append({"t": round(time.monotonic() - self.start, 1), "title": title, "caption": caption})
        self.page.evaluate(CAPTION_JS, caption)
        if hold:
            self.page.wait_for_timeout(int(hold * 1000))


def row(page: Page, merchant: str):
    return page.locator("article.ledger-item").filter(has_text=re.compile(merchant, re.I)).first


def main() -> None:
    OUT.mkdir(parents=True, exist_ok=True)
    raw = OUT / "_raw"
    with sync_playwright() as pw:
        browser = pw.chromium.launch(channel="chrome", headless=True)
        context = browser.new_context(viewport=SIZE, record_video_dir=str(raw), record_video_size=SIZE)
        page = context.new_page()
        d = Director(page)
        page.goto(APP)
        page.wait_for_selector("[data-testid=ledger-row-1]")
        d.scene("Intro", "Ember Ledger — a shoebox of receipts in, an audit-ready tax ledger out. Every read is a Muse Ember call.", 4.5)

        d.scene("Batch intake", "Dropping 16 messy receipts at once: photos, scanned PDFs, a rotated & crumpled one, and an exact re-scan.", 1.5)
        page.get_by_test_id("receipt-input").set_input_files([str(p) for p in RECEIPTS])
        page.wait_for_timeout(2500)
        d.scene("Batch intake", "4 parallel Muse Ember calls (muse-ember-1.0, reasoning: low) — structured JSON straight into the ledger.")
        expect(page.locator(".toast")).to_contain_text("receipts read by Muse Ember", timeout=300_000)
        d.scene("Results", "Done. The identical re-scan was caught by file hash before any model call — no tokens spent on it.", 4)

        page.locator(".ledger-section").scroll_into_view_if_needed()
        d.scene("Ledger", "Each receipt is categorized with its IRC rule and deductible %. Rows that still need a detail are flagged.", 4)

        kettle = row(page, "copper kettle")
        kettle.scroll_into_view_if_needed()
        kettle.get_by_role("button", name=re.compile("Show work")).click()
        page.wait_for_timeout(600)
        kettle.scroll_into_view_if_needed()
        d.scene("Show work", "Copper Kettle: the health-mandate surcharge is split out, the blank tip line is noticed, and the math is shown.", 5)
        d.scene("Trace", "Every entry carries its own token trace: response ID, tokens, reasoning tokens, cost, latency.", 4)

        kettle.get_by_role("button", name=re.compile("Complete")).click()
        page.wait_for_timeout(700)
        kettle.scroll_into_view_if_needed()
        d.scene("Voice memo", "Missing: tip, business purpose, attendees. Instead of typing — a voice memo goes to Muse Ember as audio.", 3.5)
        kettle.get_by_test_id("voice-memo-input").set_input_files(str(MEMO))
        expect(page.locator(".toast")).to_contain_text("Heard you", timeout=120_000)
        page.wait_for_timeout(500)
        kettle = row(page, "copper kettle")
        kettle.scroll_into_view_if_needed()
        d.scene("Voice memo", "Transcribed and applied: purpose, attendees and the $12 tip. Total and 50% meal deduction recalculated.", 6)

        mesa = row(page, "mesa verde")
        mesa.scroll_into_view_if_needed()
        mesa.get_by_role("button", name=re.compile("Show work")).click()
        page.wait_for_timeout(600)
        mesa.scroll_into_view_if_needed()
        d.scene("Edge cases", "Party-of-8 dinner: the auto-gratuity is a surcharge line, not a missing tip — the total reconciles to the print.", 5)

        page.get_by_role("button", name=re.compile("Needs a detail")).last.click()
        page.locator(".ledger-section").scroll_into_view_if_needed()
        d.scene("Triage", "One click shows only what still needs a human: the to-do list for tax time.", 4)
        page.get_by_role("button", name=re.compile("Needs a detail")).last.click()

        page.evaluate("window.scrollTo({top: 0, behavior: 'smooth'})")
        page.reload()
        page.wait_for_selector("[data-testid=muse-spend]")
        d.scene("Spend", "Total Muse Ember spend for this whole session is shown live in the header — fractions of a cent per receipt.", 5)
        page.locator(".summary-card").scroll_into_view_if_needed()
        d.scene("Handoff", "Running deduction, estimated tax savings, and a one-click audit packet (CSV + originals) for the accountant.", 5)
        d.scene("End", "", 0.8)

        video_path = Path(page.video.path())
        context.close()
        browser.close()

    shutil.move(str(video_path), OUT / "ember-ledger-demo.webm")
    shutil.rmtree(raw, ignore_errors=True)
    (OUT / "chapters.json").write_text(json.dumps(d.chapters, indent=2), encoding="utf-8")
    print("video:", OUT / "ember-ledger-demo.webm", "chapters:", len(d.chapters))


if __name__ == "__main__":
    main()
