import csv
import hashlib
import io
import mimetypes
import re
import zipfile
from datetime import date
from datetime import datetime
from pathlib import Path

from fastapi import APIRouter, File, HTTPException, UploadFile
from fastapi.responses import Response

from lib import db, vault
from lib import muse
from lib.tax import CATEGORY_LABELS, heal_double_counted_surcharges, make_tax_year_filter, new_expense, recompute_expense
from models.expense import Expense, ExpenseCreate, ExpensePatch, TaxSettings
from models.trip import Trip

router = APIRouter(prefix="/expenses", tags=["expenses"])
MAX_UPLOAD_BYTES = 12 * 1024 * 1024
ALLOWED_EXTENSIONS = {".jpg", ".jpeg", ".png", ".webp", ".heic", ".pdf"}
AUDIO_EXTENSIONS = {".wav": "audio/wav", ".mp3": "audio/mpeg"}
MAX_AUDIO_BYTES = 8 * 1024 * 1024
_in_flight: set[str] = set()


def _iso_date(value) -> str | None:
    """Normalize a model-supplied date to YYYY-MM-DD, or None if it is not a real date."""
    if not value:
        return None
    text = str(value).strip()
    for fmt in ("%Y-%m-%d", "%m/%d/%Y", "%m/%d/%y", "%Y/%m/%d", "%d %b %Y", "%b %d, %Y"):
        try:
            return datetime.strptime(text, fmt).date().isoformat()
        except ValueError:
            continue
    return None


def _year_filter(year: str | None) -> int | None:
    try:
        return make_tax_year_filter(year)
    except ValueError as error:
        raise HTTPException(status_code=422, detail=str(error)) from error


async def _check_duplicate_hash(file_hash: str) -> None:
    existing = next(
        (item for item in await db.store.list("expenses") if item.get("file_hash") == file_hash),
        None,
    )
    if existing:
        raise HTTPException(
            status_code=409,
            detail={"message": "Already in your ledger", "existing_id": existing["id"]},
        )


async def _read_upload(file: UploadFile) -> tuple[bytes, str, str]:
    filename = Path(file.filename or "receipt").name
    extension = Path(filename).suffix.lower()
    if extension not in ALLOWED_EXTENSIONS:
        raise HTTPException(status_code=415, detail="Upload a JPG, PNG, WEBP, HEIC, or PDF receipt.")
    content = await file.read(MAX_UPLOAD_BYTES + 1)
    if not content:
        raise HTTPException(status_code=400, detail="The uploaded receipt is empty.")
    if len(content) > MAX_UPLOAD_BYTES:
        raise HTTPException(status_code=413, detail="Receipt files must be 12 MB or smaller.")
    mime_type = file.content_type or mimetypes.guess_type(filename)[0] or "application/octet-stream"
    if extension == ".pdf":
        mime_type = "application/pdf"
    elif mime_type not in {"image/jpeg", "image/png", "image/webp", "image/heic", "image/heif"}:
        mime_type = mimetypes.guess_type(filename)[0] or "application/octet-stream"
    kind = "pdf" if mime_type == "application/pdf" else "image"
    return content, mime_type, kind


async def _save_extracted(
    extracted: dict,
    filename: str,
    mime_type: str,
    kind: str,
    content: bytes,
    file_hash: str,
    ai_trace: dict | None = None,
) -> Expense:
    merchant = extracted.get("merchant") or Path(filename).stem.replace("_", " ")
    parsed_date = _iso_date(extracted.get("date"))
    extracted_date = parsed_date or date.today().isoformat()
    attendees = extracted.get("attendees")
    if isinstance(attendees, str):
        attendees = [name.strip() for name in re.split(r"[,;\n]", attendees) if name.strip()]
    data = {
        "merchant": merchant,
        "date": extracted_date,
        "subtotal": extracted.get("subtotal") or 0,
        "tax": extracted.get("tax") or 0,
        "tip": extracted.get("tip"),
        "category": extracted.get("category") or "other",
        "deductible_percent": extracted.get("deductible_percent"),
        "rationale": extracted.get("rationale") or "",
        "business_purpose": extracted.get("business_purpose") or "",
        "attendees": attendees or [],
        "surcharges": extracted.get("surcharges") or [],
        "printed_total": extracted.get("total"),
        "missing": extracted.get("missing") or [],
    }
    if parsed_date is None:
        data["missing"].append({"field": "date", "question": "What date is printed on the receipt?"})
    if extracted.get("merchant") is None:
        data["missing"].append({"field": "merchant", "question": "Which merchant issued this receipt?"})
    if extracted.get("subtotal") is None:
        data["missing"].append({"field": "subtotal", "question": "What is the receipt subtotal?"})
    data.update(
        source_name=filename,
        source_kind=kind,
        receipt_mime=mime_type,
        file_hash=file_hash,
        ai_trace=ai_trace,
    )
    expense = new_expense(heal_double_counted_surcharges(data))
    similar = next(
        (
            item for item in await db.store.list("expenses")
            if item.get("merchant", "").casefold() == merchant.casefold()
            and str(item.get("date", "")) == str(extracted_date)
            and abs(float(item.get("total", -100000)) - expense.total) <= 0.02
        ),
        None,
    )
    if similar:
        expense.possible_duplicate_of = similar["id"]
        expense = new_expense(expense.model_dump(mode="json"))
    receipt_id = await vault.store_receipt(content, filename, mime_type)
    expense.receipt_file_id = receipt_id
    try:
        await db.store.insert("expenses", expense.model_dump(mode="json"))
    except Exception:
        await vault.delete_receipt(receipt_id)
        raise
    return expense


@router.get("", response_model=list[Expense])
async def list_expenses(year: str | None = None):
    selected_year = _year_filter(year)
    items = [Expense(**item) for item in await db.store.list("expenses")]
    if selected_year is not None:
        items = [item for item in items if item.tax_year == selected_year]
    return sorted(items, key=lambda item: (item.date, item.created_at), reverse=True)


@router.post("", response_model=Expense, status_code=201)
async def create_expense(payload: ExpenseCreate):
    expense = new_expense(payload.model_dump(mode="json"))
    duplicate = next(
        (
            item for item in await db.store.list("expenses")
            if item.get("merchant", "").casefold() == expense.merchant.casefold()
            and str(item.get("date", "")) == expense.date
            and abs(float(item.get("total", -100000)) - expense.total) <= 0.02
        ),
        None,
    )
    if duplicate:
        expense.possible_duplicate_of = duplicate["id"]
        expense = new_expense(expense.model_dump(mode="json"))
    await db.store.insert("expenses", expense.model_dump(mode="json"))
    return expense


@router.post("/extract", response_model=Expense, status_code=201)
async def extract_receipt(file: UploadFile = File(...)):
    content, mime_type, kind = await _read_upload(file)
    file_hash = hashlib.sha256(content).hexdigest()
    if file_hash in _in_flight:
        raise HTTPException(status_code=409, detail={"message": "Already being read", "existing_id": None})
    _in_flight.add(file_hash)  # claimed before any await, so concurrent copies of one file can't both bill
    try:
        await _check_duplicate_hash(file_hash)
        filename = Path(file.filename or "receipt").name
        extracted, ai_trace = await muse.extract_receipt(content, mime_type, filename)
        return await _save_extracted(extracted, filename, mime_type, kind, content, file_hash, ai_trace)
    finally:
        _in_flight.discard(file_hash)


@router.post("/{expense_id}/voice-note", response_model=Expense)
async def voice_note(expense_id: str, file: UploadFile = File(...)):
    """Muse Ember listens to a voice memo and fills the details the receipt could not show."""
    existing = await db.store.get("expenses", expense_id)
    if not existing:
        raise HTTPException(status_code=404, detail="Expense not found")
    filename = Path(file.filename or "memo.wav").name
    mime_type = AUDIO_EXTENSIONS.get(Path(filename).suffix.lower())
    if not mime_type:
        raise HTTPException(status_code=415, detail="Upload a WAV or MP3 voice memo.")
    content = await file.read(MAX_AUDIO_BYTES + 1)
    if not content:
        raise HTTPException(status_code=400, detail="The voice memo is empty.")
    if len(content) > MAX_AUDIO_BYTES:
        raise HTTPException(status_code=413, detail="Voice memos must be 8 MB or smaller.")
    current = Expense(**existing)
    context = (
        f"{current.merchant} on {current.date}, {CATEGORY_LABELS[current.category]}, total ${current.total:.2f}; "
        f"still missing: {', '.join(d.field for d in current.missing) or 'nothing'}"
    )
    heard, ai_trace = await muse.read_voice_memo(content, mime_type, filename, context)

    original = current.model_dump(mode="json")
    patch: dict = {}
    if str(heard.get("business_purpose") or "").strip():
        patch["business_purpose"] = heard["business_purpose"].strip()
    attendees = [name.strip() for name in heard.get("attendees") or [] if str(name).strip()]
    if attendees:
        patch["attendees"] = attendees
    if isinstance(heard.get("tip"), (int, float)) and heard["tip"] >= 0 and current.tip is None:
        patch["tip"] = round(float(heard["tip"]), 2)
    if heard.get("category") and heard["category"] != current.category:
        patch["category"] = heard["category"]
        patch["deductible_percent"] = None
    original["missing"] = [d for d in original.get("missing", []) if d.get("field") not in set(patch)]
    original["voice_notes"] = [*original.get("voice_notes", []), {
        "transcript": str(heard.get("transcript") or ""),
        "summary": str(heard.get("summary") or ""),
        "applied": sorted(patch),
        "trace": ai_trace,
    }]
    updated = Expense(**recompute_expense({**original, **patch}))
    if not await db.store.replace("expenses", expense_id, updated.model_dump(mode="json")):
        raise HTTPException(status_code=404, detail="Expense not found")
    return updated


@router.patch("/{expense_id}", response_model=Expense)
async def patch_expense(expense_id: str, payload: ExpensePatch):
    previous = await db.store.get("expenses", expense_id)
    if not previous:
        raise HTTPException(status_code=404, detail="Expense not found")
    original = Expense(**previous).model_dump(mode="json")
    patch = payload.model_dump(exclude_unset=True, mode="json")
    confirmed_fields = set(patch)
    if "total" in patch:
        patch["printed_total"] = patch.pop("total")
        patch["total_confirmed"] = True
        confirmed_fields.update({"total", "reconcile"})
    elif "printed_total" in patch:
        patch["total_confirmed"] = False
    if "category" in patch and "deductible_percent" not in patch:
        patch["deductible_percent"] = None
    original["missing"] = [
        detail for detail in original.get("missing", [])
        if detail.get("field") not in confirmed_fields
    ]
    updated_data = recompute_expense({**original, **patch})
    updated = Expense(**updated_data)
    if not await db.store.replace("expenses", expense_id, updated.model_dump(mode="json")):
        raise HTTPException(status_code=404, detail="Expense not found")
    return updated


@router.delete("/{expense_id}", status_code=204)
async def delete_expense(expense_id: str):
    existing = await db.store.get("expenses", expense_id)
    if not existing:
        raise HTTPException(status_code=404, detail="Expense not found")
    if not await db.store.delete("expenses", expense_id):
        raise HTTPException(status_code=404, detail="Expense not found")
    await vault.delete_receipt(existing.get("receipt_file_id"))
    for duplicate in await db.store.list("expenses"):
        if duplicate.get("possible_duplicate_of") == expense_id:
            duplicate["possible_duplicate_of"] = None
            updated = new_expense(Expense(**duplicate).model_dump(mode="json"))
            await db.store.replace("expenses", updated.id, updated.model_dump(mode="json"))
    return Response(status_code=204)


@router.get("/{expense_id}/receipt")
async def get_receipt(expense_id: str, download: bool = False):
    expense = await db.store.get("expenses", expense_id)
    if not expense or not expense.get("receipt_file_id"):
        raise HTTPException(status_code=404, detail="No receipt is attached to this expense.")
    content = await vault.read_receipt(expense["receipt_file_id"])
    if content is None:
        raise HTTPException(status_code=404, detail="The original receipt file is missing.")
    filename = Path(expense.get("source_name") or "receipt").name.replace('"', "_").replace("\r", "").replace("\n", "")
    disposition = "attachment" if download else "inline"
    return Response(
        content=content,
        media_type=expense.get("receipt_mime") or "application/octet-stream",
        headers={
            "Content-Disposition": f'{disposition}; filename="{filename}"',
            "X-Content-Type-Options": "nosniff",
            "Cache-Control": "private, no-store",
        },
    )


@router.post("/{expense_id}/receipt", response_model=Expense)
async def attach_receipt(expense_id: str, file: UploadFile = File(...)):
    existing = await db.store.get("expenses", expense_id)
    if not existing:
        raise HTTPException(status_code=404, detail="Expense not found")
    content, mime_type, kind = await _read_upload(file)
    file_hash = hashlib.sha256(content).hexdigest()
    await _check_duplicate_hash(file_hash)
    filename = Path(file.filename or "receipt").name.replace('"', "_").replace("\r", "").replace("\n", "")
    receipt_id = await vault.store_receipt(content, filename, mime_type)
    old_receipt_id = existing.get("receipt_file_id")
    existing.update(
        source_name=filename,
        source_kind=kind,
        receipt_mime=mime_type,
        receipt_file_id=receipt_id,
        file_hash=file_hash,
    )
    updated = Expense(**existing)
    if not await db.store.replace("expenses", expense_id, updated.model_dump(mode="json")):
        await vault.delete_receipt(receipt_id)
        raise HTTPException(status_code=404, detail="Expense not found")
    await vault.delete_receipt(old_receipt_id)
    return updated


@router.get("/summary")
async def expense_summary(year: str | None = None):
    selected_year = _year_filter(year)
    expenses = [Expense(**item) for item in await db.store.list("expenses")]
    trips = [Trip(**item) for item in await db.store.list("trips")]
    years = sorted(
        {item.tax_year for item in expenses} | {item.tax_year for item in trips},
        reverse=True,
    )
    if selected_year is not None:
        expenses = [item for item in expenses if item.tax_year == selected_year]
        trips = [item for item in trips if item.tax_year == selected_year]
    gross = round(sum(item.total for item in expenses), 2)
    expense_deductible = round(sum(item.deductible_amount for item in expenses), 2)
    mileage_deduction = round(sum(item.deduction for item in trips), 2)
    deductible_total = round(expense_deductible + mileage_deduction, 2)
    settings = TaxSettings(**(await db.store.get_setting("tax") or {}))
    federal = deductible_total * settings.federal_bracket / 100
    state = deductible_total * settings.state_rate / 100
    self_employment = deductible_total * 0.9235 * 0.153 if settings.self_employed else 0
    by_category: dict[str, dict[str, float | int]] = {}
    for item in expenses:
        summary = by_category.setdefault(
            item.category, {"count": 0, "total": 0.0, "deductible": 0.0}
        )
        summary["count"] += 1
        summary["total"] = round(float(summary["total"]) + item.total, 2)
        summary["deductible"] = round(float(summary["deductible"]) + item.deductible_amount, 2)
    needs_attention = sum(bool(item.missing) for item in expenses)
    warnings = []
    if trips and any(item.category == "vehicle" for item in expenses):
        warnings.append("Mileage trips and vehicle-category expenses coexist; check for overlapping deductions.")
    if any(item.rate_warning for item in trips):
        warnings.append("One or more mileage rates use the nearest available published rate. Verify the trip date.")
    return {
        "gross_expenses": gross,
        "expense_deductible": expense_deductible,
        "mileage_deduction": mileage_deduction,
        "deductible_total": deductible_total,
        "effective_rate": round(expense_deductible / gross * 100, 1) if gross else 0,
        "estimated_tax_savings": round(federal + state + self_employment, 2),
        "federal_savings": round(federal, 2),
        "state_savings": round(state, 2),
        "self_employment_savings": round(self_employment, 2),
        "needs_attention": needs_attention,
        "receipt_count": len(expenses),
        "by_category": by_category,
        "years": years,
        "warnings": warnings,
    }


@router.get("/export.csv")
async def export_csv(year: str | None = None):
    selected_year = _year_filter(year)
    expenses = [Expense(**item) for item in await db.store.list("expenses")]
    if selected_year is not None:
        expenses = [item for item in expenses if item.tax_year == selected_year]
    output = io.StringIO()
    fields = [
        "id", "date", "tax_year", "merchant", "category", "subtotal", "surcharges",
        "tax", "tip", "printed_total", "total", "deductible_percent",
        "deductible_amount", "irc_rule", "rule_label", "business_purpose",
        "attendees", "missing", "receipt_file",
    ]
    writer = csv.DictWriter(output, fieldnames=fields)
    writer.writeheader()
    for item in expenses:
        writer.writerow({
            "id": item.id,
            "date": item.date,
            "tax_year": item.tax_year,
            "merchant": item.merchant,
            "category": CATEGORY_LABELS[item.category],
            "subtotal": item.subtotal,
            "surcharges": "; ".join(f"{line.label}: {line.amount:.2f}" for line in item.surcharges),
            "tax": item.tax,
            "tip": "" if item.tip is None else item.tip,
            "printed_total": "" if item.printed_total is None else item.printed_total,
            "total": item.total,
            "deductible_percent": item.deductible_percent,
            "deductible_amount": item.deductible_amount,
            "irc_rule": item.irc_rule,
            "rule_label": item.rule_label,
            "business_purpose": item.business_purpose,
            "attendees": ", ".join(item.attendees),
            "missing": "; ".join(detail.question for detail in item.missing),
            "receipt_file": item.source_name or "",
        })
    return Response(
        content=output.getvalue(),
        media_type="text/csv",
        headers={"Content-Disposition": 'attachment; filename="ember-ledger-tax-schedule.csv"'},
    )


@router.get("/audit-packet.zip")
async def audit_packet(year: str | None = None):
    selected_year = _year_filter(year)
    expenses = [Expense(**item) for item in await db.store.list("expenses")]
    trips = [Trip(**item) for item in await db.store.list("trips")]
    if selected_year is not None:
        expenses = [item for item in expenses if item.tax_year == selected_year]
        trips = [item for item in trips if item.tax_year == selected_year]
    summary = await expense_summary(str(selected_year) if selected_year is not None else None)
    output = io.BytesIO()
    with zipfile.ZipFile(output, "w", zipfile.ZIP_DEFLATED) as packet:
        ledger_csv = io.StringIO()
        fields = ["id", "date", "merchant", "category", "subtotal", "tax", "tip", "total", "deductible_percent", "deductible_amount", "irc_rule", "business_purpose", "attendees", "missing", "receipt_file"]
        writer = csv.DictWriter(ledger_csv, fieldnames=fields)
        writer.writeheader()
        for item in expenses:
            writer.writerow({
                "id": item.id, "date": item.date, "merchant": item.merchant,
                "category": CATEGORY_LABELS[item.category], "subtotal": item.subtotal,
                "tax": item.tax, "tip": "" if item.tip is None else item.tip,
                "total": item.total, "deductible_percent": item.deductible_percent,
                "deductible_amount": item.deductible_amount, "irc_rule": item.irc_rule,
                "business_purpose": item.business_purpose,
                "attendees": ", ".join(item.attendees),
                "missing": "; ".join(detail.question for detail in item.missing),
                "receipt_file": item.source_name or "",
            })
        packet.writestr("ledger.csv", ledger_csv.getvalue())

        trip_csv = io.StringIO()
        trip_fields = ["id", "date", "tax_year", "miles", "purpose", "from_place", "to_place", "rate", "rate_note", "deduction"]
        trip_writer = csv.DictWriter(trip_csv, fieldnames=trip_fields)
        trip_writer.writeheader()
        for trip in trips:
            trip_writer.writerow(trip.model_dump(include=set(trip_fields)))
        packet.writestr("mileage.csv", trip_csv.getvalue())

        rules = sorted({f"{item.rule_label} — IRC {item.irc_rule}" for item in expenses})
        open_questions = [
            f"{item.date} · {item.merchant}: {detail.question}"
            for item in expenses for detail in item.missing
        ]
        no_original = [f"{item.date} · {item.merchant}" for item in expenses if not item.receipt_file_id]
        summary_lines = [
            f"Tax year: {selected_year or 'All years'}",
            f"Gross expenses: ${summary['gross_expenses']:.2f}",
            f"Expense deductions: ${summary['expense_deductible']:.2f}",
            f"Mileage deduction: ${summary['mileage_deduction']:.2f}",
            f"Deductible total: ${summary['deductible_total']:.2f}",
            "",
            "Rules applied:",
            *(f"- {rule}" for rule in rules),
            "",
            "Open questions:",
            *( [f"- {question}" for question in open_questions] if open_questions else ["- None"] ),
            "",
            "Entries without originals:",
            *( [f"- {entry}" for entry in no_original] if no_original else ["- None"] ),
            "",
            "Warnings:",
            *( [f"- {warning}" for warning in summary["warnings"]] if summary["warnings"] else ["- None"] ),
        ]
        packet.writestr("SUMMARY.txt", "\n".join(summary_lines))
        for item in expenses:
            if not item.receipt_file_id:
                continue
            content = await vault.read_receipt(item.receipt_file_id)
            if content is None:
                continue
            suffix = Path(item.source_name or "receipt.bin").suffix or ".bin"
            merchant = re.sub(r"[^A-Za-z0-9-]+", "_", item.merchant).strip("_")[:48] or "receipt"
            packet.writestr(f"receipts/{item.date}_{merchant}_{item.id[:8]}{suffix}", content)
    return Response(
        content=output.getvalue(),
        media_type="application/zip",
        headers={"Content-Disposition": 'attachment; filename="ember-ledger-audit-packet.zip"'},
    )
