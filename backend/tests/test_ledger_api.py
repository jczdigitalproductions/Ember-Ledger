import io
import zipfile

import pytest
from fastapi.testclient import TestClient

from lib import db
from routers import expenses as expenses_router
import server


@pytest.fixture
def client(tmp_path, monkeypatch):
    store = db.JsonStore(tmp_path / "ledger.json")
    monkeypatch.setattr(db, "store", store)
    monkeypatch.setenv("MUSE_TRACE_PATH", str(tmp_path / "trace.jsonl"))
    with TestClient(server.app) as test_client:
        yield test_client


def test_seeded_expenses_and_summary(client):
    status = client.get("/api/status")
    assert status.status_code == 200
    assert status.json()["status"] == "ok"

    expenses = client.get("/api/expenses")
    assert expenses.status_code == 200
    assert len(expenses.json()) == 4
    assert expenses.json()[0]["id"] == "sample-1"
    assert any(item["field"] == "business_purpose" for item in expenses.json()[0]["missing"])

    summary = client.get("/api/expenses/summary")
    assert summary.status_code == 200
    assert summary.json()["receipt_count"] == 4
    assert summary.json()["needs_attention"] > 0
    assert 2026 in summary.json()["years"]


def test_expense_calculations_category_change_and_duplicate(client):
    payload = {
        "merchant": "Client Lunch",
        "date": "2026-11-25",
        "category": "meals",
        "subtotal": 40,
        "tax": 3.2,
        "tip": 6.8,
        "business_purpose": "Quarterly planning",
        "attendees": ["Alex"],
    }
    created = client.post("/api/expenses", json=payload)
    assert created.status_code == 201
    assert created.json()["total"] == 50
    assert created.json()["deductible_percent"] == 50
    assert created.json()["deductible_amount"] == 25

    updated = client.patch(f"/api/expenses/{created.json()['id']}", json={"category": "personal"})
    assert updated.status_code == 200
    assert updated.json()["deductible_percent"] == 0
    assert updated.json()["irc_rule"] == "§262"

    duplicate = client.post("/api/expenses", json=payload)
    assert duplicate.status_code == 201
    assert duplicate.json()["possible_duplicate_of"] == created.json()["id"]
    assert any(item["field"] == "possible_duplicate" for item in duplicate.json()["missing"])


def test_surcharge_printed_total_reconciliation(client):
    response = client.post(
        "/api/expenses",
        json={
            "merchant": "Sears Fine Food",
            "date": "2026-11-14",
            "category": "meals",
            "subtotal": 47,
            "surcharges": [{"label": "SF Health Mandate", "amount": 2.56}],
            "tax": 4.28,
            "tip": 0,
            "printed_total": 53.84,
        },
    )
    assert response.status_code == 201
    assert response.json()["total"] == 53.84
    assert response.json()["deductible_amount"] == 26.92
    assert "reconcile" not in [item["field"] for item in response.json()["missing"]]

    unresolved = client.post(
        "/api/expenses",
        json={
            "merchant": "Unclear Receipt",
            "date": "2026-11-14",
            "category": "other",
            "subtotal": 47,
            "tax": 4,
            "printed_total": 60,
        },
    )
    assert "reconcile" in [item["field"] for item in unresolved.json()["missing"]]
    confirmed = client.patch(f"/api/expenses/{unresolved.json()['id']}", json={"total": 60})
    assert confirmed.json()["total"] == 60
    assert "reconcile" not in [item["field"] for item in confirmed.json()["missing"]]


def test_mileage_date_rates_settings_and_exports(client):
    january_trip = client.post(
        "/api/trips",
        json={
            "date": "2026-02-01",
            "miles": 10,
            "purpose": "Client site visit",
            "from_place": "Office",
            "to_place": "Client",
        },
    )
    assert january_trip.status_code == 201
    assert january_trip.json()["rate"] == 0.725
    assert january_trip.json()["deduction"] == 7.25

    out_of_range = client.post(
        "/api/trips",
        json={"date": "2023-02-01", "miles": 10, "purpose": "Client visit"},
    )
    assert out_of_range.json()["rate_warning"] is True
    assert client.get("/api/trips/rates").json()["rates"]

    settings = client.put(
        "/api/settings/tax",
        json={"federal_bracket": 24, "self_employed": False, "state_rate": 5},
    )
    assert settings.status_code == 200
    assert client.get("/api/settings/tax").json()["federal_bracket"] == 24
    assert client.get("/api/expenses/summary").json()["warnings"]

    csv_response = client.get("/api/expenses/export.csv?year=2026")
    assert csv_response.status_code == 200
    assert "deductible_percent" in csv_response.text
    packet = client.get("/api/expenses/audit-packet.zip?year=2026")
    with zipfile.ZipFile(io.BytesIO(packet.content)) as archive:
        assert {"ledger.csv", "mileage.csv", "SUMMARY.txt"}.issubset(archive.namelist())


def test_receipt_vault_and_missing_file(client):
    expense = client.get("/api/expenses").json()[0]
    content = b"\xff\xd8\xfftest receipt"
    attached = client.post(
        f"/api/expenses/{expense['id']}/receipt",
        files={"file": ("blue-ribbon.jpg", content, "image/jpeg")},
    )
    assert attached.status_code == 200
    receipt = client.get(f"/api/expenses/{expense['id']}/receipt")
    assert receipt.content == content
    assert receipt.headers["content-type"] == "image/jpeg"
    assert client.delete(f"/api/expenses/{expense['id']}").status_code == 204
    assert client.get(f"/api/expenses/{expense['id']}/receipt").status_code == 404


def test_muse_extraction_reconciliation_and_duplicate_hash(client, monkeypatch):
    async def fake_extract(_content, _mime, _filename):
        return {
            "merchant": "Sears Fine Food",
            "date": "2026-11-14",
            "subtotal": 47.00,
            "tax": 4.28,
            "tip": 9.69,
            "surcharges": [{"label": "SF Health Mandate", "amount": 2.56}],
            "total": 53.84,
            "category": "meals",
            "deductible_percent": 50,
            "irc_rule": "IRC §274(n)(1)",
            "rationale": "Business meals are limited to 50% under IRC §274(n)(1).",
            "business_purpose": None,
            "attendees": None,
            "missing": [{"field": "tax", "question": "Please confirm the tax amount."}],
        }, {"response_id": "resp_test", "input_tokens": 1200, "output_tokens": 300, "cost_usd": 0.00027}

    monkeypatch.setattr(expenses_router.muse, "extract_receipt", fake_extract)
    content = b"\xff\xd8\xffsears test file"
    response = client.post(
        "/api/expenses/extract",
        files={"file": ("sears.jpg", content, "image/jpeg")},
    )
    assert response.status_code == 201
    entry = response.json()
    assert entry["total"] == 63.53
    assert entry["deductible_amount"] == 31.77
    assert entry["ai_trace"]["response_id"] == "resp_test"
    assert entry["surcharges"] == [{"label": "SF Health Mandate", "amount": 2.56}]
    assert client.get(f"/api/expenses/{entry['id']}/receipt").content == content

    confirmed = client.patch(f"/api/expenses/{entry['id']}", json={"tax": 4.28})
    assert "tax" not in [item["field"] for item in confirmed.json()["missing"]]

    duplicate = client.post(
        "/api/expenses/extract",
        files={"file": ("same-sears.jpg", content, "image/jpeg")},
    )
    assert duplicate.status_code == 409
    assert duplicate.json()["detail"]["existing_id"] == entry["id"]

    different_file = client.post(
        "/api/expenses/extract",
        files={"file": ("sears-copy.jpg", content + b" second", "image/jpeg")},
    )
    assert different_file.status_code == 201
    assert different_file.json()["possible_duplicate_of"] == entry["id"]


def test_extraction_requires_model_key(client, monkeypatch):
    monkeypatch.delenv("MODEL_API_KEY", raising=False)
    response = client.post(
        "/api/expenses/extract",
        files={"file": ("receipt.jpg", b"receipt data", "image/jpeg")},
    )
    assert response.status_code == 503
    assert "not configured" in response.json()["detail"].lower()


def test_invalid_expense_is_rejected(client):
    response = client.post("/api/expenses", json={"merchant": "", "subtotal": -2})
    assert response.status_code == 422


def test_cost_accounting_and_usage_endpoint(client):
    import asyncio
    from lib import usage

    assert usage.cost_usd({"input_tokens": 100_000, "output_tokens": 0}) == pytest.approx(0.01)
    assert usage.cost_usd({"input_tokens": 0, "output_tokens": 100_000}) == pytest.approx(0.05)
    assert usage.cost_usd({
        "input_tokens": 100_000, "input_tokens_details": {"cached_tokens": 100_000}, "output_tokens": 0,
    }) == pytest.approx(0.0004)
    # over 200K input, the whole request moves to the long-context tier
    assert usage.cost_usd({"input_tokens": 300_000, "output_tokens": 0}) == pytest.approx(0.09)

    asyncio.run(usage.record(
        task="receipt", source="a.jpg", source_sha256="ab" * 32, prompt_hash="p1", effort="low",
        status=200, latency_ms=900, attempts=1, response_id="resp_1",
        usage={"input_tokens": 2000, "output_tokens": 400, "output_tokens_details": {"reasoning_tokens": 300}},
    ))
    summary = client.get("/api/usage").json()
    assert summary["calls"] == 1
    assert summary["spent_usd"] == pytest.approx(0.0004)
    assert summary["recent"][0]["reasoning_tokens"] == 300
    assert client.get("/api/usage/trace.jsonl").text.count("resp_1") == 1


def test_budget_guard_blocks_calls(client, monkeypatch):
    monkeypatch.setenv("MODEL_API_KEY", "test")
    monkeypatch.setenv("MUSE_BUDGET_USD", "0")
    response = client.post("/api/expenses/extract", files={"file": ("r.jpg", b"img", "image/jpeg")})
    assert response.status_code == 402


def test_voice_note_fills_missing_details(client, monkeypatch):
    async def fake_voice(_content, _mime, _filename, context):
        assert "Blue Ribbon Sushi" in context
        return {
            "transcript": "Lunch with Dana Ortiz about the renewal, tipped 30.",
            "business_purpose": "Renewal discussion with Halvorsen Co.",
            "attendees": ["Dana Ortiz"],
            "tip": 30,
            "category": None,
            "summary": "Adds purpose, attendee, and tip.",
        }, {"response_id": "resp_voice", "cost_usd": 0.0001}

    monkeypatch.setattr(expenses_router.muse, "read_voice_memo", fake_voice)
    response = client.post("/api/expenses/sample-1/voice-note", files={"file": ("memo.wav", b"RIFF", "audio/wav")})
    assert response.status_code == 200
    entry = response.json()
    assert entry["missing"] == []
    assert entry["tip"] == 30
    assert entry["total"] == 192.13
    assert entry["voice_notes"][0]["applied"] == ["attendees", "business_purpose", "tip"]
    bad = client.post("/api/expenses/sample-1/voice-note", files={"file": ("memo.ogg", b"x", "audio/ogg")})
    assert bad.status_code == 415


def test_model_dates_are_normalized():
    assert expenses_router._iso_date("11/14/2026") == "2026-11-14"
    assert expenses_router._iso_date("2026-11-14") == "2026-11-14"
    assert expenses_router._iso_date("yesterday") is None


def test_fee_above_subtotal_is_not_double_counted():
    from lib.tax import heal_double_counted_surcharges, recompute_expense

    extracted = {"merchant": "Stage Left", "date": "2026-10-11", "category": "entertainment", "subtotal": 192.0,
                 "tax": 0, "tip": None, "surcharges": [{"label": "Booking fee", "amount": 12.0}], "printed_total": 192.0}
    healed = recompute_expense(heal_double_counted_surcharges(extracted))
    assert healed["subtotal"] == 180.0 and healed["total"] == 192.0
    assert "reconcile" not in [m["field"] for m in healed["missing"]]
    # a genuine post-subtotal surcharge is untouched
    sears = {**extracted, "subtotal": 47.0, "tax": 4.28, "tip": 0, "printed_total": 53.84,
             "surcharges": [{"label": "SF Health Mandate", "amount": 2.56}]}
    assert heal_double_counted_surcharges(sears)["subtotal"] == 47.0
