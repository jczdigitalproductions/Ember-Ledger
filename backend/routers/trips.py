from datetime import date

from fastapi import APIRouter, HTTPException
from fastapi.responses import Response

from lib import db
from lib.mileage import rate_for_trip, rates_payload
from models.trip import Trip, TripCreate
from routers.expenses import _year_filter

router = APIRouter(prefix="/trips", tags=["mileage"])


@router.get("/rates")
async def get_rates():
    return rates_payload(date.today())


@router.get("", response_model=list[Trip])
async def list_trips(year: str | None = None):
    selected_year = _year_filter(year)
    trips = [Trip(**item) for item in await db.store.list("trips")]
    if selected_year is not None:
        trips = [trip for trip in trips if trip.tax_year == selected_year]
    return sorted(trips, key=lambda trip: trip.date, reverse=True)


@router.post("", response_model=Trip, status_code=201)
async def create_trip(payload: TripCreate):
    rate, note, warning = rate_for_trip(payload.date)
    trip = Trip(
        **payload.model_dump(),
        rate=rate,
        rate_note=note,
        rate_warning=warning,
        deduction=round(payload.miles * rate, 2),
        tax_year=payload.date.year,
    )
    await db.store.insert("trips", trip.model_dump(mode="json"))
    return trip


@router.delete("/{trip_id}", status_code=204)
async def delete_trip(trip_id: str):
    if not await db.store.delete("trips", trip_id):
        raise HTTPException(status_code=404, detail="Mileage trip not found")
    return Response(status_code=204)
