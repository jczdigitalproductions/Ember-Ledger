# Ember Ledger

A shoebox of receipts in, an audit-ready tax ledger out. Drop a whole stack of
receipt photos and PDF invoices; **Muse Ember** reads each one, applies the IRS
rule, shows its math, and asks only for what is missing — which you can answer
with a **voice memo** instead of typing. Then hand your accountant a one-click
audit packet.

### ▶ [Watch the live demo replay](https://jczdigitalproductions.github.io/Ember-Ledger/demo/)

74-second captioned recording of the running app making real `muse-ember-1.0`
calls, with chapters, scale-run results, and spend. (Source:
[`docs/demo/index.html`](docs/demo/index.html) · raw video:
[`docs/demo/ember-ledger-demo.webm`](docs/demo/ember-ledger-demo.webm))

| Built for the Meta Muse Ember Hackathon | |
| --- | --- |
| Scale run | **120 receipts in 39 s for $0.034** — ~3,500 receipts per dollar, 0 errors |
| Accuracy vs. ground truth | totals **100%** (to the cent) · merchants **100%** · blank-tip detection **100%** · category 94.2% |
| Multimodal input | photos (JPG/PNG/WEBP/HEIC), scanned PDF invoices, and **voice memos (audio)** |
| Proof of usage | [`docs/TOKEN_TRACE.md`](docs/TOKEN_TRACE.md) — every call: prompt id, tokens, reasoning tokens, latency, cost, response id |
| Total spend for everything above | **$0.046 of the $10 credit** (152 calls) |

> **Tax notice:** Deductions and tax savings are estimates for planning, not tax
> advice. Confirm eligibility and treatment with a qualified tax professional.

## Hackathon contributions

Built during the Muse Ember Hackathon (see the git history for dates):

- **Muse Ember call layer with a full prompt/token trace** (`backend/lib/usage.py`,
  `backend/lib/muse.py`): every call appends a JSON line with the prompt hash,
  reasoning effort, input/cached/output/reasoning tokens, latency, retries, cost
  in USD, and the API response id. Prompts are stored once by hash. A hard
  **budget guard** (`MUSE_BUDGET_USD`) refuses calls once the trace reaches the
  cap, and 429/5xx responses are retried with backoff that honors `Retry-After`.
- **Spend visibility everywhere**: `GET /api/usage`, `GET /api/usage/trace.jsonl`,
  a live spend chip in the header, and a per-receipt "Read by muse-ember-1.0 ·
  N tokens · $0.0004 · 2.4s" line under *Show work*.
- **Volume intake**: drop any number of receipts — the UI reads them 4 at a time
  with a progress bar; `backend/scripts/batch_ingest.py` runs a whole folder
  with bounded concurrency and a spend cap, and reports cost per receipt and
  throughput. Identical files in flight are de-duplicated before any model call.
- **Voice memos → structured fields** (`POST /api/expenses/{id}/voice-note`):
  record in the browser (encoded to 16 kHz WAV client-side) or upload a WAV/MP3;
  Muse Ember transcribes it and fills business purpose, attendees, and tip, and the
  deduction is recalculated. The transcript is kept on the entry.
- **Extraction fixes found in the live run**: fees printed above the subtotal
  were double-counted as surcharges (false "reconcile" flags) — fixed in the
  prompt and with a deterministic server-side auto-heal; model dates are
  normalized to ISO; MongoDB listing no longer truncates at 1,000 records.
- **Reproducible demo + evaluation** (`demo/`): synthetic receipt corpus with a
  ground-truth manifest (fictional merchants), an accuracy scorer, a Playwright
  script that drives the live app and records the captioned video, and the
  replay page generator.

## Proof of Muse Ember usage

- Human-readable: [`docs/TOKEN_TRACE.md`](docs/TOKEN_TRACE.md)
- Machine-readable: [`docs/trace/muse_trace.jsonl`](docs/trace/muse_trace.jsonl)
  and the exact prompts in [`docs/trace/`](docs/trace/)
- Regenerate after your own runs: `python backend/scripts/export_trace.py`
- Billing-side confirmation from the Meta Model API usage dashboard, filtered to
  `muse-ember-1.0`, all API keys:

  ![Meta Model API usage dashboard filtered to muse-ember-1.0](ember-usage-screenshot.png)

  The dashboard shows **222.2K input tokens (53.2% cache hit) and 114.1K output
  tokens** for the whole project from Nov 21 to Nov 27. That is more than the
  traced 156.6K / 77.5K because it also counts development usage on earlier days,
  before the trace logger existed. At published pricing that is roughly
  **$0.07 in all**, under 1% of the $10 credit.

Cost is computed from the `usage` object of each response at published
`muse-ember-1.0` pricing ($0.10/1M input, $0.004/1M cached input, $0.50/1M
output; long-context tier above 200K input tokens). Three short connectivity
probes made before tracing existed (text, PDF, audio; ~1.2K tokens total, about
$0.0004) are not in the trace. Compare against the Meta Model API console for
the authoritative billed amount.

## Features

- Expense ledger with search, category/year filters, sorting, and missing-detail
  completion.
- Receipt intake powered by the Muse Ember Responses API (`muse-ember-1.0`,
  structured JSON output, `reasoning.effort: low`), with immediate save and no
  review gate. Drop many receipts at once.
- Voice-memo completion: speak the business purpose, attendees, and tip.
- Per-call prompt/token trace, spend chip, and a hard budget guard.
- Original receipt storage in MongoDB GridFS, or local files when MongoDB is
  not configured; receipts can be previewed, downloaded, attached, or replaced.
- Editable receipt details with totals and deductible amounts recalculated from
  subtotal, tax, tip, surcharges, printed totals, and deduction percentage.
- Business meal, entertainment, travel, software, office, and other tax
  categories with explanations of the associated rules.
- Mileage log with date-specific IRS rate estimates and out-of-range warnings.
- Tax-year summaries, tax-savings settings, duplicate detection, and a complete
  CSV/ZIP accountant packet.
- FastAPI backend with MongoDB support and a durable local JSON store for
  development and preview environments without MongoDB.
- React, TypeScript, Vite, and Tailwind CSS frontend.

## Requirements

- Node.js 22 or newer and npm.
- Python 3.12 or newer.
- Optional: MongoDB (with GridFS) for production persistence.
- A `MODEL_API_KEY` from the configured Meta Model API for receipt extraction.

## Run locally

Open two terminals from the project root.

### 1. Start the API

```powershell
cd backend
python -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install -r requirements.txt
if (-not (Test-Path .env)) { Copy-Item .env.example .env }
python -m uvicorn server:app --reload --host 127.0.0.1 --port 8001
```

The API seeds four sample expenses only when the ledger is empty. With
`MONGO_URL` left empty, records are saved to `backend/data.json` and originals
to `backend/receipts/`. To use MongoDB, set `MONGO_URL` and `DB_NAME` in
`backend/.env`; original files are stored in the GridFS `receipts` bucket.

Set `MODEL_API_KEY=your_key` in `backend/.env` to enable receipt extraction
(replace `your_key` with your provider key; do not commit or share it). The
backend uses `backend/lib/muse.py` with the `muse-ember-1.0` Responses API.
Without the key, extraction responds with an explicit configuration error;
existing ledger features remain available.

### 2. Start the frontend

```powershell
cd frontend
npm ci
npm run dev
```

Open <http://localhost:3000>. Vite proxies `/api` requests to the backend at
`http://localhost:8001`.

The interface also renders with no API available: it uses local demo data so a
static preview remains usable. In this mode, changes are held in browser memory
for the current page session.

## API

All endpoints are prefixed with `/api`.

| Method | Endpoint | Purpose |
| --- | --- | --- |
| `GET` | `/status` | API readiness |
| `GET` | `/expenses?year=` | List receipt expenses |
| `POST` | `/expenses` | Create an expense |
| `PATCH` | `/expenses/{id}` | Update an expense |
| `DELETE` | `/expenses/{id}` | Delete an expense |
| `POST` | `/expenses/extract` | Extract and save an uploaded receipt |
| `GET` | `/expenses/{id}/receipt` | View or download an original receipt |
| `POST` | `/expenses/{id}/receipt` | Attach or replace an original |
| `GET` | `/expenses/summary?year=` | Tax and category totals |
| `GET`, `POST` | `/trips` | List or log business mileage |
| `DELETE` | `/trips/{id}` | Remove a mileage trip |
| `GET` | `/trips/rates` | Mileage-rate table and server date |
| `GET`, `PUT` | `/settings/tax` | Read or update tax-savings assumptions |
| `POST` | `/expenses/{id}/voice-note` | Voice memo (WAV/MP3) → purpose, attendees, tip |
| `GET` | `/usage` | Muse Ember calls, tokens, spend, budget |
| `GET` | `/usage/trace.jsonl` | Full prompt/token trace |
| `GET` | `/expenses/export.csv?year=` | Download a CSV tax schedule |
| `GET` | `/expenses/audit-packet.zip?year=` | Download CSV, summary, and receipt originals |

`POST /expenses/extract` and `POST /expenses/{id}/receipt` accept a multipart
`file` field (JPG, PNG, HEIC, WEBP, or PDF; up to 12 MB). Re-uploading the
same file returns `409` with the existing expense ID.

## Run the batch and the demo yourself

```powershell
# Synthetic corpus: 16 hand-built edge cases + 120 randomized receipts with ground truth
python demo/make_receipts.py --bulk 120

# With the API running on :8001 — read a whole folder, capped at $0.50
python backend/scripts/batch_ingest.py demo/receipts_bulk --concurrency 8 --max-spend 0.50 --report docs/demo/bulk_run.json
python demo/eval_bulk.py docs/demo/bulk_run.json

# Record the captioned demo against the running app (API :8001 + Vite :3000)
python -m pip install playwright; python -m playwright install ffmpeg
python demo/record_demo.py
python demo/build_replay.py          # -> docs/demo/index.html
python backend/scripts/export_trace.py
```

The demo page is served from GitHub Pages (Settings → Pages → *Deploy from a
branch*, `main` / `/docs`). Open it over HTTP, not `file://`, so the video can
seek.

## Development checks

```powershell
# Frontend typecheck and production build
cd frontend
npm run build

# Backend API tests
cd ..\backend
python -m pip install -r requirements.txt
python -m pip install pytest httpx
python -m pytest
```

GitHub Actions runs both checks on pushes to `main` and on pull requests.

## Project layout

```text
backend/
  lib/db.py            MongoDB / local JSON storage and GridFS
  lib/muse.py          Muse Ember receipt + voice-memo calls (retries, budget guard)
  lib/usage.py         Prompt/token trace and cost accounting
  scripts/             batch_ingest.py (folder → ledger), export_trace.py (proof of usage)
  lib/tax.py           Tax rules, reconciliation, and calculations
  lib/mileage.py       Date-specific mileage rates
  lib/vault.py         Receipt-file storage interface
  models/              Validated expense, mileage, and settings models
  routers/             Expense, mileage, settings, and usage API routes
  seed.py              Initial example ledger entries
  server.py            FastAPI app and router setup
  tests/               Backend API tests
frontend/
  src/App.tsx          Ledger screen and interactions
  src/lib/voice.ts     In-browser voice recording → 16 kHz WAV
  src/lib/api.ts       Typed relative `/api` client
  src/index.css        Responsive warm stone and emerald theme
  vite.config.ts       Vite setup and API proxy
demo/                  Synthetic receipts, voice memo, recorder, evaluator, replay builder
docs/                  Demo replay (GitHub Pages), TOKEN_TRACE.md, raw trace
.github/workflows/     Continuous integration
design_guidelines.json Visual design source
```

## Tax calculation assumptions

- Business meals use a 50% deductible estimate (`IRC §274(n)(1)`); entertainment
  and personal expenses use 0%; qualifying travel, software, office, and other
  ordinary business expenses use category rules from the application.
- Tax savings use a user-selected federal bracket, optional state rate, and an
  optional self-employment tax estimate. These are simplified estimates and do
  not account for all individual tax circumstances.
- Mileage estimates use the configured rates by trip date; out-of-range trips
  use the nearest listed rate and are visibly flagged for confirmation.

## Security and contributions

Do not commit `.env` files, API keys, MongoDB credentials, or real receipt
images. Local database data and the live trace are ignored by Git. All demo
receipts are synthetic with fictional merchants. Licensed under the MIT License
(see `LICENSE`).
