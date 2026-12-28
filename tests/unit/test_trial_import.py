"""A company's spreadsheet: every way it can be wrong must be said, not guessed."""

from datetime import date

import pytest

from services.trial.check import Wrong, a_date, check_orders, check_stock, positions, waiting
from services.trial.columns import ORDERS, STOCK, BadFile, Sheet, guess, read
from services.trial.save import delivery_ids

TODAY = date(2026, 12, 28)
HEAD = "Sales Order No,Cust Name,Item,Qty Ordered,Net Value,Due Date,Depot,PO Number,Vendor,ETA"


def sheet(*rows: str, head: str = HEAD) -> Sheet:
    return read("\n".join([head, *rows]).encode())


def check(*rows: str, head: str = HEAD):  # type: ignore[no-untyped-def]
    s = sheet(*rows, head=head)
    return check_orders(s, positions(s, guess(ORDERS, s.headers)), ORDERS, TODAY)


def test_common_column_names_are_recognised() -> None:
    got = guess(ORDERS, sheet("1").headers)
    assert got["order"] == "Sales Order No" and got["customer"] == "Cust Name"
    assert got["promised"] == "Due Date" and got["supplier_due"] == "ETA"
    assert got["delivery"] == "PO Number" and got["carrier"] is None


def test_one_column_is_never_used_twice() -> None:
    got = guess(ORDERS, ["Description", "Item", "Status"])
    used = [h for h in got.values() if h]
    assert len(used) == len(set(used))


@pytest.mark.parametrize(
    ("data", "want"),
    [
        ("Order;Qty\n1;2".encode("utf-8-sig"), ["Order", "Qty"]),
        ("Order\tQty\n1\t2".encode("utf-16"), ["Order", "Qty"]),
        ("Order,Größe\n1,2".encode("cp1252"), ["Order", "Größe"]),
        (b"\n,,\nOrder,,Order\n1,2,3", ["Order", "Column 2", "Order (3)"]),
    ],
)
def test_files_from_different_programs_can_be_read(data: bytes, want: list[str]) -> None:
    assert read(data).headers == want


@pytest.mark.parametrize(
    ("data", "why"),
    [
        (b"PK\x03\x04", "Excel"),
        (b"", "empty"),
        (b"a,b\n", "nothing under"),
        (b"a\x00b\n1", "not a CSV"),
        (b"a\n" + b"1\n" * 20_001, "20,000"),
        (b"a" * (2 * 1024 * 1024 + 1), "2 MB"),
    ],
)
def test_files_that_cannot_be_used_say_why(data: bytes, why: str) -> None:
    with pytest.raises(BadFile, match=why):
        read(data)


@pytest.mark.parametrize(
    "text", ["31/01/2027", "31/1/27", "2027-01-31", "31 Jan 2027", "31-Jan-27", "31/01/2027 00:00"]
)
def test_dates_are_read_day_first(text: str) -> None:
    assert a_date(text, TODAY) == date(2027, 1, 31)


@pytest.mark.parametrize("text", ["01/31/2027", "soon", "31/02/2027", "01/01/1900"])
def test_a_date_we_cannot_read_is_refused(text: str) -> None:
    with pytest.raises(Wrong):
        a_date(text, TODAY)


def test_good_rows_become_lines() -> None:
    row = 'A-1,Hill & Co,Copper pipe,"1,200","£3,450.50",04/01/2027,Hull,4711,Bosch,30/12/2026'
    got = check(row)
    assert not got.problems
    [x] = got.lines
    assert (x.qty, str(x.value), x.status) == (1200, "3450.50", "open")
    assert x.promised == date(2027, 1, 4)
    assert waiting(got.lines, TODAY) == 1


def test_an_order_with_one_bad_row_is_left_out_whole() -> None:
    got = check(
        "A-1,Hill,Pipe,12,10,04/01/2027,Hull,,,",
        "A-1,Hill,Tape,1.5,10,04/01/2027,Hull,,,",
        "A-2,Hill,Pipe,1,10,04/01/2027,Hull,,,",
    )
    assert [x.order for x in got.lines] == ["A-2"] and got.left_out == 1
    [p] = got.problems
    assert (p.row, p.column, p.value) == (3, "Qty Ordered", "1.5")


def test_every_problem_in_a_row_is_listed() -> None:
    got = check(",Hill,Pipe,-1,free,04/01/2027,Hull,,,")
    assert [p.column for p in got.problems] == ["Sales Order No", "Qty Ordered", "Net Value"]
    assert got.left_out == 1


def test_rows_that_disagree_about_one_order_or_delivery_are_problems() -> None:
    got = check(
        "A-1,Hill,Pipe,1,10,04/01/2027,Hull,,,",
        "A-1,Vale,Tape,1,10,04/01/2027,Hull,,,",
        "A-2,Hill,Pipe,1,10,04/01/2027,Hull,77,Bosch,30/12/2026",
        "A-3,Hill,Pipe,1,10,04/01/2027,Hull,77,Bosch,31/12/2026",
        "A-4,HILL,Pipe,1,10,04/01/2027,Hull,77,BOSCH,30/12/2026",
    )
    assert [(p.row, p.column) for p in got.problems] == [(3, "Cust Name"), (5, "ETA")]
    assert [x.order for x in got.lines] == ["A-2", "A-4"]


def test_a_delivery_needs_a_supplier_and_a_date() -> None:
    got = check("A-1,Hill,Pipe,1,10,04/01/2027,Hull,77,,")
    assert [p.column for p in got.problems] == ["Vendor", "ETA"]


def test_delivered_without_a_date_is_a_problem() -> None:
    head = "Order,Customer,Product,Qty,Value,Promised,Site,Status"
    got = check("1,Hill,Pipe,1,10,04/12/2026,Hull,Completed", head=head)
    assert "no delivered date" in got.problems[0].what


def test_one_delivery_with_two_products_gets_two_numbers() -> None:
    rest = "1,10,04/01/2027,Hull,77,Bosch,30/12/2026"
    got = check(f"A-1,Hill,Pipe,{rest}", f"A-2,Hill,Tape,{rest}", f"A-3,Hill,pipe,{rest}")
    assert sorted(delivery_ids(got.lines).values()) == ["77#1", "77#2"]


def test_stock_for_products_nobody_ordered_is_left_out() -> None:
    s = read(b"Product,Site,Free stock\nPipe,York,40\nHat,York,2\npipe,York,1\nPipe,Hull,\n")
    got, problems = check_stock(s, positions(s, guess(STOCK, s.headers)), STOCK, {"pipe"})
    assert [(x.site, x.units) for x in got] == [("York", 40)]
    assert [p.row for p in problems] == [3, 4, 5]
