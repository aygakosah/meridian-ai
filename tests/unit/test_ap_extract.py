"""Extraction mapping, tested against two real prebuilt-invoice results saved as fixtures."""

import json
from datetime import date
from decimal import Decimal
from pathlib import Path

from evals.run_ap_extraction import compare, summarise
from services.ap.extract import ExtractedInvoice, from_result, result_from_json

FIXTURES = Path(__file__).parents[1] / "fixtures" / "ap"


def load(name: str) -> ExtractedInvoice:
    data = json.loads((FIXTURES / f"{name}.di.json").read_text(encoding="utf-8"))
    return from_result(result_from_json(data))


def test_header_layout_copies_the_single_po_onto_the_line() -> None:
    inv = load("INV-0001")
    assert inv.invoice_number == "BWT/2026/2856"
    assert inv.invoice_date == date(2026, 12, 11)
    assert inv.po_refs == ["PO-500001"]
    assert len(inv.lines) == 1 and inv.lines[0].po_ref == "PO-500001"
    assert inv.total == Decimal("943.38") and inv.currency == "GBP"


def test_lines_layout_keeps_a_missing_po_empty() -> None:
    inv = load("INV-0049")
    assert [ln.po_ref for ln in inv.lines] == [None, "PO-500095", "PO-500096"]
    assert inv.lines[0].qty == Decimal("6") and inv.lines[0].unit_price == Decimal("49.67")
    # two header POs, so neither is guessed onto the line without one
    assert inv.po_refs == ["PO-500095", "PO-500096"]


def test_money_is_exact_decimal() -> None:
    inv = load("INV-0049")
    assert inv.net == Decimal("862.53") and inv.vat == Decimal("172.51")
    assert str(inv.total) == "1035.04"


def test_confidence_is_kept_per_field() -> None:
    inv = load("INV-0049")
    assert 0 < inv.confidence["supplier_name"] < 1
    assert "unit_price" in inv.lines[1].confidence


def test_empty_result_is_an_empty_invoice() -> None:
    assert (
        from_result(result_from_json({"apiVersion": "x", "modelId": "m", "content": ""})).lines
        == []
    )


def line(desc: str, qty: int, price: str, total: str, po: str | None) -> dict[str, object]:
    keys = ("description", "qty", "unit_price", "line_total", "po_ref")
    return dict(zip(keys, (desc, qty, price, total, po), strict=True))


TRUTH_49 = {
    "supplier_name": "Kestrel Safety Wear",
    "invoice_number": "KSW/08028",
    "invoice_date": "2026-11-21",
    "due_date": "2026-12-21",
    "net": "862.53",
    "vat": "172.51",
    "total": "1035.04",
    "lines": [
        line("Nitrile gloves (100)", 6, "49.67", "298.02", None),
        line("Nitrile gloves (100)", 6, "49.67", "298.02", "PO-500095"),
        line("Hi-vis vest L (10)", 3, "88.83", "266.49", "PO-500096"),
    ],
}


def test_compare_all_right() -> None:
    rows = compare(TRUTH_49, load("INV-0049"))
    assert all(ok for _, ok, _ in rows), [r for r in rows if not r[1]]
    assert len(rows) == 7 + 1 + 3 * 5


def test_compare_catches_a_wrong_figure_and_a_missing_line() -> None:
    truth = json.loads(json.dumps(TRUTH_49))
    truth["total"] = "1035.40"
    truth["lines"].append(dict(truth["lines"][0]))
    wrong = {f for f, ok, _ in compare(truth, load("INV-0049")) if not ok}
    assert wrong == {"total", "line_count"}


def test_summarise_counts_errors_caught_by_confidence() -> None:
    report = summarise([("A", [("total", False, 0.4), ("net", True, 0.6), ("vat", True, 0.95)])])
    assert report["confidence_flagging"]["0.5"] == {
        "errors_caught": "1/1",
        "right_fields_flagged": 0,
    }
    assert report["confidence_flagging"]["0.7"]["right_fields_flagged"] == 1
    assert report["all_fields_right"] == 0
