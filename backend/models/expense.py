from datetime import date as Date
from datetime import datetime, timezone
from typing import Literal
from uuid import uuid4

from pydantic import BaseModel, Field, model_validator


Category = Literal[
    "meals",
    "entertainment",
    "travel",
    "lodging",
    "software",
    "office",
    "professional_services",
    "advertising",
    "utilities",
    "vehicle",
    "other",
    "personal",
]


class Surcharge(BaseModel):
    label: str = Field(min_length=1, max_length=100)
    amount: float = Field(ge=0)


class MissingDetail(BaseModel):
    field: str
    question: str


class ExpenseInput(BaseModel):
    merchant: str = Field(min_length=1, max_length=160)
    date: Date
    subtotal: float = Field(ge=0)
    tax: float = Field(default=0, ge=0)
    tip: float | None = Field(default=None, ge=0)
    category: Category = "other"
    deductible_percent: float | None = Field(default=None, ge=0, le=100)
    rationale: str = ""
    business_purpose: str = ""
    attendees: list[str] = Field(default_factory=list)
    surcharges: list[Surcharge] = Field(default_factory=list)
    printed_total: float | None = Field(default=None, ge=0)


class ExpenseCreate(ExpenseInput):
    pass


class ExpensePatch(BaseModel):
    merchant: str | None = Field(default=None, min_length=1, max_length=160)
    date: Date | None = None
    subtotal: float | None = Field(default=None, ge=0)
    tax: float | None = Field(default=None, ge=0)
    tip: float | None = Field(default=None, ge=0)
    category: Category | None = None
    deductible_percent: float | None = Field(default=None, ge=0, le=100)
    rationale: str | None = None
    business_purpose: str | None = None
    attendees: list[str] | None = None
    surcharges: list[Surcharge] | None = None
    printed_total: float | None = Field(default=None, ge=0)
    total: float | None = Field(default=None, ge=0)
    possible_duplicate_of: str | None = None


class AiTrace(BaseModel):
    response_id: str | None = None
    model: str = "muse-ember-1.0"
    prompt_id: str | None = None
    reasoning_effort: str | None = None
    input_tokens: int = 0
    output_tokens: int = 0
    reasoning_tokens: int = 0
    cost_usd: float = 0
    latency_ms: int = 0
    ts: str | None = None


class VoiceNote(BaseModel):
    transcript: str
    summary: str = ""
    applied: list[str] = Field(default_factory=list)
    trace: AiTrace | None = None


class Expense(BaseModel):
    id: str = Field(default_factory=lambda: str(uuid4()))
    merchant: str
    date: str
    subtotal: float
    tax: float = 0
    tip: float | None = None
    total: float = 0
    category: Category = "other"
    deductible_percent: float = 100
    deductible_amount: float = 0
    irc_rule: str = "§162(a)"
    rule_label: str = "Ordinary and necessary business expense"
    rationale: str = ""
    work: list[str] = Field(default_factory=list)
    missing: list[MissingDetail] = Field(default_factory=list)
    business_purpose: str = ""
    attendees: list[str] = Field(default_factory=list)
    tax_year: int
    surcharges: list[Surcharge] = Field(default_factory=list)
    printed_total: float | None = None
    total_confirmed: bool = False
    source_name: str | None = None
    source_kind: Literal["image", "pdf"] | None = None
    receipt_file_id: str | None = None
    receipt_mime: str | None = None
    file_hash: str | None = None
    sample: bool = False
    possible_duplicate_of: str | None = None
    ai_trace: AiTrace | None = None
    voice_notes: list[VoiceNote] = Field(default_factory=list)
    created_at: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))

    @model_validator(mode="before")
    @classmethod
    def migrate_legacy_keys(cls, values):
        if not isinstance(values, dict):
            return values
        data = dict(values)
        data.setdefault("deductible_percent", data.get("deductible_percentage"))
        data.setdefault("irc_rule", data.get("irc_rule_code"))
        legacy_categories = {
            "Business meals": "meals",
            "Software": "software",
            "Travel": "travel",
            "Office": "office",
            "Personal": "personal",
            "Other": "other",
        }
        data["category"] = legacy_categories.get(
            data.get("category"), data.get("category", "other")
        )
        if "missing" not in data and "missing_flags" in data:
            data["missing"] = [
                {"field": flag, "question": flag.replace("_", " ").capitalize()}
                for flag in data["missing_flags"]
            ]
        data.setdefault("tax_year", int(str(data.get("date", Date.today()))[:4]))
        data.setdefault("surcharges", [])
        data.setdefault("work", [])
        return data


class ExtractedReceipt(BaseModel):
    merchant: str = Field(min_length=1, max_length=160)
    date: Date
    subtotal: float = Field(ge=0)
    tax: float = Field(default=0, ge=0)
    tip: float | None = Field(default=None, ge=0)
    category: Category = "other"
    deductible_percent: float | None = Field(default=None, ge=0, le=100)
    rationale: str
    business_purpose: str = ""
    attendees: list[str] = Field(default_factory=list)
    surcharges: list[Surcharge] = Field(default_factory=list)
    printed_total: float | None = Field(default=None, ge=0)


class TaxSettings(BaseModel):
    federal_bracket: Literal[10, 12, 22, 24, 32, 35, 37] = 22
    self_employed: bool = True
    state_rate: float = Field(default=0, ge=0, le=15)
