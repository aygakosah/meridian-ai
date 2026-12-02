from datetime import date, datetime

import pytest

from primer.shipping import Shipment, days_late, late_shipments


def test_delivered_on_time_is_zero() -> None:
    s = Shipment("ORD-1", promised_date=date(2026, 12, 10), delivered_date=date(2026, 12, 9))
    assert days_late(s, today=date(2026, 12, 20)) == 0


def test_delivered_late_is_positive() -> None:
    s = Shipment("ORD-1", promised_date=date(2026, 12, 10), delivered_date=date(2026, 12, 15))
    assert days_late(s, today=date(2026, 12, 20)) == 5


def test_not_delivered_is_positive() -> None:
    s = Shipment("ORD-1", promised_date=date(2026, 12, 10), delivered_date=None)
    assert days_late(s, today=date(2026, 12, 20)) == 10


def test_not_delivered_is_zero_if_not_late() -> None:
    s = Shipment("ORD-1", promised_date=date(2026, 12, 10), delivered_date=None)
    assert days_late(s, today=date(2026, 12, 5)) == 0


def test_today_can_be_datetime() -> None:
    s = Shipment("ORD-1", promised_date=date(2026, 12, 10), delivered_date=None)
    assert days_late(s, today=date(2026, 12, 20)) == 10
    assert days_late(s, today=datetime(2026, 12, 20)) == 10


def test_datetime_fields_are_normalised_to_dates() -> None:
    s = Shipment("ORD-1", promised_date=datetime(2026, 12, 10, 9, 30), delivered_date=None)
    assert s.promised_date == date(2026, 12, 10)
    assert days_late(s, today=date(2026, 12, 20)) == 10


def test_delivered_same_day_as_promised_is_zero() -> None:
    s = Shipment("ORD-1", promised_date=date(2026, 12, 10), delivered_date=date(2026, 12, 10))
    assert days_late(s, today=date(2026, 12, 20)) == 0


def test_days_late_rejects_delivery_in_the_future() -> None:
    s = Shipment("ORD-1", promised_date=date(2026, 12, 10), delivered_date=date(2026, 12, 25))
    with pytest.raises(ValueError):
        days_late(s, today=date(2026, 12, 20))


def test_late_shipments_function() -> None:
    s1 = Shipment(
        "ORD-1", promised_date=date(2026, 12, 10), delivered_date=date(2026, 12, 15)
    )  # 5 days late
    s2 = Shipment("ORD-2", promised_date=date(2026, 12, 10), delivered_date=None)  # 10 days late
    s3 = Shipment(
        "ORD-3", promised_date=date(2026, 12, 10), delivered_date=date(2026, 12, 9)
    )  # on time
    shipments = [s1, s2, s3]
    late_shipments_list = late_shipments(shipments, today=date(2026, 12, 20))
    assert [s.order_id for s in late_shipments_list] == ["ORD-2", "ORD-1"]


def test_late_shipments_function_with_no_late_shipments() -> None:
    s1 = Shipment(
        "ORD-1", promised_date=date(2026, 12, 10), delivered_date=date(2026, 12, 9)
    )  # on time
    s2 = Shipment(
        "ORD-2", promised_date=date(2026, 12, 10), delivered_date=date(2026, 12, 10)
    )  # on time
    shipments = [s1, s2]
    late_shipments_list = late_shipments(shipments, today=date(2026, 12, 20))
    assert late_shipments_list == []


def test_late_shipments_function_with_all_late_shipments() -> None:
    s1 = Shipment(
        "ORD-1", promised_date=date(2026, 12, 10), delivered_date=date(2026, 12, 15)
    )  # 5 days late
    s2 = Shipment("ORD-2", promised_date=date(2026, 12, 10), delivered_date=None)  # 10 days late
    shipments = [s1, s2]
    late_shipments_list = late_shipments(shipments, today=date(2026, 12, 20))
    assert [s.order_id for s in late_shipments_list] == ["ORD-2", "ORD-1"]


def test_late_shipments_skips_bad_record_and_keeps_going(
    caplog: pytest.LogCaptureFixture,
) -> None:
    good = Shipment("ORD-1", promised_date=date(2026, 12, 10), delivered_date=None)  # 10 late
    bad = Shipment(
        "ORD-2", promised_date=date(2026, 12, 10), delivered_date=date(2026, 12, 25)
    )  # delivered "in the future" = bad data
    result = late_shipments([good, bad], today=date(2026, 12, 20))
    assert [s.order_id for s in result] == ["ORD-1"]
    assert "ORD-2" in caplog.text  # the bad record was logged, not silently dropped


def test_late_shipments_function_with_empty_list() -> None:
    shipments: list[Shipment] = []
    late_shipments_list = late_shipments(shipments, today=date(2026, 12, 20))
    assert late_shipments_list == []
