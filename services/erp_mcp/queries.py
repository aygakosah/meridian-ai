"""The SQL behind the three tools. Inputs arrive already validated; values are always bound as
parameters, never pasted into SQL text. The only composed part (the GROUP BY column) comes from a
fixed table below, never from the caller's text."""

from datetime import date
from decimal import Decimal
from typing import Any, Literal

from psycopg import sql

from services.erp_mcp.db import Db
from services.erp_mcp.outside_text import clean_value
from services.erp_mcp.sql_guard import MAX_ROWS

MAX_AT_RISK = 50

Site = Literal["LDS", "DAV", "BRS"]
GroupBy = Literal["site", "carrier", "supplier"]


def _clean(row: dict[str, Any]) -> dict[str, Any]:
    """Make rows JSON-friendly: dates as YYYY-MM-DD, money as float. Text is cleaned, because an
    outsider may have written it and a model will read it."""
    out: dict[str, Any] = {}
    for k, v in row.items():
        if isinstance(v, date):
            v = v.isoformat()
        elif isinstance(v, Decimal):
            v = float(v)
        out[k] = clean_value(v)
    return out


async def get_order(db: Db, order_id: str) -> dict[str, Any] | None:
    p = {"id": order_id}
    head, lines, ships = await db.fetch_many(
        [
            (
                """SELECT order_id, customer_id, customer_name, site_id, order_date,
                          promised_date, status, value_gbp
                   FROM reporting.orders WHERE order_id = %(id)s""",
                p,
            ),
            (
                """SELECT line_no, sku, description, qty, po_id FROM reporting.order_lines
                   WHERE order_id = %(id)s ORDER BY line_no""",
                p,
            ),
            (
                """SELECT shipment_id, carrier_name, despatched_on, delivered_on
                   FROM reporting.shipments WHERE order_id = %(id)s ORDER BY despatched_on""",
                p,
            ),
        ]
    )
    if not head:
        return None
    order = _clean(head[0])
    order["lines"] = [_clean(r) for r in lines]
    order["shipments"] = [_clean(r) for r in ships]
    return order


AT_RISK_SQL = """
SELECT o.order_id, o.customer_name, o.site_id, o.promised_date, o.value_gbp,
       json_agg(json_build_object(
           'po_id', po.po_id, 'supplier', po.supplier_name,
           'expected_date', po.expected_date,
           'expected_date_passed', po.expected_date < CURRENT_DATE)
         ORDER BY po.expected_date) AS waiting_on
FROM reporting.orders o
JOIN reporting.order_lines l USING (order_id)
JOIN reporting.purchase_orders po ON po.po_id = l.po_id
WHERE o.status IN ('open', 'picking')
  AND o.promised_date BETWEEN CURRENT_DATE AND CURRENT_DATE + %(days)s
  AND po.received_date IS NULL
  AND (%(site)s::text IS NULL OR o.site_id = %(site)s)
GROUP BY o.order_id, o.customer_name, o.site_id, o.promised_date, o.value_gbp
ORDER BY o.promised_date, o.order_id
LIMIT %(limit)s
"""


async def list_at_risk_orders(db: Db, site: Site | None, days_ahead: int) -> dict[str, Any]:
    params = {"site": site, "days": days_ahead, "limit": MAX_AT_RISK + 1}
    (rows,) = await db.fetch_many([(AT_RISK_SQL, params)])
    orders = [_clean(r) for r in rows[:MAX_AT_RISK]]
    return {
        # The total is computed here so the model never has to count a list (16 Dec eval:
        # it said 10 when the list had 9).
        "count": len(orders),
        "orders": orders,
        "truncated": len(rows) > MAX_AT_RISK,
        "reason_note": "waiting_on shows the likely cause, not a certainty",
    }


# group_by value -> (FROM/JOIN clause, the column to group on). Fixed text only.
_GROUPS: dict[str, tuple[str, str]] = {
    "site": ("reporting.order_delivery d", "d.site_id"),
    "carrier": (
        """reporting.order_delivery d
           LEFT JOIN (SELECT DISTINCT carrier_id, carrier_name FROM reporting.shipments) c
             ON c.carrier_id = d.carrier_id""",
        "coalesce(c.carrier_name, 'not yet despatched')",
    ),
    "supplier": (
        """reporting.order_delivery d
           JOIN (SELECT DISTINCT l.order_id, po.supplier_name
                 FROM reporting.order_lines l
                 JOIN reporting.purchase_orders po ON po.po_id = l.po_id) s
             ON s.order_id = d.order_id""",
        "s.supplier_name",
    ),
}

_PERF = """
SELECT {key} AS group_name,
       count(*) AS orders_due,
       count(*) FILTER (WHERE d.on_time) AS on_time,
       round(100.0 * count(*) FILTER (WHERE d.on_time) / count(*), 1) AS on_time_rate_pct,
       count(*) FILTER (WHERE d.late_cause = 'supplier') AS late_supplier,
       count(*) FILTER (WHERE d.late_cause = 'carrier') AS late_carrier,
       count(*) FILTER (WHERE d.late_cause = 'internal') AS late_internal
FROM {source}
WHERE d.promised_date BETWEEN %(start)s AND %(end)s
  AND (%(site)s::text IS NULL OR d.site_id = %(site)s)
GROUP BY 1
ORDER BY count(*) FILTER (WHERE NOT d.on_time) DESC, 1
"""


async def get_delivery_performance(
    db: Db, group_by: GroupBy, start: date, end: date, site: Site | None
) -> dict[str, Any]:
    source, key = _GROUPS[group_by]
    query = sql.SQL(_PERF).format(key=sql.SQL(key), source=sql.SQL(source))
    (rows,) = await db.fetch_many([(query, {"start": start, "end": end, "site": site})])
    result: dict[str, Any] = {
        "group_by": group_by,
        "start_date": start.isoformat(),
        "end_date": end.isoformat(),
        "groups": [_clean(r) for r in rows],
    }
    if group_by == "supplier":
        result["note"] = (
            "Covers only orders that waited on inbound stock; an order waiting on two suppliers "
            "counts under both."
        )
    return result


async def run_sql(db: Db, checked_sql: str) -> dict[str, Any]:
    """Run a query that has ALREADY passed sql_guard.check_sql (which caps it at MAX_ROWS + 1)."""
    (rows,) = await db.fetch_many([(checked_sql, None)])
    return {
        "row_count": min(len(rows), MAX_ROWS),
        "rows": [_clean(r) for r in rows[:MAX_ROWS]],
        "truncated": len(rows) > MAX_ROWS,
    }
