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
APPROVAL_THRESHOLD = Decimal("5000.00")  # gross total; the Financial Controller confirms in step 3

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
    "missing_po_ref": 5,  # one line has no PO number; it can be matched by description
    "duplicate": 3,  # the same invoice sent again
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
        if k == "duplicate":
            j = next(j for j in range(10, n_invoices) if kinds[j] != "duplicate")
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
        if kind == "duplicate":
            originals = [inv for inv in invoices if inv.planted is None and not inv.duplicate_of]
            original = rng.choice(originals)
            copy = replace(original, invoice_id=inv_id, planted="duplicate")
            invoices.append(replace(copy, duplicate_of=original.invoice_id))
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
            lines.append(InvoiceLine(product[1], qty, price, money(price * qty), po_ref, true_po))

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
    over = sum(inv.total > APPROVAL_THRESHOLD for inv in data.invoices)
    print(f"{len(data.invoices)} invoices, {len(data.purchase_orders)} POs -> {a.out}")
    print(f"planted: {planted}; over £{APPROVAL_THRESHOLD}: {over}")


if __name__ == "__main__":
    main()
