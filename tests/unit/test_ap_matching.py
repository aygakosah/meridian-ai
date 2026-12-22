"""The Financial Controller's rules, one test per rule and per boundary. If one of these fails,
Meridian pays something it should not, or a clerk is asked about something that was fine."""

import asyncio
from datetime import date
from decimal import Decimal as D
from typing import Any

import pytest

from data.ap.erp_view import in_memory_erp
from data.ap.generate import generate_ap
from evals.run_ap_matching import run_all
from services.ap.erp import InMemoryErp, InMemoryLedger, PoRecord
from services.ap.extract import ExtractedInvoice, ExtractedLine
from services.ap.matching import Code, Decision, Outcome, check_invoice
from services.ap.rules import ApRules, add_working_days
from services.ap.suggest import SameProduct, Suggestion, decide

TODAY = date(2026, 12, 21)
GLOVES = "Nitrile gloves (100)"


def po(po_id: str = "PO-500001", **over: Any) -> PoRecord:
    base: dict[str, Any] = {
        "po_id": po_id, "supplier_id": "S08", "site_id": "LDS", "description": GLOVES,
        "qty": 10, "unit_price": D("50.00"), "received_qty": 10, "raised_by": "J. Patel",
    }  # fmt: skip
    return PoRecord(**{**base, **over})


def line(
    qty: str = "10", price: str = "50.00", ref: str | None = "PO-500001", desc: str = GLOVES
) -> ExtractedLine:
    total = (D(qty) * D(price)).quantize(D("0.01"))
    return ExtractedLine(
        description=desc, qty=D(qty), unit_price=D(price), line_total=total, po_ref=ref
    )


def invoice(*lines: ExtractedLine, **over: Any) -> ExtractedInvoice:
    net = sum((ln.line_total or D(0) for ln in lines), D(0))
    vat = (net * D("0.2")).quantize(D("0.01"))
    base: dict[str, Any] = {
        "supplier_name": "Kestrel Safety Wear", "invoice_number": "KSW/1",
        "invoice_date": date(2026, 12, 14), "due_date": date(2027, 1, 13),
        "net": net, "vat": vat, "total": net + vat, "lines": list(lines),
    }  # fmt: skip
    return ExtractedInvoice(**{**base, **over})


def check(
    inv: ExtractedInvoice, *pos: PoRecord, ledger: InMemoryLedger | None = None, **kw: Any
) -> Decision:
    suppliers = [("S08", "Kestrel Safety Wear"), ("S01", "Calder Fixings Ltd")]
    erp = InMemoryErp(suppliers, pos or (po(),))
    kw.setdefault("as_of", TODAY)
    return asyncio.run(check_invoice("INV-X", inv, erp, ledger or InMemoryLedger(), **kw))


def codes(d: Decision) -> list[Code]:
    return [f.code for f in d.findings]


def test_everything_matches_posts() -> None:
    d = check(invoice(line()))
    assert (d.outcome, d.findings, d.approver) == (Outcome.POST, (), None)


# --- price ----------------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("qty", "agreed", "billed", "uses", "ok"),
    [
        # 10 x £50 = £500: 0.5% is £2.50, so the £2.00 cap is the lower limit
        ("10", "50.00", "50.20", "lower", True),  # £2.00 over: exactly on the limit
        ("10", "50.00", "50.21", "lower", False),  # £2.10 over
        ("10", "50.00", "50.25", "higher", True),  # £2.50 over: exactly on the higher limit
        ("10", "50.00", "50.26", "higher", False),
        # Ruth's own example: a penny a unit on 200 units of £1. £2.00 over, 0.5% is £1.00
        ("200", "1.00", "1.01", "lower", False),
        ("200", "1.00", "1.01", "higher", True),
        ("10", "50.00", "45.00", "lower", True),  # under-billed: pay what they billed
    ],
)
def test_price_tolerance(qty: str, agreed: str, billed: str, uses: Any, ok: bool) -> None:
    order = po(qty=int(qty), received_qty=int(qty), unit_price=D(agreed))
    d = check(invoice(line(qty, billed)), order, rules=ApRules(price_tolerance_uses=uses))
    assert codes(d) == ([] if ok else [Code.PRICE_OVER])


def test_price_query_goes_to_the_buyer_with_the_figures() -> None:
    order = po(qty=6, received_qty=6, unit_price=D("45.20"))
    (f,) = check(invoice(line("6", "49.67")), order).findings
    assert f.owner == "buyer J. Patel"
    assert dict(f.figures) == {
        "invoiced_unit": "49.67", "agreed_unit": "45.20", "over_per_unit": "4.47",
        "over_on_line": "26.82", "over_pct": "9.9", "limit": "1.36",
    }  # fmt: skip


# --- quantity and receipt -------------------------------------------------------------------


def test_billed_more_than_received_holds_the_whole_invoice() -> None:
    d = check(invoice(line(), line(ref="PO-500002")), po(), po("PO-500002", received_qty=8))
    assert d.outcome == Outcome.EXCEPTION
    assert [(f.code, f.line_no) for f in d.findings] == [(Code.OVER_BILLED, 2)]


def test_billed_less_than_received_posts() -> None:
    assert check(invoice(line("4"))).outcome == Outcome.POST


def test_two_lines_on_one_po_are_added_up() -> None:
    d = check(invoice(line("6"), line("6")))
    assert [(f.code, f.line_no) for f in d.findings] == [(Code.OVER_BILLED, 2)]


def test_quantity_billed_by_an_earlier_invoice_counts() -> None:
    ledger = InMemoryLedger()
    ledger.record("INV-A", "S08", "KSW/0", D("300.00"), date(2026, 12, 1), [("PO-500001", D(6))])
    assert check(invoice(line("4")), ledger=ledger).outcome == Outcome.POST
    assert codes(check(invoice(line("5")), ledger=ledger)) == [Code.OVER_BILLED]


def test_not_received_waits_five_working_days_then_becomes_an_exception() -> None:
    order = po(received_qty=None)
    first = date(2026, 12, 21)  # Monday; 25 and 28 Dec are bank holidays
    d = check(invoice(line()), order, as_of=first, first_seen=first)
    assert d.outcome == Outcome.HOLD and d.recheck_until == date(2026, 12, 30)
    last_day = check(invoice(line()), order, as_of=date(2026, 12, 30), first_seen=first)
    assert last_day.outcome == Outcome.HOLD
    after = check(invoice(line()), order, as_of=date(2026, 12, 31), first_seen=first)
    assert after.outcome == Outcome.EXCEPTION and codes(after) == [Code.NOT_RECEIVED_OVERDUE]


def test_a_problem_on_another_line_is_not_hidden_by_the_wait() -> None:
    d = check(
        invoice(line(), line(ref="PO-500002", price="60.00")),
        po(received_qty=None),
        po("PO-500002"),
    )
    assert d.outcome == Outcome.EXCEPTION
    assert codes(d) == [Code.NOT_RECEIVED, Code.PRICE_OVER]


def test_rechecking_a_held_invoice_does_not_flag_itself() -> None:
    ledger = InMemoryLedger()
    inv = invoice(line())
    held = check(inv, po(received_qty=None), ledger=ledger)
    assert inv.net and inv.invoice_date
    ledger.record("INV-X", "S08", "KSW/1", inv.net, inv.invoice_date, held.billed)
    assert check(inv, po(), ledger=ledger).outcome == Outcome.POST


def test_working_days_skip_weekends() -> None:
    assert add_working_days(date(2027, 1, 7), 2) == date(2027, 1, 11)  # Thursday -> Monday


# --- approval -------------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("net", "who"),
    [
        ("4500.00", None),  # £5,400 with VAT: Ruth's example, must not need approval
        ("5000.00", None),
        ("5000.01", "site_manager"),
        ("25000.00", "site_manager"),
        ("25000.01", "financial_controller"),
        ("50000.00", "financial_controller"),
        ("50000.01", "cfo"),
    ],
)
def test_approval_is_on_the_net_amount(net: str, who: str | None) -> None:
    order = po(qty=1, received_qty=1, unit_price=D(net))
    d = check(invoice(line("1", net)), order)
    assert d.approver == who
    assert d.outcome == (Outcome.APPROVE if who else Outcome.POST)


def test_a_large_invoice_with_a_problem_is_sorted_out_before_anyone_approves_it() -> None:
    order = po(qty=1, received_qty=1, unit_price=D("6000.00"))
    d = check(invoice(line("1", "7000.00")), order)
    assert d.outcome == Outcome.EXCEPTION and d.approver is None


# --- duplicates -----------------------------------------------------------------------------


@pytest.mark.parametrize("number", ["KSW/1", "ksw 1", "KSW-1"])
def test_same_number_is_a_duplicate_however_it_is_typed(number: str) -> None:
    ledger = InMemoryLedger()
    ledger.record("INV-A", "S08", "KSW/1", D("1.00"), date(2026, 1, 1))
    d = check(invoice(line(), invoice_number=number), ledger=ledger)
    assert codes(d) == [Code.DUPLICATE] and dict(d.findings[0].figures) == {"original": "INV-A"}


def test_same_number_from_another_supplier_is_fine() -> None:
    ledger = InMemoryLedger()
    ledger.record("INV-A", "S01", "KSW/1", D("500.00"), date(2026, 12, 14))
    assert check(invoice(line()), ledger=ledger).outcome == Outcome.POST


@pytest.mark.parametrize(("earlier", "flagged"), [("2026-11-14", True), ("2026-11-13", False)])
def test_same_amount_within_30_days_is_checked_by_a_clerk(earlier: str, flagged: bool) -> None:
    ledger = InMemoryLedger()
    ledger.record("INV-A", "S08", "KSW/0", D("500.00"), date.fromisoformat(earlier))
    d = check(invoice(line()), ledger=ledger)
    assert codes(d) == ([Code.POSSIBLE_DUPLICATE] if flagged else [])


# --- the invoice itself ---------------------------------------------------------------------


def test_swapped_dates_are_caught() -> None:
    """The step 2 bug: 05/12/2026 read as 12 May, due 04/01/2027 read as 1 April."""
    swapped = invoice(line(), invoice_date=date(2026, 12, 14), due_date=date(2026, 5, 12))
    assert codes(check(swapped)) == [Code.DATES]
    assert codes(check(invoice(line(), invoice_date=date(2027, 1, 2)))) == [Code.DATES]


@pytest.mark.parametrize(
    "change",
    [{"total": D("601.00")}, {"net": D("499.00"), "vat": D("101.00")}, {"vat": D("90.00")}],
)
def test_totals_that_do_not_add_up(change: dict[str, D]) -> None:
    assert codes(check(invoice(line(), **change))) == [Code.ARITHMETIC]


def test_misread_line_total() -> None:
    wrong = line()
    wrong.line_total = D("580.00")
    assert Code.ARITHMETIC in codes(check(invoice(wrong)))


@pytest.mark.parametrize("field", ["invoice_number", "net", "total", "invoice_date"])
def test_a_field_we_could_not_read_goes_to_a_person(field: str) -> None:
    assert codes(check(invoice(line(), **{field: None}))) == [Code.UNREADABLE]


def test_credit_notes_and_negative_lines_are_not_posted() -> None:
    assert codes(check(invoice(line("-10")))) == [Code.UNREADABLE]


def test_no_lines_unknown_supplier_unknown_po_and_wrong_supplier() -> None:
    assert codes(check(invoice(net=D(1)))) == [Code.UNREADABLE]
    assert codes(check(invoice(line(), supplier_name="Nobody Ltd"))) == [Code.UNKNOWN_SUPPLIER]
    assert codes(check(invoice(line(ref="PO-599999")))) == [Code.UNKNOWN_PO]
    assert codes(check(invoice(line()), po(supplier_id="S01"))) == [Code.WRONG_SUPPLIER]


def test_a_po_for_a_different_product_is_not_posted() -> None:
    assert codes(check(invoice(line(desc="Safety boots size 9")))) == [Code.DIFFERENT_PRODUCT]


# --- lines with no PO number ----------------------------------------------------------------


def test_a_suggestion_never_posts_and_only_sensible_candidates_are_offered() -> None:
    offered: list[list[str]] = []

    async def confident(_: str, cands: Any) -> Suggestion:
        offered.append([c.po_id for c in cands])
        return decide(SameProduct(reasoning="same", po_ids=[cands[0].po_id]), cands)

    ledger = InMemoryLedger()
    ledger.record("INV-A", "S08", "KSW/0", D("9.00"), date(2026, 12, 1), [("PO-500004", D(10))])
    d = check(
        invoice(line(ref=None), line(ref="PO-500002")),
        po(),
        po("PO-500002"),  # quoted on the other line
        po("PO-500003", received_qty=9),  # different quantity
        po("PO-500004"),  # already billed
        po("PO-500005", received_qty=None),  # not received
        po("PO-500006", supplier_id="S01"),
        ledger=ledger,
        suggester=confident,
    )
    assert offered == [["PO-500001"]]
    assert d.outcome == Outcome.EXCEPTION and codes(d) == [Code.NO_PO_NUMBER]
    assert d.findings[0].suggestion and d.findings[0].suggestion.po_id == "PO-500001"


@pytest.mark.parametrize(
    ("ids", "status", "chosen"),
    [
        (["PO-500001"], "one", "PO-500001"),
        (["PO-500001", "PO-500001"], "one", "PO-500001"),
        ([], "none", None),
        (["PO-500001", "PO-500002"], "several", None),
        (["PO-999999"], "none", None),  # invented, or planted in the description
        (["PO-999999", "PO-500002"], "one", "PO-500002"),
    ],
)
def test_code_decides_from_the_models_answer(
    ids: list[str], status: str, chosen: str | None
) -> None:
    s = decide(SameProduct(reasoning="r", po_ids=ids), [po(), po("PO-500002")])
    assert (s.status, s.po_id) == (status, chosen)


@pytest.mark.parametrize(
    ("status", "owner"),
    [("one", "clerk"), ("none", "supplier"), ("several", "supplier"), ("unavailable", "clerk")],
)
def test_a_model_outage_is_not_blamed_on_the_supplier(status: Any, owner: str) -> None:
    async def fixed(_: str, cands: Any) -> Suggestion:
        return Suggestion(status, "PO-500001" if status == "one" else None, (), "r")

    d = check(invoice(line(ref=None)), po(), suggester=fixed)
    assert (d.outcome, d.findings[0].owner) == (Outcome.EXCEPTION, owner)


# --- the whole set, on data the rules were not written against ------------------------------


@pytest.mark.parametrize("seed", [7103, 1, 2, 3, 4])
def test_generated_invoices_end_up_where_the_rules_say(seed: int) -> None:
    data = generate_ap(TODAY, seed=seed)
    truths = [i.truth() for i in data.invoices]
    invoices = {str(t["invoice_id"]): ExtractedInvoice.model_validate(t) for t in truths}
    rows = asyncio.run(run_all(truths, invoices, in_memory_erp(data, TODAY), TODAY))
    assert not [r.invoice_id for r in rows if r.wrongly_posted]
    by_id = {str(t["invoice_id"]): t for t in truths}
    for r in rows:
        extra = r.codes - r.want_codes
        assert r.want_codes <= r.codes, r
        if Code.POSSIBLE_DUPLICATE in extra:
            # Ruth's 30-day rule also catches genuine repeat orders for the same amount (about 2%
            # of good invoices here). Allowed only when there really is such an invoice.
            twin = next(f for f in r.got.findings if f.code == Code.POSSIBLE_DUPLICATE)
            other, me = by_id[dict(twin.figures)["original"]], by_id[r.invoice_id]
            assert (other["supplier_id"], other["net"]) == (me["supplier_id"], me["net"])
            extra -= {Code.POSSIBLE_DUPLICATE}
        if r.planted == "price_rounding":
            extra -= {Code.PRICE_OVER}  # pennies on a very cheap line can pass 0.5%
        assert not extra, (r.invoice_id, r.planted, extra)
