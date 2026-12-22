"""Seeded synthetic supplier invoices for the AP pipeline (Week 7). Synthetic data only.

Every invoice bills purchase orders (POs) that exist in the ERP. A share of invoices carries one
planted problem; the ground-truth file records it so the pipeline's decisions can be graded.
Money is Decimal throughout: floats cannot represent pence exactly.

    uv run python -m data.ap.generate --anchor 2026-12-21     # writes data/ap/out/

The AP purchase orders are loaded into the ERP with everything else by data/erp/load.py.
"""

from __future__ import annotations

import argparse
import json
import random
from dataclasses import asdict, dataclass, replace
from datetime import date, timedelta
from decimal import ROUND_HALF_UP, Decimal
from pathlib import Path

from data.erp.generate import SITES, SUPPLIERS, generate

SEED = 7103  # independent of the ERP's seed, so adding invoices never changes the ops data
PENNY = Decimal("0.01")
VAT_RATE = Decimal("0.20")
APPROVAL_THRESHOLD = Decimal("5000.00")  # NET, excluding VAT (Financial Controller, 22 Dec)

# How many invoices of each kind, for the default 100. "clean" and "large" have no problem;
# "large" is over the approval threshold, so it must wait for a person even though it matches.
MIX = {
    "clean": 58,
    "large": 10,
    "price_over": 6,  # unit price 6-15% above the PO price
    "price_rounding": 4,  # unit price a few pence above: inside any sensible tolerance?
    "qty_over_received": 5,  # bills the PO quantity, but the warehouse received fewer
    "not_received": 4,  # bills a PO the warehouse has not received yet
    "unknown_po": 3,  # quotes a PO number that does not exist
    "missing_po_ref": 5,  # one line has no PO number, and uses the supplier's own wording
    "duplicate": 2,  # the same invoice sent again
    "resend": 1,  # the same bill under a new number ("1234A"): the kind that costs Meridian money
    "arithmetic": 2,  # the printed total is not net + VAT
}

SUPPLIER_DETAILS = {
    "S01": ("Unit 4, Calder Business Park, Halifax", "CF-{n:05d}"),
    "S02": ("Mill Lane Sawmills, Hexham", "BWT/{year}/{n:04d}"),
    "S03": ("12 Quayside Trading Estate, Gateshead", "TPS{n:06d}"),
    "S04": ("Marston House, Coventry Road, Nuneaton", "ME-INV-{n}"),
    "S05": ("Holloway Works, Kidderminster", "HP {n:05d}"),
    "S06": ("Ridgeway Industrial Park, Swindon", "RT{n:05d}"),
    "S07": ("Ashdown Chemicals Site, Crawley", "ASH-{n:05d}"),
    "S08": ("Kestrel Court, Wakefield", "KSW/{n:05d}"),
}

# Who raised the PO: price queries go to them, and they may not approve its invoice.
BUYERS = {
    "S01": "J. Patel", "S02": "S. Nowak", "S03": "M. Reid", "S04": "S. Nowak",
    "S05": "M. Reid", "S06": "J. Patel", "S07": "M. Reid", "S08": "J. Patel",
}  # fmt: skip

# How a supplier might word the same product on its own invoice. Used on lines with no PO number:
# with identical wording a string comparison would do, and no model would be needed.
SUPPLIER_WORDING = {
    "Wood screws 4x40 (200)": "Screws, wood, 4.0 x 40mm, box 200",
    "Wall plugs brown (100)": "Brown plastic wall plug pk100",
    "Coach bolts M10 (25)": "M10 coach bolt, bag of 25",
    "CLS timber 38x63 2.4m": "38 x 63mm CLS studwork 2400mm",
    "Plywood sheet 18mm": "18mm ply, full sheet",
    "Treated batten 25x50 3.6m": "Roofing batten treated 25 x 50 x 3600",
    "Copper pipe 15mm 3m": "15mm copper tube, 3 metre length",
    "Push-fit elbow 15mm (10)": "15mm P/F elbow, pack of 10",
    "Radiator valve set": "Rad valve kit",
    "Twin and earth cable 2.5mm 50m": "T&E 2.5mm, 50m drum",
    "Consumer unit 10-way": "10 way fuse board",
    "LED batten 5ft": "5ft LED strip light fitting",
    "Trade emulsion white 10L": "White trade matt emulsion 10 ltr",
    "Masonry paint 10L": "Exterior masonry 10 ltr",
    "Undercoat 2.5L": "2.5 ltr undercoat",
    "Claw hammer 20oz": "20oz hammer, claw",
    "Spirit level 1200mm": "Level, 1.2m",
    "Utility knife (10)": "Trimming knives, box 10",
    "Grab adhesive C3 (12)": "C3 grab adhesive tubes, case 12",
    "PVA bond 5L": "PVA adhesive 5 ltr",
    "Silicone sealant clear (12)": "Clear silicone, 12 x tubes",
    "Hi-vis vest L (10)": "High visibility waistcoat, large, pk10",
    "Safety boots size 9": "Work boot, steel toe, UK 9",
    "Nitrile gloves (100)": "Disposable nitrile glove, box of 100",
}


def money(x: Decimal | float | int) -> Decimal:
    return Decimal(str(x)).quantize(PENNY, rounding=ROUND_HALF_UP)


@dataclass(frozen=True)
class PurchaseOrder:
    po_id: str
    supplier_id: str
    site_id: str
    sku: str
    qty: int
    expected_date: date
    received_date: date | None
    received_qty: int | None

    @property
    def raised_by(self) -> str:
        return BUYERS[self.supplier_id]

    def erp_row(self) -> tuple[object, ...]:
        """Column order of erp.purchase_orders."""
        return (
            self.po_id,
            self.supplier_id,
            self.site_id,
            self.sku,
            self.qty,
            self.expected_date,
            self.received_date,
            self.received_qty,
            self.raised_by,
        )


@dataclass(frozen=True)
class InvoiceLine:
    description: str
    qty: int
    unit_price: Decimal
    line_total: Decimal
    po_ref: str | None  # as printed; None = no PO number on the line
    true_po_id: str | None  # what the line really bills; None = no such PO exists


@dataclass(frozen=True)
class Invoice:
    invoice_id: str  # our file name, e.g. INV-0001 (not the supplier's number)
    supplier_id: str
    supplier_name: str
    supplier_address: str
    invoice_number: str
    invoice_date: date
    due_date: date
    site_id: str
    lines: tuple[InvoiceLine, ...]
    net: Decimal
    vat: Decimal
    total: Decimal
    planted: str | None  # None = no problem planted
    template: str  # "lines": PO number per line | "header": one PO number in the header
    duplicate_of: str | None = None

    def truth(self) -> dict[str, object]:
        d = asdict(self)
        d["lines"] = [asdict(line) for line in self.lines]
        out: dict[str, object] = json.loads(json.dumps(d, default=str))
        return out


@dataclass
class ApData:
    purchase_orders: list[PurchaseOrder]
    invoices: list[Invoice]


def generate_ap(anchor: date, n_invoices: int = 100, seed: int = SEED) -> ApData:
    rng = random.Random(seed)
    products = generate(anchor).products  # (sku, description, supplier_id, unit_price)
    by_supplier = {s: [p for p in products if p[2] == s] for s, _ in SUPPLIERS}
    names = dict(SUPPLIERS)
    sites = [s for s, _ in SITES]

    kinds = [k for k, n in MIX.items() for _ in range(round(n * n_invoices / 100))]
    kinds = (kinds + ["clean"] * n_invoices)[:n_invoices]
    rng.shuffle(kinds)
    # A duplicate needs an earlier invoice to copy: keep duplicates out of the first ten.
    for i, k in enumerate(kinds[:10]):
        if k in ("duplicate", "resend"):
            j = next(j for j in range(10, n_invoices) if kinds[j] not in ("duplicate", "resend"))
            kinds[i], kinds[j] = kinds[j], kinds[i]

    pos: list[PurchaseOrder] = []
    invoices: list[Invoice] = []
    counters = {s: rng.randint(1000, 9000) for s, _ in SUPPLIERS}
    po_n = 500001

    def new_po(
        supplier: str,
        site: str,
        product: tuple[str, str, str, float],
        target: float,
        received: date | None,
    ) -> PurchaseOrder:
        nonlocal po_n
        qty = max(1, round(target / product[3]))
        expected = (received or anchor + timedelta(days=rng.randint(1, 10))) - timedelta(
            days=rng.randint(0, 3)
        )
        po = PurchaseOrder(
            f"PO-{po_n}", supplier, site, product[0], qty, expected, received,
            qty if received else None,
        )  # fmt: skip
        po_n += 1
        pos.append(po)
        return po

    for idx, kind in enumerate(kinds, start=1):
        inv_id = f"INV-{idx:04d}"
        if kind in ("duplicate", "resend"):
            originals = [inv for inv in invoices if inv.planted is None and not inv.duplicate_of]
            original = rng.choice(originals)
            copy = replace(
                original, invoice_id=inv_id, planted=kind, duplicate_of=original.invoice_id
            )
            if kind == "resend":
                sent = min(anchor, original.invoice_date + timedelta(days=5))
                copy = replace(
                    copy,
                    invoice_number=original.invoice_number + "A",
                    invoice_date=sent,
                    due_date=sent + timedelta(days=30),
                )
            invoices.append(copy)
            continue

        supplier = rng.choice([s for s, _ in SUPPLIERS])
        site = rng.choices(sites, [0.5, 0.3, 0.2])[0]
        invoice_date = anchor - timedelta(days=rng.randint(1, 30))
        n_lines = 1 if kind == "large" else rng.choice([1, 1, 2, 2, 3, 4])
        # Clean invoices stay under the threshold; large ones go over it.
        per_line = (
            rng.uniform(5500, 11000) if kind == "large"
            else rng.uniform(80, min(1500.0, 4000 / (n_lines * 1.2)))
        )  # fmt: skip
        problem_line = rng.randrange(n_lines)

        lines: list[InvoiceLine] = []
        for li in range(n_lines):
            product = rng.choice(by_supplier[supplier])
            received = invoice_date - timedelta(days=rng.randint(1, 6))
            planted_here = li == problem_line
            if planted_here and kind == "not_received":
                po = new_po(supplier, site, product, per_line, None)
            else:
                po = new_po(supplier, site, product, per_line, received)
            qty, price = po.qty, money(product[3])
            po_ref: str | None = po.po_id
            true_po: str | None = po.po_id
            if planted_here:
                if kind == "price_over":
                    price = money(price * Decimal(str(1 + rng.uniform(0.06, 0.15))))
                elif kind == "price_rounding":
                    price = price + PENNY * rng.randint(1, 4)
                elif kind == "qty_over_received":
                    short = max(1, round(po.qty * rng.uniform(0.1, 0.3)))
                    pos[-1] = replace(po, received_qty=po.qty - short)
                elif kind == "unknown_po":
                    pos.pop()  # the PO was never raised
                    po_ref, true_po = f"PO-{rng.randint(590000, 599999)}", None
                elif kind == "missing_po_ref":
                    po_ref = None
            wording = product[1] if po_ref else SUPPLIER_WORDING[product[1]]
            lines.append(InvoiceLine(wording, qty, price, money(price * qty), po_ref, true_po))

        net = money(sum((line.line_total for line in lines), Decimal(0)))
        vat = money(net * VAT_RATE)
        total = net + vat
        if kind == "arithmetic":
            total = total + money(rng.choice([10, 25, 100, 0.9]))
        address, fmt = SUPPLIER_DETAILS[supplier]
        counters[supplier] += rng.randint(1, 40)
        number = fmt.format(n=counters[supplier], year=invoice_date.year)
        one_po = n_lines == 1 and lines[0].po_ref is not None
        invoices.append(
            Invoice(
                inv_id, supplier, names[supplier], address, number, invoice_date,
                invoice_date + timedelta(days=30), site, tuple(lines), net, vat, total,
                None if kind in ("clean", "large") else kind,
                "header" if one_po and rng.random() < 0.5 else "lines",
            )
        )  # fmt: skip

    # Received POs nobody has invoiced yet: realistic noise for description matching.
    for _ in range(max(5, n_invoices // 5)):
        supplier = rng.choice([s for s, _ in SUPPLIERS])
        new_po(
            supplier, rng.choice(sites), rng.choice(by_supplier[supplier]),
            rng.uniform(80, 1500), anchor - timedelta(days=rng.randint(1, 30)),
        )  # fmt: skip
    return ApData(pos, invoices)


def write(data: ApData, out: Path) -> None:
    from data.ap.render import render_invoice

    (out / "invoices").mkdir(parents=True, exist_ok=True)
    with (out / "ground_truth.jsonl").open("w", encoding="utf-8") as f:
        for inv in data.invoices:
            render_invoice(inv, out / "invoices" / f"{inv.invoice_id}.pdf")
            f.write(json.dumps(inv.truth()) + "\n")


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--anchor", type=date.fromisoformat, default=date.today())
    ap.add_argument("--out", type=Path, default=Path(__file__).parent / "out")
    a = ap.parse_args()
    data = generate_ap(a.anchor)
    write(data, a.out)
    planted: dict[str, int] = {}
    for inv in data.invoices:
        planted[inv.planted or "none"] = planted.get(inv.planted or "none", 0) + 1
    over = sum(inv.net > APPROVAL_THRESHOLD for inv in data.invoices)
    print(f"{len(data.invoices)} invoices, {len(data.purchase_orders)} POs -> {a.out}")
    print(f"planted: {planted}; over £{APPROVAL_THRESHOLD} net: {over}")


if __name__ == "__main__":
    main()
