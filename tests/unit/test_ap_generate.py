"""The synthetic invoices must be what the ground truth says they are, or every AP eval lies."""

from collections import Counter
from datetime import date
from decimal import Decimal
from pathlib import Path

import pytest

from data.ap.generate import APPROVAL_THRESHOLD, MIX, VAT_RATE, ApData, generate_ap, money, write

ANCHOR = date(2026, 12, 21)


@pytest.fixture(scope="module")
def ap() -> ApData:
    return generate_ap(ANCHOR)


def test_deterministic(ap: ApData) -> None:
    again = generate_ap(ANCHOR)
    assert [i.truth() for i in again.invoices] == [i.truth() for i in ap.invoices]
    assert again.purchase_orders == ap.purchase_orders


def test_mix_matches_plan(ap: ApData) -> None:
    counts = Counter(inv.planted or "none" for inv in ap.invoices)
    assert counts["none"] == MIX["clean"] + MIX["large"]
    for kind, n in MIX.items():
        if kind not in ("clean", "large"):
            assert counts[kind] == n, kind


def test_po_ids_unique_and_separate_from_ops_pos(ap: ApData) -> None:
    ids = [po.po_id for po in ap.purchase_orders]
    assert len(ids) == len(set(ids))
    assert all(i >= "PO-500001" for i in ids)


def test_clean_invoices_match_their_pos(ap: ApData) -> None:
    pos = {po.po_id: po for po in ap.purchase_orders}
    for inv in ap.invoices:
        if inv.planted is not None:
            continue
        assert inv.net == sum(line.line_total for line in inv.lines)
        assert inv.vat == money(inv.net * VAT_RATE)
        assert inv.total == inv.net + inv.vat
        for line in inv.lines:
            po = pos[line.po_ref]  # type: ignore[index]
            assert po.received_date is not None and po.received_date <= inv.invoice_date
            assert po.received_qty == line.qty == po.qty
            assert line.line_total == money(line.unit_price * line.qty)


def test_large_invoices_need_approval_and_clean_small_ones_do_not(ap: ApData) -> None:
    clean = [i for i in ap.invoices if i.planted is None]
    assert sum(i.net > APPROVAL_THRESHOLD for i in clean) >= MIX["large"]
    assert sum(i.net <= APPROVAL_THRESHOLD for i in clean) >= MIX["clean"] - 2


def test_each_planted_problem_is_really_there(ap: ApData) -> None:
    pos = {po.po_id: po for po in ap.purchase_orders}
    by_id = {i.invoice_id: i for i in ap.invoices}
    for inv in ap.invoices:
        if inv.planted == "unknown_po":
            assert any(
                ln.po_ref and ln.po_ref not in pos and ln.true_po_id is None for ln in inv.lines
            )
        elif inv.planted == "missing_po_ref":
            assert any(ln.po_ref is None and ln.true_po_id in pos for ln in inv.lines)
        elif inv.planted == "not_received":
            assert any(pos[ln.po_ref].received_date is None for ln in inv.lines if ln.po_ref)
        elif inv.planted == "qty_over_received":
            assert any((pos[ln.po_ref].received_qty or 0) < ln.qty for ln in inv.lines if ln.po_ref)
        elif inv.planted in ("price_over", "price_rounding"):
            # the agreed price is the product price, which the PO's other lines confirm
            assert any(ln.line_total == money(ln.unit_price * ln.qty) for ln in inv.lines)
        elif inv.planted == "arithmetic":
            assert inv.total != inv.net + inv.vat
        elif inv.planted == "resend":
            original = by_id[inv.duplicate_of]  # type: ignore[index]
            assert inv.invoice_number == original.invoice_number + "A"
            assert (inv.net, inv.supplier_id) == (original.net, original.supplier_id)
        elif inv.planted == "duplicate":
            original = by_id[inv.duplicate_of]  # type: ignore[index]
            assert original.invoice_number == inv.invoice_number
            assert original.invoice_id < inv.invoice_id
            assert original.lines == inv.lines


def test_price_over_is_6_to_15_percent_and_rounding_is_pennies(ap: ApData) -> None:
    from data.erp.generate import generate

    agreed = {p[1]: Decimal(str(p[3])) for p in generate(ANCHOR).products}
    for inv in ap.invoices:
        if inv.planted not in ("price_over", "price_rounding"):
            continue
        diffs = [ln.unit_price - money(agreed[ln.description]) for ln in inv.lines]
        worst = max(diffs)
        if inv.planted == "price_rounding":
            assert Decimal("0.01") <= worst <= Decimal("0.04")
        else:
            base = money(agreed[inv.lines[diffs.index(worst)].description])
            assert Decimal("0.05") < worst / base < Decimal("0.16")


def test_write_produces_pdfs_and_ground_truth(ap: ApData, tmp_path: Path) -> None:
    small = ApData(ap.purchase_orders, ap.invoices[:3])
    write(small, tmp_path)
    pdfs = sorted((tmp_path / "invoices").glob("*.pdf"))
    assert [p.stem for p in pdfs] == [i.invoice_id for i in small.invoices]
    assert all(p.read_bytes().startswith(b"%PDF") for p in pdfs)
    lines = (tmp_path / "ground_truth.jsonl").read_text(encoding="utf-8").splitlines()
    assert len(lines) == 3
