"""Muse Ember (Meta Model API, Responses endpoint) receipt extraction."""

import asyncio
import base64
import hashlib
import json
import os
import random
import time

import httpx
from fastapi import HTTPException

from lib import usage
from lib.tax import RULES, RULES_PROMPT

API_BASE = "https://api.meta.ai/v1"
MODEL = "muse-ember-1.0"
EFFORT = os.getenv("MUSE_REASONING_EFFORT", "low")
MAX_ATTEMPTS = 4

_num = {"type": ["number", "null"]}
_str = {"type": ["string", "null"]}

SCHEMA = {
    "type": "object",
    "additionalProperties": False,
    "properties": {
        "merchant": _str,
        "date": _str,
        "subtotal": _num,
        "tax": _num,
        "tip": _num,
        "surcharges": {
            "type": "array",
            "items": {
                "type": "object",
                "additionalProperties": False,
                "properties": {"label": {"type": "string"}, "amount": {"type": "number"}},
                "required": ["label", "amount"],
            },
        },
        "total": _num,
        "category": {"type": "string", "enum": list(RULES.keys())},
        "deductible_percent": {"type": "number"},
        "irc_rule": {"type": "string"},
        "rationale": {"type": "string"},
        "business_purpose": _str,
        "attendees": _str,
        "missing": {
            "type": "array",
            "items": {
                "type": "object",
                "additionalProperties": False,
                "properties": {
                    "field": {
                        "type": "string",
                        "enum": ["merchant", "date", "subtotal", "tax", "tip", "total", "business_purpose", "attendees"],
                    },
                    "question": {"type": "string"},
                },
                "required": ["field", "question"],
            },
        },
    },
    "required": [
        "merchant", "date", "subtotal", "tax", "tip", "surcharges", "total", "category", "deductible_percent",
        "irc_rule", "rationale", "business_purpose", "attendees", "missing",
    ],
}

PROMPT = f"""You are a careful US small-business bookkeeper. Read this receipt or invoice (USD).

Extract: merchant, date (YYYY-MM-DD, null if unreadable), subtotal, tax, tip, surcharges, total, category.
Use null for anything not visible — never guess. A tip printed as 0.00 is 0; a blank or unfilled
tip line is null.
- tax: sales tax only.
- subtotal: the printed SUBTOTAL line exactly (it already includes every item listed above it).
- surcharges: EVERY fee/surcharge line printed AFTER the subtotal that is not sales tax and not a voluntary tip — e.g.
  "SF Health Mandate", "Healthy SF", "Service charge", "Auto-gratuity", "Kitchen appreciation",
  "Delivery fee", "Credit card fee". One item per line with its printed label and amount. [] if none.
  Never list a fee that appears among the items above the subtotal — it is already in the subtotal.
- total: the largest printed total actually filled in ("Check Total", "Total", "Amount Due",
  "Balance"). If the final Total line is blank but a Check Total is printed, use the Check Total.
  Copy it exactly as printed; never compute it yourself.

Then suggest the deductible percent using these federal rules (pick the category, apply its rule
unless the document clearly shows otherwise, e.g. a mixed personal purchase):
{RULES_PROMPT}

rationale: 1-2 plain sentences that cite the IRC section and say why it applies to THIS document.
irc_rule: the citation only, e.g. "IRC §274(n)(1)" — no label text.
business_purpose / attendees: only if written on the document, else null.

missing: ask ONLY for what is genuinely missing and needed for the deduction. One short, friendly
question each. Typical cases:
- tip: restaurant receipt with a tip line left blank or not marked -> ask what was tipped.
- business_purpose: meals need the business purpose and who attended (IRC §274(d)).
- date / total: if unreadable.
Do not ask for anything already on the document. Do not ask about tip for non-restaurant purchases."""


VOICE_SCHEMA = {
    "type": "object",
    "additionalProperties": False,
    "properties": {
        "transcript": {"type": "string"},
        "business_purpose": _str,
        "attendees": {"type": "array", "items": {"type": "string"}},
        "tip": _num,
        "category": {"type": ["string", "null"], "enum": [*RULES.keys(), None]},
        "summary": {"type": "string"},
    },
    "required": ["transcript", "business_purpose", "attendees", "tip", "category", "summary"],
}

VOICE_PROMPT = """You are a US small-business bookkeeper listening to the owner's voice memo about ONE expense.
Expense on file: {context}

Transcribe the memo verbatim in `transcript`, then extract only what the speaker actually says:
- business_purpose: one short phrase (who/what was discussed and why it was business), else null.
- attendees: people named as present (names plus company if said). [] if none.
- tip: the tip amount in USD if stated, else null.
- category: only if the speaker clearly says the expense is a different kind (e.g. "that was personal"), else null.
- summary: one sentence describing what you will update.
Never invent names, amounts, or purposes."""


def _data_url(mime: str, raw: bytes) -> str:
    return f"data:{mime};base64,{base64.b64encode(raw).decode()}"


def _output_text(payload: dict) -> str:
    if isinstance(payload.get("output_text"), str):
        return payload["output_text"]
    chunks = [
        part["text"]
        for item in payload.get("output", [])
        for part in item.get("content", []) or []
        if part.get("type") == "output_text" and isinstance(part.get("text"), str)
    ]
    if not chunks:
        raise ValueError("no output_text in response")
    return "".join(chunks)


def _retry_delay(response: httpx.Response | None, attempt: int) -> float:
    if response is not None:
        try:
            return min(float(response.headers.get("retry-after", "")), 30.0)
        except ValueError:
            pass
    return min(0.5 * 2 ** attempt, 8.0) + random.uniform(0, 0.25)


async def _respond(*, task: str, prompt: str, media: dict, schema: dict, schema_name: str,
                   raw: bytes, source: str) -> tuple[dict, dict]:
    """Call the Responses API with retries and a budget guard; append one trace row per call."""
    key = os.environ.get("MODEL_API_KEY")
    if not key:
        raise HTTPException(503, "Muse Ember key is not configured")
    spent, budget = await usage.spent_usd(), usage.budget_usd()
    if spent >= budget:
        raise HTTPException(
            402, f"Muse Ember budget reached (${spent:.4f} of ${budget:.2f}). Raise MUSE_BUDGET_USD to continue."
        )

    body = {
        "model": MODEL,
        "input": [{"type": "message", "role": "user", "content": [{"type": "input_text", "text": prompt}, media]}],
        "reasoning": {"effort": EFFORT},
        "text": {"format": {"type": "json_schema", "name": schema_name, "strict": True, "schema": schema}},
        "max_output_tokens": 4000,
    }
    trace = dict(task=task, source=source, source_sha256=hashlib.sha256(raw).hexdigest(),
                 prompt_hash=usage.prompt_id(prompt), effort=EFFORT)
    started = time.perf_counter()
    response: httpx.Response | None = None
    attempt = 0
    async with httpx.AsyncClient(timeout=httpx.Timeout(120.0, connect=10.0)) as client:
        while True:
            attempt += 1
            try:
                response = await client.post(
                    f"{API_BASE}/responses", json=body, headers={"Authorization": f"Bearer {key}"}
                )
            except httpx.HTTPError as error:
                if attempt < MAX_ATTEMPTS:
                    await asyncio.sleep(_retry_delay(None, attempt))
                    continue
                await usage.record(**trace, status=0, latency_ms=int((time.perf_counter() - started) * 1000),
                                   attempts=attempt, response_id=None, usage=None, error=type(error).__name__)
                if isinstance(error, httpx.TimeoutException):
                    raise HTTPException(504, "Muse Ember took too long — please try again")
                raise HTTPException(502, "Could not reach Muse Ember")
            if (response.status_code == 429 or response.status_code >= 500) and attempt < MAX_ATTEMPTS:
                await asyncio.sleep(_retry_delay(response, attempt))
                continue
            break

    try:
        payload = response.json()
    except ValueError:
        payload = {}
    error_message = (payload.get("error") or {}).get("message") if isinstance(payload.get("error"), dict) else None
    row = await usage.record(
        **trace, status=response.status_code, latency_ms=int((time.perf_counter() - started) * 1000),
        attempts=attempt, response_id=payload.get("id"), usage=payload.get("usage"),
        error=None if response.status_code < 400 else str(error_message or response.status_code)[:200],
    )

    if response.status_code == 401:
        raise HTTPException(502, "Muse Ember rejected the API key")
    if response.status_code == 429:
        raise HTTPException(429, "Muse Ember rate limit — try again in a moment")
    if response.status_code >= 400:
        raise HTTPException(502, error_message or "Muse Ember could not read this file")
    try:
        parsed = json.loads(_output_text(payload))
    except (ValueError, json.JSONDecodeError):
        raise HTTPException(502, "Muse Ember returned an unreadable answer — please retry")
    ai_trace = {name: row[name] for name in (
        "response_id", "model", "prompt_id", "reasoning_effort", "input_tokens",
        "output_tokens", "reasoning_tokens", "cost_usd", "latency_ms", "ts",
    )}
    return parsed, ai_trace


async def extract_receipt(raw: bytes, mime: str, filename: str) -> tuple[dict, dict]:
    if mime == "application/pdf":
        media = {"type": "input_file", "filename": filename or "invoice.pdf", "file_data": _data_url(mime, raw)}
    else:
        media = {"type": "input_image", "image_url": _data_url(mime, raw)}
    return await _respond(task="receipt", prompt=PROMPT, media=media, schema=SCHEMA,
                          schema_name="receipt_extraction", raw=raw, source=filename)


AUDIO_FORMATS = {
    "audio/wav": "wav", "audio/x-wav": "wav", "audio/wave": "wav", "audio/vnd.wave": "wav",
    "audio/mpeg": "mp3", "audio/mp3": "mp3",
}


async def read_voice_memo(raw: bytes, mime: str, filename: str, context: str) -> tuple[dict, dict]:
    media = {"type": "input_audio",
             "input_audio": {"data": base64.b64encode(raw).decode(), "format": AUDIO_FORMATS[mime]}}
    return await _respond(task="voice_memo", prompt=VOICE_PROMPT.replace("{context}", context), media=media,
                          schema=VOICE_SCHEMA, schema_name="voice_memo", raw=raw, source=filename)
