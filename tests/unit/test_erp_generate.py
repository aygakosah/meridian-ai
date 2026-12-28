from collections import Counter
from datetime import date, timedelta

from data.erp.generate import generate
from services.erp_mcp.server import HISTORY_DAYS

ANCHOR = date(2026, 12, 14)


def test_same_seed_same_data() -> None:
    assert generate(ANCHOR).orders[:50] == generate(ANCHOR).orders[:50]


def test_ids_unique_and_lines_reference_orders() -> None:
    e = generate(ANCHOR)
    ids = [o[0] for o in e.orders]
    assert len(ids) == len(set(ids))
    assert {ln[0] for ln in e.order_lines} <= set(ids)
    assert {s[1] for s in e.shipments} <= set(ids)


def test_nothing_happens_after_the_anchor_date() -> None:
    e = generate(ANCHOR)
    assert all(o[3] <= ANCHOR for o in e.orders)
    assert all(s[3] <= ANCHOR and (s[4] is None or s[4] <= ANCHOR) for s in e.shipments)
    assert all(p[6] is None or p[6] <= ANCHOR for p in e.purchase_orders)


def test_lines_waiting_on_stock_point_at_a_real_po() -> None:
    e = generate(ANCHOR)
    pos = {p[0] for p in e.purchase_orders}
    assert all(ln[4] in pos for ln in e.order_lines if ln[4])


def test_every_working_day_the_tools_answer_for_has_a_full_days_orders() -> None:
    due = Counter(o[4] for o in generate(ANCHOR).orders)
    days = [ANCHOR - timedelta(days=n) for n in range(HISTORY_DAYS + 1)]
    thin = {str(d): due[d] for d in days if d.weekday() < 5 and due[d] < 90}
    assert not thin
