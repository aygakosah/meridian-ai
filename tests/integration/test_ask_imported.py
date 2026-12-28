"""The tools behind "Ask about orders", on a company's file in a real Postgres. The right answers
come from the file's rows (evals/imported_file.py), not from our own SQL."""

import json
from datetime import date, timedelta
from typing import Any

import psycopg
import pytest
from mcp import Client

from evals import imported_file as f
from evals.run_ops_imported import LocalDb, put
from services.erp_mcp.imported import build_imported_server
from tests.integration.conftest import run

TODAY = date.today()  # the views use the database's own date
ORDERS = f.make(TODAY)
START = TODAY - timedelta(days=28)


def ask(url: str, content: bytes | None, *calls: tuple[str, dict[str, Any]]) -> list[Any]:
    async def go() -> list[Any]:
        await put(url, content, TODAY)
        async with Client(build_imported_server(LocalDb(url))) as c:
            return [json.loads((await c.call_tool(t, a)).content[0].text) for t, a in calls]  # type: ignore[union-attr]

    out: list[Any] = []

    async def keep() -> None:
        out.extend(await go())

    run(keep())
    return out


def test_every_figure_matches_the_file(trial_url: str) -> None:
    period = {"start_date": START.isoformat(), "end_date": TODAY.isoformat()}
    done = next(o for o in ORDERS if o.delivered)
    order, risk, york, sites, carriers, top, late = ask(
        trial_url, f.as_csv(ORDERS),
        ("get_order", {"order_id": f"#{done.number}"}),
        ("list_at_risk_orders", {"days_ahead": 14}),
        ("list_at_risk_orders", {"days_ahead": 5, "site": "york"}),
        ("get_delivery_performance", {"group_by": "site", **period}),
        ("get_delivery_performance", {"group_by": "carrier", **period}),
        ("query_erp", {"sql": "SELECT customer_name, sum(value_gbp) AS v FROM reporting.orders "
                              "WHERE status IN ('open', 'picking') GROUP BY 1 ORDER BY 2 DESC"}),
        ("query_erp", {"sql": "SELECT count(*) AS n FROM reporting.order_delivery "
                              "WHERE delivered_on IS NULL"}),
    )  # fmt: skip
    assert order["order_id"] == done.number and order["customer_name"] == done.customer
    assert order["shipments"][0]["delivered_on"] == str(done.delivered)
    assert {o["order_id"] for o in risk["orders"]} == {
        o.number for o in f.at_risk(ORDERS, TODAY, 14)
    }
    assert york["count"] == len(f.at_risk(ORDERS, TODAY, 5, "York"))
    assert {g["group_name"]: g["on_time_rate_pct"] for g in sites["groups"]} == f.rates(
        ORDERS, "site", START, TODAY
    )
    by_carrier = f.rates(ORDERS, "carrier", START, TODAY)
    shown = {g["group_name"]: g["on_time_rate_pct"] for g in carriers["groups"]}
    assert {k: v for k, v in shown.items() if k in f.CARRIERS} == {
        k: v for k, v in by_carrier.items() if k
    }
    assert [r["customer_name"] for r in top["rows"][:3]] == f.top_open(ORDERS, 3)
    assert late["rows"][0]["n"] == len(f.overdue(ORDERS, TODAY))


def test_what_the_file_does_not_say_is_empty_not_guessed(trial_url: str) -> None:
    late = f.Order("77", START, "Tarn Hotels", "Hose 10m", 1, 9.0, TODAY - timedelta(days=5),
                   "Hull", "delivered", None, TODAY - timedelta(days=1),
                   "Border Haulage")  # fmt: skip
    order, sites = ask(
        trial_url, f.as_csv([late], ("Order Date",)),
        ("get_order", {"order_id": "77"}),
        ("get_delivery_performance",
         {"group_by": "site", "start_date": str(START), "end_date": str(TODAY)}),
    )  # fmt: skip
    assert order["order_date"] is None and order["shipments"][0]["despatched_on"] is None
    [hull] = sites["groups"]
    assert (hull["late_not_known"], hull["late_carrier"], hull["late_internal"]) == (1, 0, 0)


def test_without_delivered_dates_nothing_looks_late(trial_url: str) -> None:
    [perf] = ask(
        trial_url, f.as_csv([o for o in ORDERS if not o.delivered], ("Delivered", "Despatched")),
        ("get_delivery_performance",
         {"group_by": "site", "start_date": str(START), "end_date": str(TODAY)}),
    )  # fmt: skip
    assert "no delivered dates" in perf["problem"]
    with psycopg.connect(trial_url) as conn:  # and the view itself, if a query ever got there
        assert conn.execute("SELECT count(*) FROM reporting.order_delivery").fetchone() == (0,)


def test_the_reader_role_cannot_change_imported_orders(trial_url: str) -> None:
    with psycopg.connect(trial_url) as conn:
        conn.execute("SET ROLE erp_reader")
        with pytest.raises(psycopg.errors.InsufficientPrivilege):
            conn.execute("DELETE FROM erp.orders")
