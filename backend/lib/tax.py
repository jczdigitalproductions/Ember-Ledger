from datetime import date
from typing import Any


RULES: dict[str, tuple[float, str, str]] = {
    "meals": (50, "§274(n)(1)", "Business meals · 50%"),
    "entertainment": (0, "§274(a)(1)", "Entertainment · 0%"),
    "travel": (100, "§162(a)(2)", "Business travel · 100%"),
    "lodging": (100, "§162(a)(2)", "Business lodging · 100%"),
    "software": (100, "§162(a)", "Software · 100%"),
    "office": (100, "§162(a)", "Office expenses · 100%"),
    "professional_services": (100, "§162(a)", "Professional services · 100%"),
    "advertising": (100, "§162(a)", "Advertising · 100%"),
    "utilities": (100, "§162(a)", "Business utilities · 100%"),
    "vehicle": (100, "§162(a)", "Business vehicle expenses · 100%"),
    "other": (100, "§162(a)", "Ordinary and necessary business expense · 100%"),
    "personal": (0, "§262", "Personal expenses · 0%"),
}

RULES_PROMPT = "\n".join(
    f"- {category}: {label}; {percent:g}% deductible under IRC {citation}."
    for category, (percent, citation, label) in RULES.items()
)

CATEGORY_LABELS = {
    "meals": "Business meals",
    "entertainment": "Entertainment",
    "travel": "Travel",
    "lodging": "Lodging",
    "software": "Software",
    "office": "Office",
    "professional_services": "Professional services",
    "advertising": "Advertising",
    "utilities": "Utilities",
    "vehicle": "Vehicle",
    "other": "Other",
    "personal": "Personal",
}


def rule_for(category: str) -> tuple[float, str, str]:
    return RULES.get(category, RULES["other"])


def recompute_expense(values: dict[str, Any]) -> dict[str, Any]:
    item = dict(values)
    category = item.get("category", "other")
    default_percent, irc_rule, rule_label = rule_for(category)
    percent = item.get("deductible_percent")
    if percent is None:
        percent = default_percent
    item["deductible_percent"] = percent
    item["irc_rule"] = irc_rule
    item["rule_label"] = rule_label
    item["tax_year"] = int(str(item["date"])[:4])

    surcharges = item.get("surcharges") or []
    surcharge_total = round(sum(float(line["amount"]) for line in surcharges), 2)
    subtotal = float(item.get("subtotal") or 0)
    tax = float(item.get("tax") or 0)
    tip = item.get("tip")
    line_total = round(subtotal + surcharge_total + tax, 2)
    calculated_total = round(line_total + (float(tip) if tip is not None else 0), 2)
    printed = item.get("printed_total")
    existing_missing = {
        detail["field"]: detail["question"]
        for detail in item.get("missing", [])
        if isinstance(detail, dict) and detail.get("field")
    }
    missing: dict[str, str] = {
        field: question
        for field, question in existing_missing.items()
        if field not in {"tip", "business_purpose", "attendees", "total", "reconcile", "possible_duplicate"}
    }

    if printed is None:
        total = calculated_total
    elif item.get("total_confirmed"):
        total = round(float(printed), 2)
    elif abs(float(printed) - calculated_total) <= 0.02:
        total = round(float(printed), 2)
    elif tip is not None and abs(float(printed) - line_total) <= 0.02:
        total = round(float(printed) + float(tip), 2)
    else:
        total = round(float(printed), 2)
        missing["reconcile"] = existing_missing.get(
            "reconcile", "Printed total differs from the itemized lines. Confirm the receipt total."
        )

    if category == "meals" and tip is None:
        missing["tip"] = existing_missing.get("tip", "Was a tip included on the receipt?")
    if category == "meals" and not str(item.get("business_purpose") or "").strip():
        missing["business_purpose"] = existing_missing.get(
            "business_purpose", "What was the business purpose of this meal?"
        )
    if category == "meals" and not item.get("attendees"):
        missing["attendees"] = existing_missing.get(
            "attendees", "Who attended this business meal?"
        )
    if item.get("possible_duplicate_of"):
        missing["possible_duplicate"] = existing_missing.get(
            "possible_duplicate", "This may be a separate visit. Keep it or remove the duplicate."
        )

    item["total"] = round(total, 2)
    item["deductible_amount"] = round(total * float(percent) / 100, 2)
    item["missing"] = [{"field": field, "question": question} for field, question in missing.items()]
    item["work"] = [
        f"Lines: {subtotal:.2f} subtotal + {surcharge_total:.2f} surcharges + {tax:.2f} tax"
        + (f" + {float(tip):.2f} tip" if tip is not None else " + tip not marked")
        + f" = {calculated_total:.2f}",
        (
            f"Printed total {float(printed):.2f} reconciles; total {total:.2f}."
            if printed is not None and "reconcile" not in missing
            else f"Printed total {float(printed):.2f} needs confirmation."
            if printed is not None
            else "No printed total was extracted; using the itemized amount."
        ),
        f"{rule_label} under IRC {irc_rule}.",
        f"Deductible = {total:.2f} × {float(percent):g}% = {item['deductible_amount']:.2f}.",
    ]
    return item


def heal_double_counted_surcharges(values: dict[str, Any]) -> dict[str, Any]:
    """Fix a common extraction slip: a fee listed above the subtotal (already inside it) also
    reported as a surcharge. If the printed total only reconciles once those surcharges are
    treated as part of the subtotal, carve them out of the subtotal so each dollar counts once."""
    item = dict(values)
    surcharges = item.get("surcharges") or []
    printed = item.get("printed_total")
    if not surcharges or printed is None:
        return item
    surcharge_total = round(sum(float(line["amount"]) for line in surcharges), 2)
    subtotal, tax = float(item.get("subtotal") or 0), float(item.get("tax") or 0)
    tip = float(item.get("tip") or 0)
    with_surcharges = round(subtotal + surcharge_total + tax + tip, 2)
    without = round(subtotal + tax + tip, 2)
    if abs(float(printed) - with_surcharges) > 0.02 and abs(float(printed) - without) <= 0.02 and subtotal >= surcharge_total:
        item["subtotal"] = round(subtotal - surcharge_total, 2)
    return item


def new_expense(values: dict[str, Any]):
    from models.expense import Expense

    return Expense(**recompute_expense(values))


def make_tax_year_filter(year: str | None):
    if year in (None, "", "all"):
        return None
    try:
        parsed = int(year)
    except ValueError as error:
        raise ValueError("Year must be a four-digit year.") from error
    if parsed < 1900 or parsed > date.today().year + 1:
        raise ValueError("Year is outside the supported range.")
    return parsed
