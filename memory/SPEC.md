\# Ember Ledger — SPEC



AI receipt → deduction ledger. User snaps a receipt photo or drops a PDF invoice; Muse Ember

(Meta Model API, `muse-ember-1.0`, Responses endpoint, key `MODEL\_API\_KEY` in env) extracts merchant,

date, subtotal, tax, tip, category, suggests deductible % with IRC rule + rationale, and lists only the

missing details. The entry saves straight to the ledger (no review step); editable later. USD only. No auth.



\## Rules (backend/lib/tax.py)

meals 50% §274(n)(1); entertainment 0% §274(a)(1); travel/lodging 100% §162(a)(2); software/office/

professional\_services/advertising/utilities/vehicle/other 100% §162(a); personal 0% §262.

Server always flags `business\_purpose` on meals with none (§274(d)). Deterministic recompute:

total = subtotal + tax + tip (tip null = "not marked"); deductible = total × pct; `work` = steps shown.

A missing flag clears once its field has a value. Changing category (without explicit %) applies that category's default % + cite.



\## Data: `expenses` collection (models/expense.py ↔ frontend/src/lib/types.ts)

id, merchant, date, subtotal, tax, tip, total, category, deductible\_percent, deductible\_amount, irc\_rule,

rule\_label, rationale, work\[], missing\[{field, question}], business\_purpose, attendees, tax\_year,

source\_name, source\_kind (image|pdf), receipt\_file\_id (GridFS id, bucket `receipts`), receipt\_mime, sample, created\_at.



\## Receipt vault (lib/vault.py)

Every extracted upload stores the original bytes in GridFS. Rows show a thumbnail (jpg/png/webp) or PDF/HEIC tile → viewer dialog (img / iframe / download fallback). Entries without an original (samples) show a paperclip to attach one. Deleting an entry deletes its file; attaching replaces the old file.



\## API (/api)

\- GET /expenses?year= · GET /expenses/summary?year= (running totals, by\_category, needs\_attention, years)

\- GET /expenses/export.csv?year= · POST /expenses/extract (multipart `file`) · PATCH /expenses/{id} · DELETE /expenses/{id} (also removes stored original)

\- GET /expenses/{id}/receipt (inline original, 404 if none) · POST /expenses/{id}/receipt (multipart `file`, attach/replace)



\## Seed (backend/seed.py, idempotent)

4 samples (sample=true): sample-1 Blue Ribbon Sushi (meals, tip + purpose missing), sample-2 Figma (software 100%),

sample-3 Delta (travel 100%), sample-4 Ritual Coffee (meals 50%, complete).

Fixtures: /app/tests/fixtures/receipt\_trattoria.jpg (blank tip line), invoice\_notion.pdf.



\## Mileage (lib/mileage.py, routers/trips.py, collection `trips`)

Trip {id, date, miles, purpose (required, §274(d)), from\_place, to\_place, rate, rate\_note, deduction, tax\_year}.

Rate by trip date: 2024 $0.67 · 2025 $0.70 · 2026-01-01..06-30 $0.725 · 2026-07-01..12-31 $0.76 (outside → nearest, warned).

GET/POST /api/trips, DELETE /api/trips/{id}, GET /api/trips/rates (rates + server today).

Summary: deductible\_total = expense\_deductible + mileage\_deduction; warning when trips + vehicle-category expenses coexist.



\## Tax savings (collection `settings`, key "tax")

GET/PUT /api/settings/tax {federal\_bracket 10|12|22|24|32|35|37 (default 22), self\_employed (default true), state\_rate 0-15}.

savings = total×bracket + (SE: total×0.9235×0.153) + total×state. Shown under the running total; popover to adjust.



\## Audit packet

GET /api/expenses/audit-packet.zip?year= → ledger.csv (with receipt\_file column), mileage.csv, SUMMARY.txt

(totals, rules, open questions, entries without originals, warnings), receipts/<date>\_<merchant>\_<id8>.<ext>.



\## Totals, surcharges \& reconciliation (bug fix, Sears Fine Food case)

AI extracts `surcharges\[{label, amount}]` (health mandate, service charge, auto-gratuity…) and the PRINTED total → `printed\_total` (authoritative).

recompute: lines = subtotal + Σsurcharges + tax (+ tip). printed ≈ lines(+tip) → total = printed; printed ≈ lines before tip → total = printed + tip;

otherwise total = printed and a `reconcile` flag is added (cleared when the user PATCHes `total`, which sets printed\_total + total\_confirmed).

Expected: Sears 47.00 + 2.56 + 4.28 = 53.84 → deductible 26.92 (50% §274(n)(1)). Fixture: /app/tests/fixtures/receipt\_sears.jpg.



\## Duplicates

`file\_hash` (sha256) — re-uploading the identical file → 409 {detail:{message, existing\_id}}, nothing inserted, UI shows "Already in your ledger".

Different file with same merchant (case-insensitive) + date + total → inserted with `possible\_duplicate\_of`; row shows notice

"Separate visit — keep" (PATCH possible\_duplicate\_of: null) / "Remove this copy" (DELETE). Counts toward needs\_attention.



\## Persistence

All data is in MongoDB (server). Nothing is seeded on page load; seed.py only adds samples to an EMPTY ledger.

TESTERS: the user tests on this preview concurrently — never bulk-delete; delete only ids you created.



