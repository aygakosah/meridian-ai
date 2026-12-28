"""Check every row before anything is saved, and say what is wrong in the words of the spreadsheet.

One rule matters most: an order is loaded whole or not at all. Half an order would look complete
on the screens, and somebody would plan with it.
"""

from __future__ import annotations

import re
from collections import Counter
from collections.abc import Callable, Mapping
from dataclasses import dataclass, field
from datetime import date, datetime, timedelta
from decimal import Decimal

from services.erp_mcp.outside_text import LINK, clean
from services.trial.columns import Field, Sheet

NUMBER = re.compile(r"[A-Za-z0-9][\w/.-]{0,29}")  # order and delivery numbers
PLAIN_NUMBER = re.compile(r"\d{1,9}(\.\d+)?|\d{1,3}(,\d{3}){1,2}(\.\d+)?")
DATES = ("%d/%m/%Y", "%d/%m/%y", "%d-%m-%Y", "%d.%m.%Y", "%Y-%m-%d", "%Y/%m/%d",
         "%d %b %Y", "%d %B %Y", "%d-%b-%Y", "%d-%b-%y")  # fmt: skip
FAR = timedelta(days=5 * 365)
YES = {"yes", "y", "true", "1", "key", "key account", "key_account", "priority"}
STATUSES = {
    "open": "open new confirmed released pending processing unshipped outstanding backorder",
    "picking": "picking picked packing packed allocated",
    "despatched": "despatched dispatched shipped intransit sent",
    "delivered": "delivered complete completed closed fulfilled invoiced",
    "cancelled": "cancelled canceled void",
}
STATUS = {word: ours for ours, words in STATUSES.items() for word in words.split()}


def same_name(text: str) -> str:
    """Two spellings of one customer or product: capitals and spaces don't count."""
    return clean(text).casefold()


class Wrong(Exception):
    """What is wrong with one cell."""


@dataclass(frozen=True)
class Problem:
    row: int  # as numbered in the spreadsheet
    column: str
    value: str
    what: str


@dataclass(frozen=True)
class Line:
    row: int
    order: str
    customer: str
    product: str
    qty: int
    value: Decimal
    promised: date
    site: str
    status: str
    ordered: date | None
    key_account: bool
    despatched: date | None
    delivered: date | None
    carrier: str
    delivery: str
    supplier: str
    supplier_due: date | None
    supplier_arrived: date | None


@dataclass
class Checked:
    lines: list[Line] = field(default_factory=list)
    problems: list[Problem] = field(default_factory=list)
    left_out: int = 0  # orders


def a_date(text: str, today: date) -> date:
    text = re.sub(r"[T ]\d{1,2}:\d{2}(:\d{2})?(\.\d+)?Z?$", "", text)
    for form in DATES:
        try:
            found = datetime.strptime(text, form).date()
        except ValueError:
            continue
        if abs(found - today) > FAR:
            raise Wrong("This date is more than five years away.")
        return found
    raise Wrong("Not a date we can read. Use day first, such as 31/01/2027.")


def _number(text: str) -> Decimal:
    text = text.replace("£", "").replace("GBP", "").strip()
    if not PLAIN_NUMBER.fullmatch(text):
        raise Wrong("Not a number we can read, such as 1,250.00.")
    return Decimal(text.replace(",", ""))


def _units(text: str, least: int) -> int:
    n = _number(text)
    if n != n.to_integral_value() or n < least or n > 1_000_000:
        raise Wrong(f"Use whole units, {least} or more.")
    return int(n)


def _code(text: str) -> str:
    if not NUMBER.fullmatch(text) or LINK.search(text):
        raise Wrong("Use letters, numbers and - / . only, 30 at most.")
    return text


def _status(text: str) -> str:
    found = STATUS.get(re.sub(r"[^a-z]", "", text.lower()))
    if not found:
        raise Wrong("Not a status we know. Use open, picking, despatched, delivered or cancelled.")
    return found


class _Row:
    """One row, read cell by cell. Collects every problem, not only the first."""

    def __init__(self, sheet: Sheet, at: Mapping[str, int], fields: list[Field]) -> None:
        self.sheet, self.at = sheet, at
        self.required = {f.key for f in fields if f.required}
        self.labels = {f.key: f.label for f in fields}
        self.cells: list[str] = []
        self.number, self.problems = 0, list[Problem]()

    def move_to(self, number: int, cells: list[str]) -> None:
        self.number, self.cells, self.problems = number, cells, []

    def raw(self, key: str) -> str:
        return self.cells[self.at[key]] if key in self.at else ""

    def problem(self, key: str, what: str) -> None:
        column = self.sheet.headers[self.at[key]] if key in self.at else self.labels[key]
        self.problems.append(Problem(self.number, column, self.raw(key)[:40], what))

    def get[T](self, key: str, reader: Callable[[str], T], empty: T) -> T:
        text = self.raw(key)
        if not text:
            if key in self.required:
                self.problem(key, "This is empty.")
            return empty
        try:
            return reader(text)
        except Wrong as err:
            self.problem(key, str(err))
            return empty


def positions(sheet: Sheet, chosen: Mapping[str, str | None]) -> dict[str, int]:
    return {k: sheet.headers.index(h) for k, h in chosen.items() if h in sheet.headers}


def check_orders(sheet: Sheet, at: Mapping[str, int], fields: list[Field], today: date) -> Checked:
    out = Checked()
    r = _Row(sheet, at, fields)
    bad: set[str] = set()  # order numbers with a problem on any row
    nameless = 0  # rows whose order number itself can't be read
    found: list[Line] = []
    first_of_order: dict[str, Line] = {}
    first_of_delivery: dict[tuple[str, str, str], Line] = {}

    def dated(text: str) -> date:
        return a_date(text, today)

    for i, cells in enumerate(sheet.rows):
        if not any(cells):
            continue
        r.move_to(i + sheet.first_row, cells)
        order = r.get("order", _code, "")
        delivered = r.get("delivered", dated, None)
        despatched = r.get("despatched", dated, None)
        assumed = "delivered" if delivered else "despatched" if despatched else "open"
        line = Line(
            row=r.number,
            order=order,
            customer=r.get("customer", str, ""),
            product=r.get("product", str, ""),
            qty=r.get("qty", lambda t: _units(t, 1), 0),
            value=r.get("value", _number, Decimal(0)),
            promised=r.get("promised", dated, today),
            site=r.get("site", lambda t: clean(t)[:30], ""),
            status=r.get("status", _status, assumed),
            ordered=r.get("ordered", dated, None),
            key_account=r.get("key_account", lambda t: t.lower() in YES, False),
            despatched=despatched,
            delivered=delivered,
            carrier=r.get("carrier", clean, "Not given"),
            delivery=r.get("delivery", _code, ""),
            supplier=r.get("supplier", str, ""),
            supplier_due=r.get("supplier_due", dated, None),
            supplier_arrived=r.get("supplier_arrived", dated, None),
        )
        if line.status == "delivered" and not line.delivered:
            r.problem("status", "It says delivered, and there is no delivered date.")
        if line.delivery and not r.problems:
            if not line.supplier:
                r.problem("supplier", "It waits for a supplier delivery, and no supplier is given.")
            if not line.supplier_due:
                r.problem("supplier_due", "It waits for a supplier delivery with no due date.")
            same = first_of_delivery.setdefault(
                (line.delivery, same_name(line.product), line.site), line
            )
            for key in ("supplier", "supplier_due", "supplier_arrived"):
                if _differs(line, same, key):
                    r.problem(key, f"Row {same.row} says something else for this delivery.")
        if order:
            top = first_of_order.setdefault(order, line)
            for key in ("customer", "site", "promised", "status"):
                if key in at and _differs(line, top, key):
                    r.problem(key, f"Row {top.row} says something else for this order.")
        if r.problems:
            out.problems += r.problems
            if order:
                bad.add(order)
            else:
                nameless += 1
        found.append(line)
    out.lines = [x for x in found if x.order and x.order not in bad]
    out.left_out = len(bad) + nameless
    return out


def _differs(a: Line, b: Line, key: str) -> bool:
    one, two = getattr(a, key), getattr(b, key)
    return bool(same_name(one) != same_name(two) if isinstance(one, str) else one != two)


@dataclass(frozen=True)
class Spare:
    product: str
    site: str
    units: int


def check_stock(
    sheet: Sheet, at: Mapping[str, int], fields: list[Field], known: set[str]
) -> tuple[list[Spare], list[Problem]]:
    """`known` = same_name() of the products on the orders. Other stock would never be used."""
    r = _Row(sheet, at, fields)
    good: dict[tuple[str, str], Spare] = {}
    problems: list[Problem] = []
    for i, cells in enumerate(sheet.rows):
        if not any(cells):
            continue
        r.move_to(i + sheet.first_row, cells)
        s = Spare(
            r.get("product", str, ""),
            r.get("site", lambda t: clean(t)[:30], ""),
            r.get("spare", lambda t: _units(t, 0), 0),
        )
        name = same_name(s.product)
        if s.product and name not in known:
            r.problem("product", "No imported order has this product, so it is not needed.")
        if (name, s.site) in good:
            r.problem("product", "This product is listed twice for this site.")
        if r.problems:
            problems += r.problems
        else:
            good[name, s.site] = s
    return list(good.values()), problems


def waiting(lines: list[Line], today: date) -> int:
    """Supplier deliveries that have not arrived and that an open order needs."""
    return len(
        Counter(
            (x.delivery, same_name(x.product), x.site)
            for x in lines
            if x.delivery and not x.supplier_arrived and x.status in ("open", "picking")
            and x.promised > today
        )
    )  # fmt: skip
