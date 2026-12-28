"""Seeded synthetic ERP data for Meridian Supply Co (scaled ~1/10 of real volume).

Late deliveries are planted with the causes Tom described: about half supplier (a line waits on a
purchase order that arrives late), a quarter carrier (despatched on time, delivered late) and a
quarter internal (despatched late, no supply problem). Target on-time rate ~91%.

    uv run python -m data.erp.generate --anchor 2026-12-14   # writes nothing; see load.py
"""

from __future__ import annotations

import random
from dataclasses import dataclass, field
from datetime import date, timedelta
from typing import Any

SITES = [("LDS", "Leeds"), ("DAV", "Daventry"), ("BRS", "Bristol")]
SITE_WEIGHTS = [0.5, 0.3, 0.2]
CARRIERS = [("NWL", "Northwind Logistics"), ("PNP", "Pennine Parcels"), ("SVF", "Severn Freight")]
CARRIER_LATE_SHARE = {"NWL": 0.5, "PNP": 0.2, "SVF": 0.3}  # who causes the carrier-late orders
SUPPLIERS = [
    ("S01", "Calder Fixings Ltd"),
    ("S02", "Brightwell Timber"),
    ("S03", "Tyne Plumbing Supplies"),
    ("S04", "Marston Electrical"),
    ("S05", "Holloway Paints"),
    ("S06", "Ridgeway Tools"),
    ("S07", "Ashdown Adhesives"),
    ("S08", "Kestrel Safety Wear"),
]
SUPPLIER_LATE_WEIGHT = [3, 1, 2, 1, 1, 1, 4, 1]  # Ashdown and Calder are the worst offenders
REGIONS = ["Yorkshire", "North West", "Midlands", "South West", "London", "North East"]
PRODUCT_WORDS = {
    "S01": ["Wood screws 4x40 (200)", "Wall plugs brown (100)", "Coach bolts M10 (25)"],
    "S02": ["CLS timber 38x63 2.4m", "Plywood sheet 18mm", "Treated batten 25x50 3.6m"],
    "S03": ["Copper pipe 15mm 3m", "Push-fit elbow 15mm (10)", "Radiator valve set"],
    "S04": ["Twin and earth cable 2.5mm 50m", "Consumer unit 10-way", "LED batten 5ft"],
    "S05": ["Trade emulsion white 10L", "Masonry paint 10L", "Undercoat 2.5L"],
    "S06": ["Claw hammer 20oz", "Spirit level 1200mm", "Utility knife (10)"],
    "S07": ["Grab adhesive C3 (12)", "PVA bond 5L", "Silicone sealant clear (12)"],
    "S08": ["Hi-vis vest L (10)", "Safety boots size 9", "Nitrile gloves (100)"],
}


@dataclass
class Erp:
    sites: list[tuple[str, str]] = field(default_factory=lambda: list(SITES))
    customers: list[tuple[str, str, str, str, float]] = field(default_factory=list)
    carriers: list[tuple[str, str]] = field(default_factory=lambda: list(CARRIERS))
    suppliers: list[tuple[str, str]] = field(default_factory=lambda: list(SUPPLIERS))
    products: list[tuple[str, str, str, float]] = field(default_factory=list)
    purchase_orders: list[tuple[str, str, str, str, int, date, date | None]] = field(
        default_factory=list
    )
    orders: list[tuple[str, str, str, date, date, str]] = field(default_factory=list)
    order_lines: list[tuple[str, int, str, int, str | None]] = field(default_factory=list)
    shipments: list[tuple[str, str, str, date, date | None]] = field(default_factory=list)


def working_days_after(d: date, n: int) -> date:
    while n > 0:
        d += timedelta(days=1)
        if d.weekday() < 5:
            n -= 1
    return d


def generate(
    anchor: date,
    seed: int = 6,
    # Orders fall due 1 to 5 days after they are placed, so the first days are thin. Start before
    # the 62 days the tools answer for, or "last month" would be missing its first orders.
    history_days: int = 70,
    future_days: int = 10,
    orders_per_day: int = 130,
) -> Erp:
    rng = random.Random(seed)
    erp = Erp()
    prefixes = [
        "Aire",
        "Pennine",
        "Fosse",
        "Mendip",
        "Wolds",
        "Trent",
        "Chiltern",
        "Dales",
        "Severn",
        "Cotswold",
        "Humber",
        "Peak",
    ]
    kinds = [
        "Builders Merchants",
        "Construction",
        "Joinery",
        "Housing Association",
        "Plumbing & Heating",
        "Electrical Contractors",
        "Property Maintenance",
        "Homes",
    ]
    for i in range(1, 121):
        segment = "key_account" if i <= 12 else ("trade" if i <= 90 else "retail")
        target = 0.95 if segment == "key_account" else 0.90
        name = f"{rng.choice(prefixes)} {rng.choice(kinds)}"
        erp.customers.append((f"C{i:04d}", f"{name} ({i})", segment, rng.choice(REGIONS), target))
    n = 1
    for sid, _ in SUPPLIERS:
        for desc in PRODUCT_WORDS[sid]:
            erp.products.append((f"SKU-{n:04d}", desc, sid, round(rng.uniform(3, 180), 2)))
            n += 1
    sku_supplier = {p[0]: p[2] for p in erp.products}
    skus = [p[0] for p in erp.products]
    late_suppliers = [s for s, _ in SUPPLIERS]

    order_n, po_n, sh_n = 100001, 200001, 300001
    start = anchor - timedelta(days=history_days)
    day = start
    while day <= anchor + timedelta(days=future_days):
        if day.weekday() >= 5 or day > anchor:  # orders are only placed up to today
            day += timedelta(days=1)
            continue
        for _ in range(int(orders_per_day * rng.uniform(0.85, 1.15))):
            cust = rng.choice(erp.customers)
            site = rng.choices([s for s, _ in SITES], SITE_WEIGHTS)[0]
            promised = working_days_after(day, rng.choice([1, 2, 2, 3]))
            oid = f"SO-{order_n}"
            order_n += 1
            # decide the fate: on time, or late for a planted cause
            r = rng.random()
            cause = (
                None
                if r < 0.91
                else ("supplier" if r < 0.955 else ("carrier" if r < 0.9775 else "internal"))
            )
            lines: list[list[Any]] = []
            for ln in range(1, rng.randint(1, 4) + 1):
                sku = rng.choice(skus)
                lines.append([oid, ln, sku, rng.randint(1, 40), None])
            despatch = promised - timedelta(days=1)  # despatch the working day before
            if despatch.weekday() >= 5:
                despatch -= timedelta(days=despatch.weekday() - 4)
            delivered: date | None = promised
            if cause == "supplier":
                sup = rng.choices(late_suppliers, SUPPLIER_LATE_WEIGHT)[0]
                sku = rng.choice([s for s in skus if sku_supplier[s] == sup])
                lines[0][2] = sku
                expected = despatch - timedelta(days=rng.randint(1, 3))
                received = despatch + timedelta(days=rng.randint(1, 4))
                po = f"PO-{po_n}"
                po_n += 1
                erp.purchase_orders.append(
                    (
                        po,
                        sup,
                        site,
                        sku,
                        lines[0][3] * 5,
                        expected,
                        received if received <= anchor else None,
                    )
                )
                lines[0][4] = po
                despatch = received
                delivered = working_days_after(received, 1)
            elif cause == "carrier":
                carrier = rng.choices(list(CARRIER_LATE_SHARE), list(CARRIER_LATE_SHARE.values()))[
                    0
                ]
                delivered = working_days_after(promised, rng.randint(1, 3))
            elif cause == "internal":
                despatch = promised + timedelta(days=rng.randint(0, 2))
                delivered = working_days_after(despatch, 1)
            if cause != "carrier":
                carrier = rng.choices([c for c, _ in CARRIERS], [0.45, 0.35, 0.2])[0]
            # what has happened by the anchor date
            if rng.random() < 0.01:
                status, despatched_on, delivered_on = "cancelled", None, None
            elif despatch > anchor:
                status = "picking" if despatch <= anchor + timedelta(days=1) else "open"
                despatched_on, delivered_on = None, None
            else:
                despatched_on = despatch
                delivered_on = delivered if delivered and delivered <= anchor else None
                status = "delivered" if delivered_on else "despatched"
            erp.orders.append((oid, cust[0], site, day, promised, status))
            erp.order_lines.extend(tuple(x) for x in lines)
            if despatched_on:
                erp.shipments.append((f"SH-{sh_n}", oid, carrier, despatched_on, delivered_on))
                sh_n += 1
        day += timedelta(days=1)
    return erp


if __name__ == "__main__":
    import argparse

    ap = argparse.ArgumentParser()
    ap.add_argument("--anchor", type=date.fromisoformat, default=date.today())
    a = ap.parse_args()
    e = generate(a.anchor)
    print({k: len(v) for k, v in vars(e).items()})
