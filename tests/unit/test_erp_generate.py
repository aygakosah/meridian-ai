from datetime import date

from data.erp.generate import generate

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
