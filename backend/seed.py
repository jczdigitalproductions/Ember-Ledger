import asyncio

from lib import db
from lib.tax import new_expense


SAMPLES = [
    {
        "id": "sample-1",
        "merchant": "Blue Ribbon Sushi",
        "date": "2026-10-14",
        "subtotal": 150.00,
        "tax": 12.13,
        "tip": None,
        "category": "meals",
        "business_purpose": "",
        "attendees": [],
        "rationale": "Business meals are generally limited to 50% under IRC §274(n)(1). Add the tip and business purpose to substantiate this receipt.",
    },
    {
        "id": "sample-2",
        "merchant": "Figma, Inc.",
        "date": "2026-09-02",
        "subtotal": 180.00,
        "tax": 0,
        "tip": 0,
        "category": "software",
        "business_purpose": "Product design subscription",
        "rationale": "Ordinary and necessary software expense under IRC §162(a).",
    },
    {
        "id": "sample-3",
        "merchant": "Delta Air Lines",
        "date": "2026-08-21",
        "subtotal": 410.00,
        "tax": 34.00,
        "tip": 0,
        "category": "travel",
        "business_purpose": "Client site visit",
        "rationale": "Business airfare away from your tax home under IRC §162(a)(2).",
    },
    {
        "id": "sample-4",
        "merchant": "Ritual Coffee",
        "date": "2026-07-30",
        "subtotal": 13.50,
        "tax": 1.11,
        "tip": 1.00,
        "category": "meals",
        "business_purpose": "Quarterly planning with the product team",
        "attendees": ["Morgan Lee"],
        "rationale": "Business meals are subject to the 50% limit under IRC §274(n)(1).",
    },
]


async def seed():
    if hasattr(db.store, "ensure_indexes"):
        await db.store.ensure_indexes()
    if await db.store.list("expenses"):
        return
    for sample in SAMPLES:
        expense = new_expense({**sample, "sample": True})
        await db.store.insert("expenses", expense.model_dump(mode="json"))


if __name__ == "__main__":
    asyncio.run(seed())
