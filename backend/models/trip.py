from datetime import date, datetime, timezone
from uuid import uuid4

from pydantic import BaseModel, Field


class TripCreate(BaseModel):
    date: date
    miles: float = Field(gt=0, le=10000)
    purpose: str = Field(min_length=2, max_length=240)
    from_place: str = Field(default="", max_length=160)
    to_place: str = Field(default="", max_length=160)


class Trip(TripCreate):
    id: str = Field(default_factory=lambda: str(uuid4()))
    rate: float
    rate_note: str
    rate_warning: bool = False
    deduction: float
    tax_year: int
    created_at: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))
