"""Generate a reproducible corpus of synthetic receipts for the Ember Ledger demo.

Every merchant, address, and person below is fictional. The corpus deliberately
includes the messy cases a real shoebox has: blank tip lines, city health-mandate
surcharges, auto-gratuity, a scanned PDF invoice, a crumpled/rotated photo, a
personal purchase, and an exact re-scan (duplicate).

    python demo/make_receipts.py            # writes demo/receipts/* (16 hand-built cases)
    python demo/make_receipts.py --bulk 120 # also writes demo/receipts_bulk/* (randomized shoebox)
"""

from __future__ import annotations

import json
import random
from pathlib import Path

from PIL import Image, ImageDraw, ImageFilter, ImageFont

OUT = Path(__file__).resolve().parent / "receipts"
FONT_CANDIDATES = ["C:/Windows/Fonts/consola.ttf", "/usr/share/fonts/truetype/dejavu/DejaVuSansMono.ttf"]
BOLD_CANDIDATES = ["C:/Windows/Fonts/consolab.ttf", "/usr/share/fonts/truetype/dejavu/DejaVuSansMono-Bold.ttf"]


def _font(candidates: list[str], size: int):
    for path in candidates:
        if Path(path).exists():
            return ImageFont.truetype(path, size)
    return ImageFont.load_default()


# (filename, header lines, items, tax, surcharges, tip ("blank" | number | None), footer lines)
RECEIPTS = [
    ("01_copper_kettle_bistro.jpg", ["COPPER KETTLE BISTRO", "418 Larkin Row, Oakview CA", "2026-11-03  12:41  Table 7  Guests 3"],
     [("Harvest salad", 14.00), ("Brick-oven pizza", 22.50), ("Grilled salmon", 29.00), ("Sparkling water x3", 9.00)],
     6.49, [("Oakview Health Mandate 4%", 2.98)], "blank", ["Sign: ______________", "Thank you!"]),
    ("02_lumen_cloud_invoice.pdf", ["LUMEN CLOUD SOFTWARE LLC", "INVOICE #LC-20931", "Invoice date: 2026-10-01", "Bill to: Studio North Design"],
     [("Team plan - 5 seats (Oct)", 125.00), ("Extra storage 200GB", 15.00)], 0.00, [], None, ["Amount due: paid by card", "Net 0 - thank you"]),
    ("03_northline_air.png", ["NORTHLINE AIR", "E-TICKET RECEIPT", "Issued 2026-09-18", "OAK -> SEA  Flight NL 482", "Passenger: J. RIVERA"],
     [("Base fare", 268.00), ("Seat selection", 24.00)], 31.40, [("Sept. 11 Security Fee", 5.60)], None, ["Purpose: client workshop"]),
    ("04_bean_and_brass.jpg", ["BEAN & BRASS COFFEE", "77 Mill St", "2026-11-12 08:15"],
     [("Oat latte", 5.75), ("Drip coffee", 3.25), ("Almond croissant", 4.50)], 1.18, [], 2.00, ["Mtg: roadmap w/ Priya K."]),
    ("05_harbor_inn.pdf", ["THE HARBOR INN", "Folio 55120", "Arrive 2026-09-18  Depart 2026-09-20", "Guest: J. Rivera"],
     [("Room - 2 nights @ 189.00", 378.00), ("Parking - 2 nights", 44.00)], 52.92, [("Tourism assessment", 7.56)], None, ["Balance: 0.00"]),
    ("06_paperworks_supply.jpg", ["PAPERWORKS OFFICE SUPPLY", "Store #212", "11/20/2026  16:02"],
     [("Printer toner black", 68.99), ("Copy paper 5 ream", 42.50), ("Desk organizer", 18.25)], 11.07, [], None, ["VISA ****4417"]),
    ("07_mesa_verde_cantina.jpg", ["MESA VERDE CANTINA", "2026-10-22  19:30", "Party of 8"],
     [("Tacos platter x2", 64.00), ("Guacamole x2", 24.00), ("Enchiladas x4", 76.00), ("Agua fresca x8", 40.00)],
     17.34, [("Auto-gratuity 18% (8+)", 36.72)], 0.00, ["Client dinner - Halvorsen Co."]),
    ("08_greenleaf_market.png", ["GREENLEAF MARKET", "2026-11-08 10:12"],
     [("Organic eggs", 6.49), ("Sourdough loaf", 7.99), ("Kids cereal", 5.49), ("Laundry detergent", 14.99)], 1.80, [], None, ["Member savings 2.00"]),
    ("09_brightpath_ads.pdf", ["BRIGHTPATH LOCAL ADS", "Statement 2026-10", "Account: Studio North Design"],
     [("Sponsored listing - Oct", 150.00), ("Flyer design & print run", 85.00)], 0.00, [], None, ["Paid in full 2026-10-31"]),
    ("10_cedar_counsel.pdf", ["CEDAR & PINE CPA GROUP", "Invoice 2026-118", "Date: 2026-11-15"],
     [("Quarterly bookkeeping review", 300.00), ("Estimated tax worksheet", 120.00)], 0.00, [], None, ["Due on receipt"]),
    ("11_fogline_ramen.jpg", ["FOGLINE RAMEN", "2026-11-18 13:05  Seat 4"],
     [("Tonkotsu ramen", 17.00), ("Shoyu ramen", 16.00), ("Gyoza", 8.00)], 3.69,
     [("Healthy City surcharge", 1.23)], "blank", ["Tip: ______", "Total: ______"]),
    ("12_voltway_charging.png", ["VOLTWAY EV CHARGING", "Session 88-1932", "2026-10-09 07:44"],
     [("Energy 42.3 kWh @ 0.48", 20.30), ("Idle fee", 2.00)], 1.78, [], None, ["Station: Oakview Hub 3"]),
    ("13_pixelforge_monthly.jpg", ["PIXELFORGE STOCK MEDIA", "Receipt 2026-11-02", "Plan: Pro monthly"],
     [("Pro subscription", 29.00)], 2.54, [], None, ["Card ending 4417"]),
    ("14_stage_left_theater.jpg", ["STAGE LEFT THEATER", "2026-10-11 Eve show", "2 x Orchestra"],
     [("Tickets x2", 180.00), ("Booking fee", 12.00)], 0.00, [], None, ["Hosted client: Halvorsen Co."]),
    ("15_quickship_courier.png", ["QUICKSHIP COURIER", "Waybill QS-77120", "2026-11-21"],
     [("Overnight envelope", 34.50), ("Signature required", 6.00)], 0.00, [("Fuel surcharge", 4.05)], None, ["Shipper: Studio North Design"]),
    ("16_copper_kettle_rescan.jpg", None, None, None, None, None, None),  # exact duplicate of 01
]


def render(header, items, tax, surcharges, tip, footer, rotate=0.0, crumple=False) -> Image.Image:
    font, bold = _font(FONT_CANDIDATES, 22), _font(BOLD_CANDIDATES, 26)
    lines: list[tuple[str, object]] = [(header[0], bold)] + [(text, font) for text in header[1:]] + [("-" * 34, font)]
    subtotal = round(sum(price for _, price in items), 2)
    lines += [(f"{name[:24]:<24}{price:>10.2f}", font) for name, price in items]
    lines += [("-" * 34, font), (f"{'SUBTOTAL':<24}{subtotal:>10.2f}", font)]
    lines += [(f"{label[:24]:<24}{amount:>10.2f}", font) for label, amount in surcharges]
    lines.append((f"{'SALES TAX':<24}{tax:>10.2f}", font))
    pre_tip = round(subtotal + tax + sum(a for _, a in surcharges), 2)
    if tip == "blank":
        lines += [(f"{'CHECK TOTAL':<24}{pre_tip:>10.2f}", bold), (f"{'TIP':<24}{'_______':>10}", font),
                  (f"{'TOTAL':<24}{'_______':>10}", bold)]
    else:
        if isinstance(tip, (int, float)):
            lines.append((f"{'TIP':<24}{tip:>10.2f}", font))
            pre_tip = round(pre_tip + tip, 2)
        lines.append((f"{'TOTAL':<24}{pre_tip:>10.2f}", bold))
    lines += [("", font)] + [(text, font) for text in footer if not text.startswith(("Tip:", "Total:"))]

    width, height = 520, 70 + 34 * len(lines)
    img = Image.new("RGB", (width, height), (250, 248, 240))
    draw = ImageDraw.Draw(img)
    y = 35
    for text, face in lines:
        draw.text((30, y), text, fill=(30, 30, 30), font=face)
        y += 34
    if crumple:
        rng = random.Random(7)
        for _ in range(9):
            x0 = rng.randint(0, width)
            draw.line([(x0, 0), (x0 + rng.randint(-120, 120), height)], fill=(222, 218, 205), width=2)
        img = img.filter(ImageFilter.GaussianBlur(0.6))
    if rotate:
        img = img.rotate(rotate, expand=True, fillcolor=(120, 110, 95))
    return img


BULK_MERCHANTS = {
    "meals": ["SALT & EMBER GRILL", "LITTLE HARBOR DELI", "RIVERSTONE TAQUERIA", "OLIVE BRANCH CAFE", "NIMBUS NOODLE BAR"],
    "office": ["DESKLINE SUPPLY CO", "INKWELL STATIONERS", "CORNER COPY CENTER"],
    "software": ["TALLYBOOK APP", "SKETCHGRID STUDIO", "PACKETMAIL PRO"],
    "travel": ["CITYLINK RAIL", "BLUEWAY SHUTTLE", "SKYPORT PARKING"],
    "vehicle": ["PRAIRIE FUEL STOP", "QUICKLUBE AUTO"],
    "personal": ["HOMEBODY GOODS", "PETAL & PAW STORE"],
}
BULK_ITEMS = {
    "meals": [("Lunch special", 14.5), ("Soup + half sandwich", 12.0), ("Iced tea", 3.5), ("Burrito bowl", 13.25), ("Noodle bowl", 16.0)],
    "office": [("Printer paper", 9.99), ("Gel pens 12pk", 11.49), ("Shipping labels", 17.25), ("USB-C hub", 34.99)],
    "software": [("Monthly plan", 19.0), ("Annual add-on", 48.0), ("Seat upgrade", 12.0)],
    "travel": [("Fare", 27.5), ("Day pass", 15.0), ("Parking 1 day", 22.0)],
    "vehicle": [("Unleaded 11.2 gal", 46.82), ("Oil change", 59.99), ("Wiper blades", 24.0)],
    "personal": [("Throw pillow", 24.99), ("Dog treats", 12.49), ("Scented candle", 18.0)],
}


def bulk(count: int) -> None:
    rng = random.Random(2026)
    out = OUT.parent / "receipts_bulk"
    out.mkdir(parents=True, exist_ok=True)
    categories = list(BULK_MERCHANTS)
    truth = {}
    for index in range(count):
        category = rng.choices(categories, weights=[5, 3, 2, 2, 2, 1])[0]
        merchant = rng.choice(BULK_MERCHANTS[category])
        day = f"2026-{rng.randint(1, 11):02d}-{rng.randint(1, 28):02d}"
        items = [(name, round(price * rng.uniform(0.85, 1.25), 2)) for name, price in rng.sample(BULK_ITEMS[category], rng.randint(1, 3))]
        subtotal = sum(price for _, price in items)
        tax = 0.0 if category == "software" else round(subtotal * 0.0825, 2)
        tip = ("blank" if rng.random() < 0.3 else round(subtotal * 0.18, 2)) if category == "meals" else None
        img = render([merchant, f"{day} {rng.randint(7, 21):02d}:{rng.randint(0, 59):02d}", f"Txn {rng.randint(10000, 99999)}"],
                     items, tax, [], tip, ["Thank you"], rotate=rng.choice([0, 0, 0, 2.5, -3.0]), crumple=rng.random() < 0.3)
        suffix = rng.choices([".jpg", ".png", ".pdf"], weights=[6, 2, 2])[0]
        path = out / f"bulk_{index + 1:04d}{suffix}"
        printed_items = [round(price, 2) for _, price in items]
        pre_tip = round(round(sum(printed_items), 2) + tax, 2)
        truth[path.name] = {
            "merchant": merchant, "date": day, "category": category,
            "total": pre_tip if tip in ("blank", None) else round(pre_tip + tip, 2),
            "tip_blank": tip == "blank",
        }
        if suffix == ".pdf":
            img.save(path, "PDF", resolution=150)
        else:
            img.save(path, "JPEG" if suffix == ".jpg" else "PNG", **({"quality": 80} if suffix == ".jpg" else {}))
    (out / "ground_truth.json").write_text(json.dumps(truth, indent=1), encoding="utf-8")
    print(f"wrote {count} bulk receipts + ground_truth.json to {out}")


def main() -> None:
    OUT.mkdir(parents=True, exist_ok=True)
    first = None
    for index, (name, header, items, tax, surcharges, tip, footer) in enumerate(RECEIPTS):
        path = OUT / name
        if header is None:
            path.write_bytes(first.read_bytes())
            continue
        img = render(header, items, tax, surcharges, tip, footer,
                     rotate=4.5 if index in (6, 10) else 0.0, crumple=index in (0, 10))
        if path.suffix == ".pdf":
            img.save(path, "PDF", resolution=150)
        elif path.suffix == ".png":
            img.save(path, "PNG")
        else:
            img.save(path, "JPEG", quality=85)
        first = first or path
    print(f"wrote {len(RECEIPTS)} receipts to {OUT}")


if __name__ == "__main__":
    import sys

    main()
    if "--bulk" in sys.argv:
        bulk(int(sys.argv[sys.argv.index("--bulk") + 1]))
