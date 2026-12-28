"""The demo must have the same mix of invoices on whatever day it is given."""

from datetime import date, timedelta

import pytest

from data.ap.generate import generate_ap
from data.demo.reset import choose


@pytest.mark.parametrize("week", range(8))
def test_every_day_has_the_same_mix(week: int) -> None:
    today = date(2026, 12, 28) + timedelta(days=week * 9)  # every weekday comes up
    start, live = choose(generate_ap(today).invoices)
    assert [p.ends_as for p in start] == [
        "posted", "posted", "awaiting_approval", "on_hold", "exception", "exception",
    ]  # fmt: skip
    assert [p.ends_as for p in live] == ["posted", "awaiting_approval", "exception", "exception"]
    ids = [p.invoice.invoice_id for p in start + live]
    assert len(set(ids)) == len(ids)


def test_the_invoice_sent_twice_is_already_there() -> None:
    start, live = choose(generate_ap(date(2026, 12, 28)).invoices)
    assert live[-1].invoice.duplicate_of in {p.invoice.invoice_id for p in start}
