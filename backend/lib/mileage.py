from datetime import date


RATES = [
    (date(2024, 1, 1), date(2024, 12, 31), 0.67, "2024 IRS standard mileage rate"),
    (date(2025, 1, 1), date(2025, 12, 31), 0.70, "2025 IRS standard mileage rate"),
    (date(2026, 1, 1), date(2026, 6, 30), 0.725, "2026 IRS standard mileage rate, Jan–Jun"),
    (date(2026, 7, 1), date(2026, 12, 31), 0.76, "2026 IRS standard mileage rate, Jul–Dec"),
]


def rate_for_trip(trip_date: date) -> tuple[float, str, bool]:
    for start, end, rate, note in RATES:
        if start <= trip_date <= end:
            return rate, note, False
    nearest = min(
        RATES,
        key=lambda item: min(abs((trip_date - item[0]).days), abs((trip_date - item[1]).days)),
    )
    return nearest[2], f"{nearest[3]} · nearest published rate; verify this trip date", True


def rates_payload(today: date) -> dict:
    return {
        "today": today.isoformat(),
        "rates": [
            {"start": start.isoformat(), "end": end.isoformat(), "rate": rate, "note": note}
            for start, end, rate, note in RATES
        ],
    }
