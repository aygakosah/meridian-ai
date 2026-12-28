"""The order tools over a company's own imported orders (the `trial` database).

The same four tools and the same SQL as server.py, at their own address (/trial/mcp) with their own
database connection, so a question about one set of data can't be answered from the other. What
differs is what we can't know in advance about somebody's spreadsheet: its site names, its order
numbers, the dates it covers and the columns it doesn't have. Every result says so in
`about_the_file`, because "nothing was late last month" is wrong if the file starts this month.
"""

import re
from collections.abc import Awaitable, Callable
from datetime import date
from typing import Annotated, Any

from mcp.server import MCPServer
from mcp.server.auth.provider import TokenVerifier
from mcp.server.auth.settings import AuthSettings
from mcp.server.mcpserver.exceptions import ToolError
from pydantic import Field

from services.erp_mcp import queries
from services.erp_mcp.db import Db
from services.erp_mcp.messages import ERP_UNAVAILABLE
from services.erp_mcp.queries import GroupBy
from services.erp_mcp.server import READ_ONLY, audited
from services.erp_mcp.sql_guard import MAX_SQL_CHARS, SqlRejected, check_sql
from services.erp_mcp.tool_specs import load_specs, require
from services.knowledge.prompts import load_prompt

PATH = "/trial/mcp"
TOOLS_PROMPT = "erp-tools-imported.v1"
SQL_PROMPT = ("erp-sql-imported.tool", 1)
NOTHING = "No orders have been imported yet. They are loaded on the Import orders screen."
NO_DELIVERIES = "The file has no delivered dates, so on-time rates can't be worked out."
NO_ORDER_DATES = (
    "The file has no order dates, so when orders were placed is not known. Tell the reader that. "
    "If the question isn't about when orders were placed, leave order_date out of the query."
)

ABOUT_SQL = """
SELECT count(*)::int AS orders, min(order_date) AS first_ordered, max(order_date) AS last_ordered,
       min(promised_date) AS first_promised, max(promised_date) AS last_promised,
       count(*) FILTER (WHERE status <> 'open')::int AS not_open,
       coalesce(array_agg(DISTINCT site_id), '{}') AS sites,
       (SELECT count(delivered_on)::int FROM reporting.shipments) AS delivered
FROM reporting.orders
"""
FIND_SQL = """
SELECT order_id FROM reporting.orders WHERE lower(order_id) = lower(%(id)s)
ORDER BY order_id <> %(id)s LIMIT 1
"""


async def _about(db: Db) -> dict[str, Any]:
    ((row,),) = await db.fetch_many([(ABOUT_SQL, None)])
    return row


def _shown(about: dict[str, Any]) -> dict[str, Any]:
    """What the agent must know before it trusts a figure."""
    out: dict[str, Any] = {
        "orders": about["orders"],
        "promised_dates": f"{about['first_promised']} to {about['last_promised']}",
        "order_dates": f"{about['first_ordered']} to {about['last_ordered']}"
        if about["first_ordered"]
        else "not in the file",
    }
    if not about["delivered"]:
        out["delivered_dates"] = "not in the file"
    if not about["not_open"]:
        out["status"] = "every order is open; the file may not have had a status column"
    return out


def _site(about: dict[str, Any], asked: str | None) -> str | None:
    if not asked:
        return None
    for name in about["sites"]:
        if name.casefold() == asked.strip().casefold():
            return str(name)
    known = ", ".join(sorted(about["sites"])[:20])
    raise ToolError(f"There is no site called {asked[:30]!r} in the file. Its sites: {known}.")


def as_in_the_file(value: Any) -> Any:
    """4711#1 is how we store the first product of delivery 4711. The reader knows it as 4711."""
    if isinstance(value, dict):
        return {
            k: re.sub(r"#\d+$", "", v) if k == "po_id" and isinstance(v, str) else as_in_the_file(v)
            for k, v in value.items()
        }
    if isinstance(value, list):
        return [as_in_the_file(v) for v in value]
    return value


def build_imported_server(
    db: Db,
    auth: AuthSettings | None = None,
    verifier: TokenVerifier | None = None,
    today: Callable[[], date] = date.today,
) -> MCPServer:
    specs = load_specs(TOOLS_PROMPT)
    s1 = require(specs, "get_order", ["order_id"])
    s2 = require(specs, "list_at_risk_orders", ["site", "days_ahead"])
    s3 = require(specs, "get_delivery_performance", ["group_by", "start_date", "end_date", "site"])
    sql_tool = load_prompt(*SQL_PROMPT)
    mcp = MCPServer(
        "imported-orders",
        instructions="Read-only access to the orders a company imported from its own file.",
        token_verifier=verifier,
        auth=auth,
    )

    async def look_up(
        tool: str,
        args: dict[str, Any],
        run: Callable[[dict[str, Any]], Awaitable[dict[str, Any]]],
    ) -> dict[str, Any]:
        async def go() -> dict[str, Any]:
            about = await _about(db)
            if not about["orders"]:
                return {"nothing_imported": NOTHING}
            return {"about_the_file": _shown(about), **await run(about)}

        try:
            result: dict[str, Any] = as_in_the_file(await audited(tool, args, go, data="imported"))
        except ToolError as err:
            # The agent library hides the text of an error from the model. A refused request comes
            # back as an answer instead, so the model can read why and correct it.
            if str(err) == ERP_UNAVAILABLE:
                raise
            return {"problem": str(err)}
        return result

    @mcp.tool(name=s1.name, description=s1.description, annotations=READ_ONLY)
    async def get_order(
        order_id: Annotated[
            str, Field(min_length=1, max_length=40, description=s1.params["order_id"])
        ],
    ) -> dict[str, Any]:
        asked = order_id.strip().lstrip("#").strip()

        async def run(_: dict[str, Any]) -> dict[str, Any]:
            (found,) = await db.fetch_many([(FIND_SQL, {"id": asked})])
            order = await queries.get_order(db, found[0]["order_id"]) if found else None
            return order if order is not None else {"not_found": True, "order_id": asked}

        return await look_up(s1.name, {"order_id": asked}, run)

    @mcp.tool(name=s2.name, description=s2.description, annotations=READ_ONLY)
    async def list_at_risk_orders(
        site: Annotated[str | None, Field(max_length=60, description=s2.params["site"])] = None,
        days_ahead: Annotated[int, Field(ge=1, le=60, description=s2.params["days_ahead"])] = 14,
    ) -> dict[str, Any]:
        async def run(about: dict[str, Any]) -> dict[str, Any]:
            return await queries.list_at_risk_orders(db, _site(about, site), days_ahead)

        return await look_up(s2.name, {"site": site, "days_ahead": days_ahead}, run)

    @mcp.tool(name=s3.name, description=s3.description, annotations=READ_ONLY)
    async def get_delivery_performance(
        group_by: Annotated[GroupBy, Field(description=s3.params["group_by"])],
        start_date: Annotated[date, Field(description=s3.params["start_date"])],
        end_date: Annotated[date, Field(description=s3.params["end_date"])],
        site: Annotated[str | None, Field(max_length=60, description=s3.params["site"])] = None,
    ) -> dict[str, Any]:
        args = {"group_by": group_by, "start_date": start_date, "end_date": end_date, "site": site}

        async def run(about: dict[str, Any]) -> dict[str, Any]:
            if not about["delivered"]:
                raise ToolError(NO_DELIVERIES)
            if start_date > end_date:
                raise ToolError("start_date must be on or before end_date.")
            if start_date > today():
                raise ToolError(f"start_date must be on or before today, {today().isoformat()}.")
            result = await queries.get_delivery_performance(
                db, group_by, start_date, min(end_date, today()), _site(about, site)
            )
            for g in result["groups"]:
                known = g["late_supplier"] + g["late_carrier"] + g["late_internal"]
                g["late_not_known"] = g["orders_due"] - g["on_time"] - known
            return result

        return await look_up(s3.name, args, run)

    @mcp.tool(name="query_erp", description=sql_tool.text, annotations=READ_ONLY)
    async def query_erp(
        sql: Annotated[
            str,
            Field(
                min_length=1,
                max_length=MAX_SQL_CHARS,
                description="One PostgreSQL SELECT statement over the reporting views.",
            ),
        ],
    ) -> dict[str, Any]:
        async def run(about: dict[str, Any]) -> dict[str, Any]:
            try:
                checked = check_sql(sql)
            except SqlRejected as err:
                raise ToolError(f"Query rejected: {err}") from err
            # Counting on an empty column gives 0, and "no orders were placed last week" is then
            # a confident wrong answer (eval, 28 Dec). So these never run.
            if "order_date" in checked.lower() and not about["first_ordered"]:
                raise ToolError(NO_ORDER_DATES)
            if "order_delivery" in checked.lower() and not about["delivered"]:
                raise ToolError(NO_DELIVERIES)
            return await queries.run_sql(db, checked)

        return await look_up("query_erp", {"sql": sql[:1000]}, run)

    return mcp
