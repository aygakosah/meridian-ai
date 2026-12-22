"""Step 4: check an invoice against the ERP and decide what happens to it.

    orchestrator  checks the invoice as a whole, splits it into lines, combines the results
    workers       one per line, run at the same time; each checks its line against its PO

The decision is code from start to finish. The model's only part is suggesting a PO for a line
that has none, and a suggested line always goes to a clerk.
"""

from __future__ import annotations

import asyncio
from collections.abc import Awaitable, Callable, Sequence
from dataclasses import dataclass
from datetime import date
from decimal import Decimal
from enum import StrEnum

from services.ap.erp import Erp, Ledger, PoRecord
from services.ap.extract import ExtractedInvoice, ExtractedLine
from services.ap.rules import ApRules, add_working_days
from services.ap.suggest import Suggestion

PENNY = Decimal("0.01")
Suggester = Callable[[str, Sequence[PoRecord]], Awaitable[Suggestion]]


def plain(qty: Decimal | int | str) -> str:
    """6, 6.0 and 6.000 are the same quantity, and a clerk should see "6" wherever it came from."""
    return f"{Decimal(qty).normalize():f}"


class Outcome(StrEnum):
    POST = "post"  # everything matches: nobody needed
    APPROVE = "approve"  # everything matches, but the amount needs a person's approval
    HOLD = "hold"  # wait and check again by itself (delivery not booked in yet)
    EXCEPTION = "exception"  # a person must sort something out


class Code(StrEnum):
    UNREADABLE = "unreadable"
    UNKNOWN_SUPPLIER = "unknown_supplier"
    DUPLICATE = "duplicate"
    POSSIBLE_DUPLICATE = "possible_duplicate"
    ARITHMETIC = "arithmetic"
    DATES = "dates"
    NO_PO_NUMBER = "no_po_number"
    UNKNOWN_PO = "unknown_po"
    WRONG_SUPPLIER = "wrong_supplier"
    DIFFERENT_PRODUCT = "different_product"
    NOT_RECEIVED = "not_received"
    NOT_RECEIVED_OVERDUE = "not_received_overdue"
    OVER_BILLED = "over_billed"
    PRICE_OVER = "price_over"


@dataclass(frozen=True)
class Finding:
    """One thing wrong, with the figures a clerk needs. Step 5 turns these into the note."""

    code: Code
    line_no: int | None  # 1-based; None = about the whole invoice
    detail: str
    owner: str  # who can fix it
    po: PoRecord | None = None
    figures: tuple[tuple[str, str], ...] = ()
    suggestion: Suggestion | None = None


@dataclass(frozen=True)
class Decision:
    outcome: Outcome
    findings: tuple[Finding, ...]
    supplier_id: str | None = None
    approver: str | None = None
    recheck_until: date | None = None
    billed: tuple[tuple[str, Decimal], ...] = ()  # (po, qty) this invoice bills, for the ledger


def check_totals(inv: ExtractedInvoice) -> list[Finding]:
    """The printed figures must agree with each other. This also catches misread digits, which
    confidence scores do not (step 2: the wrong dates scored 0.98)."""
    assert inv.net is not None and inv.vat is not None and inv.total is not None
    out: list[Finding] = []

    def bad(line_no: int | None, what: str, printed: Decimal, expected: Decimal) -> None:
        out.append(
            Finding(
                Code.ARITHMETIC,
                line_no,
                f"{what}: printed £{printed:,.2f}, should be £{expected:,.2f}",
                "supplier",
                figures=(("printed", f"{printed:.2f}"), ("expected", f"{expected:.2f}")),
            )
        )

    lines_sum = Decimal(0)
    for n, line in enumerate(inv.lines, 1):
        assert line.qty is not None and line.unit_price is not None and line.line_total is not None
        expected = (line.qty * line.unit_price).quantize(PENNY)
        if abs(expected - line.line_total) > PENNY:
            bad(n, "line total", line.line_total, expected)
        lines_sum += line.line_total
    if lines_sum != inv.net:
        bad(None, "net (sum of the lines)", inv.net, lines_sum)
    if inv.net + inv.vat != inv.total:
        bad(None, "total (net + VAT)", inv.total, inv.net + inv.vat)
    return out


def missing_fields(inv: ExtractedInvoice) -> list[str]:
    names = ["supplier_name", "invoice_number", "invoice_date", "net", "vat", "total"]
    missing = [n for n in names if getattr(inv, n) is None]
    if not inv.lines:
        missing.append("lines")
    for n, line in enumerate(inv.lines, 1):
        for f in ("description", "qty", "unit_price", "line_total"):
            if getattr(line, f) is None:
                missing.append(f"line {n} {f}")
        if line.qty is not None and line.qty <= 0:
            missing.append(f"line {n} qty above zero")
        if line.unit_price is not None and line.unit_price < 0:
            missing.append(f"line {n} price above zero")
    return missing


def check_po_line(
    n: int,
    line: ExtractedLine,
    po: PoRecord,
    already_billed: Decimal,
    rules: ApRules,
    as_of: date,
    first_seen: date,
) -> list[Finding]:
    """One line against its PO: product, received, quantity, price."""
    assert line.qty is not None and line.unit_price is not None and line.description is not None
    out: list[Finding] = []
    if line.description.strip().casefold() != po.description.casefold():
        out.append(
            Finding(
                Code.DIFFERENT_PRODUCT,
                n,
                f"invoice says {line.description!r}, the PO is for {po.description!r}",
                "clerk",
                po,
            )
        )
    if po.received_qty is None:
        until = add_working_days(first_seen, rules.receipt_hold_working_days)
        late = as_of > until
        out.append(
            Finding(
                Code.NOT_RECEIVED_OVERDUE if late else Code.NOT_RECEIVED,
                n,
                f"nothing booked in for {po.po_id}; hold ends {until:%d %b %Y}",
                "warehouse" if late else "nobody yet",
                po,
                (("hold_until", until.isoformat()),),
            )
        )
    elif line.qty > po.received_qty - already_billed:
        left = po.received_qty - already_billed
        out.append(
            Finding(
                Code.OVER_BILLED,
                n,
                f"billed {plain(line.qty)}, received {po.received_qty}"
                + (f", {plain(already_billed)} already billed" if already_billed else ""),
                "warehouse" if not already_billed else "clerk",
                po,
                (
                    ("billed", plain(line.qty)),
                    ("received", str(po.received_qty)),
                    ("already_billed", plain(already_billed)),
                    ("over_by", plain(line.qty - left)),
                ),
            )
        )
    over = (line.unit_price - po.unit_price) * line.qty
    limit = rules.price_limit(po.unit_price * line.qty)
    if over > limit:
        unit = line.unit_price - po.unit_price
        pct = unit / po.unit_price * 100
        out.append(
            Finding(
                Code.PRICE_OVER,
                n,
                f"£{line.unit_price} a unit, agreed £{po.unit_price}: £{over:,.2f} over on the "
                f"line ({pct:.1f}%), limit £{limit:.2f}",
                f"buyer {po.raised_by}",
                po,
                (
                    ("invoiced_unit", f"{line.unit_price:.2f}"),
                    ("agreed_unit", f"{po.unit_price:.2f}"),
                    ("over_per_unit", f"{unit:.2f}"),
                    ("over_on_line", f"{over:.2f}"),
                    ("over_pct", f"{pct:.1f}"),
                    ("limit", f"{limit:.2f}"),
                ),
            )
        )
    return out


async def _worker(
    me: str,
    n: int,
    line: ExtractedLine,
    supplier_id: str,
    quoted: frozenset[str],
    billed_earlier_here: Decimal,
    erp: Erp,
    ledger: Ledger,
    rules: ApRules,
    as_of: date,
    first_seen: date,
    suggester: Suggester | None,
) -> list[Finding]:
    """Check one line. Workers share nothing they change, so they can all run at once."""
    assert line.qty is not None and line.description is not None
    if line.po_ref is None:
        suggestion = None
        if suggester is not None:
            cands = [
                po
                for po in await erp.received_pos(supplier_id)
                if po.received_qty == line.qty
                and po.po_id not in quoted
                and await ledger.billed(po.po_id, me) == 0
            ]
            suggestion = await suggester(line.description, cands)
        found = suggestion.po_id if suggestion else None
        detail = f"no PO number; suggested {found}" if found else "no PO number, and no clear match"
        # Only a real "nothing fits" or "several fit" sends it back to the supplier to reissue.
        asked = suggestion is not None and suggestion.status in ("none", "several")
        owner = "supplier" if asked else "clerk"
        return [Finding(Code.NO_PO_NUMBER, n, detail, owner, suggestion=suggestion)]
    po = await erp.po(line.po_ref)
    if po is None:
        return [Finding(Code.UNKNOWN_PO, n, f"{line.po_ref} is not in the ERP", "supplier")]
    if po.supplier_id != supplier_id:
        return [
            Finding(Code.WRONG_SUPPLIER, n, f"{po.po_id} belongs to another supplier", "supplier")
        ]
    already = await ledger.billed(po.po_id, me) + billed_earlier_here
    return check_po_line(n, line, po, already, rules, as_of, first_seen)


async def check_invoice(
    invoice_id: str,
    inv: ExtractedInvoice,
    erp: Erp,
    ledger: Ledger,
    *,
    as_of: date,
    first_seen: date | None = None,
    rules: ApRules | None = None,
    suggester: Suggester | None = None,
) -> Decision:
    """The orchestrator. `first_seen` is the day the invoice reached us (the 5-day hold runs from
    it); on a re-check, pass the original day."""
    rules = rules or ApRules()
    first_seen = first_seen or as_of

    missing = missing_fields(inv)
    if missing:
        detail = "could not read: " + ", ".join(missing)
        return Decision(Outcome.EXCEPTION, (Finding(Code.UNREADABLE, None, detail, "clerk"),))
    assert inv.supplier_name and inv.invoice_number and inv.invoice_date and inv.net is not None

    supplier_id = await erp.supplier_id(inv.supplier_name)
    if supplier_id is None:
        detail = f"{inv.supplier_name!r} is not a supplier in the ERP"
        return Decision(Outcome.EXCEPTION, (Finding(Code.UNKNOWN_SUPPLIER, None, detail, "clerk"),))

    # An exact duplicate stops here: checking its lines would only repeat the original's result.
    if original := await ledger.same_number(supplier_id, inv.invoice_number, invoice_id):
        detail = f"same supplier and number as {original}"
        dup = Finding(Code.DUPLICATE, None, detail, "clerk", figures=(("original", original),))
        return Decision(Outcome.EXCEPTION, (dup,), supplier_id)

    findings = check_totals(inv)
    if inv.invoice_date > as_of or (inv.due_date and inv.due_date < inv.invoice_date):
        detail = f"dated {inv.invoice_date}, due {inv.due_date}, checked {as_of}"
        findings.append(Finding(Code.DATES, None, detail, "clerk"))
    twin = await ledger.same_amount(
        supplier_id, inv.net, inv.invoice_date, rules.soft_duplicate_days, invoice_id
    )
    if twin:
        detail = f"same supplier and amount as {twin}, different number"
        findings.append(
            Finding(Code.POSSIBLE_DUPLICATE, None, detail, "clerk", figures=(("original", twin),))
        )

    # Two lines may bill the same PO, so each worker is told what earlier lines already took.
    # Working that out here, first, is what lets the workers run at the same time.
    quoted = frozenset(ln.po_ref for ln in inv.lines if ln.po_ref)
    taken: dict[str, Decimal] = {}
    earlier: list[Decimal] = []
    for ln in inv.lines:
        assert ln.qty is not None
        earlier.append(taken.get(ln.po_ref, Decimal(0)) if ln.po_ref else Decimal(0))
        if ln.po_ref:
            taken[ln.po_ref] = taken.get(ln.po_ref, Decimal(0)) + ln.qty
    per_line = await asyncio.gather(
        *(
            _worker(
                invoice_id, n, line, supplier_id, quoted, billed_before, erp, ledger, rules,
                as_of, first_seen, suggester,
            )
            for n, (line, billed_before) in enumerate(zip(inv.lines, earlier, strict=True), 1)
        )
    )  # fmt: skip
    findings += [f for group in per_line for f in group]

    if any(f.code != Code.NOT_RECEIVED for f in findings):
        # A possible duplicate must not use up the PO quantity the original already billed.
        billed = () if twin else tuple(taken.items())
        return Decision(Outcome.EXCEPTION, tuple(findings), supplier_id, billed=billed)
    if findings:
        until = add_working_days(first_seen, rules.receipt_hold_working_days)
        return Decision(
            Outcome.HOLD, tuple(findings), supplier_id, recheck_until=until,
            billed=tuple(taken.items()),
        )  # fmt: skip
    approver = rules.approver(inv.net)
    outcome = Outcome.APPROVE if approver else Outcome.POST
    return Decision(outcome, (), supplier_id, approver, billed=tuple(taken.items()))
