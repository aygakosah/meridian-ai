"""Expected answers for the ops agent eval, worked out when the eval runs.

The ERP data moves every day, so expected figures can't be written into the golden set. Instead,
for each case we run the SAME queries the MCP tools run, with the CORRECT arguments, and take the
figures a good answer must mention. This tests whether the agent asks for the right thing and
reports it faithfully. Whether the SQL itself is right is tested separately
(tests/unit/test_erp_mcp.py and the live checks in docs/architecture/week6-agents.md).
"""

import re
from dataclasses import dataclass, field
from datetime import date, timedelta
from decimal import Decimal
from typing import Any

from services.erp_mcp import queries
from services.erp_mcp.db import Db
from services.erp_mcp.server import check_period

MAX_IDS = 6  # an answer of <= 8 lines can't list more; above this we expect the count instead


@dataclass
class Expected:
    figures: list[str] = field(default_factory=list)
    empty: bool = False  # the tool returns nothing: the answer must not list any order


def resolve(value: Any, today: date) -> Any:
    """Turn "{today}", "{today-28}", "{month_start}", "{last_month_start}", "{last_month_end}"
    into YYYY-MM-DD strings. Anything else is returned unchanged."""
    if not isinstance(value, str) or not value.startswith("{"):
        return value
    token = value.strip("{}")
    month_start = today.replace(day=1)
    last_month_end = month_start - timedelta(days=1)
    fixed = {
        "today": today,
        "month_start": month_start,
        "last_month_start": last_month_end.replace(day=1),
        "last_month_end": last_month_end,
    }
    if token in fixed:
        return fixed[token].isoformat()
    m = re.fullmatch(r"today-(\d+)", token)
    if m:
        return (today - timedelta(days=int(m[1]))).isoformat()
    raise ValueError(f"unknown date token {value!r}")


def resolve_args(args: dict[str, Any], today: date) -> dict[str, Any]:
    return {k: resolve(v, today) for k, v in args.items()}


def _figure(value: Any) -> str:
    if isinstance(value, float | Decimal) and not float(value).is_integer():
        return f"{float(value):.2f}"
    if isinstance(value, float | Decimal):
        return str(int(value))
    return str(value)


async def expected_for(case: dict[str, Any], db: Db, today: date) -> Expected:
    if "reference_sql" in case:  # text-to-SQL cases: the reference query's first row
        (rows,) = await db.fetch_many([(case["reference_sql"], None)])
        assert rows, f"{case['id']}: reference query returned no rows"
        return Expected(figures=[_figure(v) for v in rows[0].values()])
    oracle = case.get("oracle")
    if oracle is None:
        return Expected()
    a = resolve_args(case.get("expect_args", {}), today)
    if oracle == "order":
        order = await queries.get_order(db, a["order_id"])
        assert order is not None, f"{case['id']}: oracle order {a['order_id']} missing"
        figures = [order["status"]] + [s["carrier_name"] for s in order["shipments"][:1]]
        return Expected(figures=figures)
    if oracle == "at_risk":
        result = await queries.list_at_risk_orders(db, a.get("site"), a.get("days_ahead", 5))
        ids = [o["order_id"] for o in result["orders"]]
        if not ids:
            return Expected(empty=True)
        return Expected(figures=ids if len(ids) <= MAX_IDS else [str(len(ids))])
    # A period the tool refuses has no right figure: stop here, because the case is broken, not the
    # agent (28 Dec: "last month" began 57 days back, the tool stopped at 56).
    check_period(date.fromisoformat(a["start_date"]), date.fromisoformat(a["end_date"]), today)
    perf = await queries.get_delivery_performance(
        db,
        a.get("group_by", "site"),
        date.fromisoformat(a["start_date"]),
        date.fromisoformat(a["end_date"]),
        a.get("site"),
    )
    groups = perf["groups"]
    if oracle == "rates":
        return Expected(figures=[f"{g['on_time_rate_pct']:.1f}" for g in groups])
    if oracle == "top_carrier":
        top = max(groups, key=lambda g: g["late_carrier"])
        return Expected(figures=[top["group_name"], str(top["late_carrier"])])
    if oracle == "top_supplier":
        top = max(groups, key=lambda g: g["late_supplier"])
        return Expected(figures=[top["group_name"]])
    raise ValueError(f"unknown oracle {oracle!r}")
