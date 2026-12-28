"""The ERP MCP server: three read-only tools, described by the versioned prompt file.

Every tool call writes one audit line (who, which tool, which arguments, outcome, rows, time).
Errors from the database are never passed to the agent: it gets a short, safe message instead.
"""

import json
import logging
import time
from collections.abc import AsyncIterator, Awaitable, Callable
from contextlib import AsyncExitStack, asynccontextmanager
from datetime import date, timedelta
from typing import Annotated, Any

from mcp.server import MCPServer
from mcp.server.auth.middleware.auth_context import get_access_token
from mcp.server.auth.provider import AccessToken, TokenVerifier
from mcp.server.auth.settings import AuthSettings
from mcp.server.mcpserver.exceptions import ToolError
from mcp.types import ToolAnnotations
from pydantic import AnyHttpUrl, Field
from starlette.applications import Starlette

from services.erp_mcp import queries
from services.erp_mcp.db import Db
from services.erp_mcp.messages import ERP_UNAVAILABLE
from services.erp_mcp.queries import GroupBy, Site
from services.erp_mcp.sql_guard import MAX_SQL_CHARS, SqlRejected, check_sql
from services.erp_mcp.tool_specs import load_specs, require
from services.knowledge.auth import Authenticator, AuthError
from services.knowledge.prompts import load_prompt

audit = logging.getLogger("erp_mcp.audit")
log = logging.getLogger("erp_mcp")

# How far back the tools answer. "Last month" can start 61 days ago (asked on the 31st, after a
# 31-day month), so less than that breaks it at month end. The tool and agent prompts say this
# number too: tests/unit/test_erp_mcp.py keeps them the same.
HISTORY_DAYS = 62
READ_ONLY = ToolAnnotations(read_only_hint=True, destructive_hint=False, idempotent_hint=True)


class EntraMcpVerifier(TokenVerifier):
    """Adapts our Week 5 Entra validator (signature, issuer, audience, expiry, scope) to the SDK.
    Any failure means None, which the SDK turns into 401: the server fails closed."""

    def __init__(self, validator: Authenticator, scope: str) -> None:
        self._validator = validator
        self._scope = scope

    async def verify_token(self, token: str) -> AccessToken | None:
        try:
            user = await self._validator.authenticate(token)
        except AuthError:
            return None
        return AccessToken(token=token, client_id="entra", scopes=[self._scope], subject=user.oid)


def _caller() -> str:
    tok = get_access_token()
    return tok.subject or "unknown" if tok else "local"  # "local" = in-process tests and scripts


async def audited(
    tool: str, args: dict[str, Any], run: Callable[[], Awaitable[Any]], data: str = "meridian"
) -> Any:
    started = time.perf_counter()
    entry: dict[str, Any] = {"tool": tool, "data": data, "caller": _caller(), "args": args}
    try:
        result = await run()
    except ToolError as err:  # our own validation: safe to show the agent
        entry |= {"outcome": "rejected", "detail": str(err)}
        raise
    except Exception as err:
        log.exception("tool %s failed", tool)
        entry |= {"outcome": "error", "error_type": type(err).__name__}
        raise ToolError(ERP_UNAVAILABLE) from err
    else:
        rows = 0 if result is None else len(result.get("orders", result.get("groups", [result])))
        entry |= {"outcome": "not_found" if result is None else "ok", "rows": rows}
        return result
    finally:
        entry["ms"] = round((time.perf_counter() - started) * 1000)
        audit.info(json.dumps(entry, default=str))


def check_period(start: date, end: date, today: date) -> None:
    earliest = today - timedelta(days=HISTORY_DAYS)
    if start > end:
        raise ToolError("start_date must be on or before end_date.")
    if start < earliest:
        raise ToolError(
            f"start_date must be on or after {earliest.isoformat()} "
            f"(data covers {HISTORY_DAYS} days)."
        )
    if end > today:
        raise ToolError(f"end_date must be on or before today, {today.isoformat()}.")


def build_server(
    db: Db,
    tools_prompt: str = "erp-tools.v2",
    sql_prompt_version: int = 3,
    auth: AuthSettings | None = None,
    verifier: TokenVerifier | None = None,
    today: Callable[[], date] = date.today,
) -> MCPServer:
    specs = load_specs(tools_prompt)
    s1 = require(specs, "get_order", ["order_id"])
    s2 = require(specs, "list_at_risk_orders", ["site", "days_ahead"])
    s3 = require(specs, "get_delivery_performance", ["group_by", "start_date", "end_date", "site"])

    mcp = MCPServer(
        "meridian-erp",
        instructions="Read-only access to Meridian Supply Co. order, delivery and supplier data.",
        token_verifier=verifier,
        auth=auth,
    )

    @mcp.tool(name=s1.name, description=s1.description, annotations=READ_ONLY)
    async def get_order(
        order_id: Annotated[str, Field(pattern=r"^SO-\d{6}$", description=s1.params["order_id"])],
    ) -> dict[str, Any]:
        async def run() -> Any:
            return await queries.get_order(db, order_id)

        order = await audited(s1.name, {"order_id": order_id}, run)
        return order if order is not None else {"not_found": True, "order_id": order_id}

    @mcp.tool(name=s2.name, description=s2.description, annotations=READ_ONLY)
    async def list_at_risk_orders(
        site: Annotated[Site | None, Field(description=s2.params["site"])] = None,
        days_ahead: Annotated[int, Field(ge=1, le=14, description=s2.params["days_ahead"])] = 5,
    ) -> dict[str, Any]:
        async def run() -> Any:
            return await queries.list_at_risk_orders(db, site, days_ahead)

        result: dict[str, Any] = await audited(
            s2.name, {"site": site, "days_ahead": days_ahead}, run
        )
        return result

    @mcp.tool(name=s3.name, description=s3.description, annotations=READ_ONLY)
    async def get_delivery_performance(
        group_by: Annotated[GroupBy, Field(description=s3.params["group_by"])],
        start_date: Annotated[date, Field(description=s3.params["start_date"])],
        end_date: Annotated[date, Field(description=s3.params["end_date"])],
        site: Annotated[Site | None, Field(description=s3.params["site"])] = None,
    ) -> dict[str, Any]:
        args = {"group_by": group_by, "start_date": start_date, "end_date": end_date, "site": site}

        async def run() -> Any:
            check_period(start_date, end_date, today())
            return await queries.get_delivery_performance(db, group_by, start_date, end_date, site)

        result: dict[str, Any] = await audited(s3.name, args, run)
        return result

    sql_tool = load_prompt("erp-sql.tool", sql_prompt_version)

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
        async def run() -> Any:
            try:
                checked = check_sql(sql)
            except SqlRejected as err:
                raise ToolError(f"Query rejected: {err}") from err
            return await queries.run_sql(db, checked)

        # The SQL goes into the audit log (capped), so every query the model wrote can be reviewed.
        result: dict[str, Any] = await audited("query_erp", {"sql": sql[:1000]}, run)
        return result

    return mcp


def combine(first: Starlette, *others: Starlette) -> Starlette:
    """Several MCP servers in one app, each at its own path. All must use the same sign-in: the
    token is checked by the first one's middleware."""

    @asynccontextmanager
    async def lifespan(_: Starlette) -> AsyncIterator[None]:
        async with AsyncExitStack() as stack:
            for app in (first, *others):
                await stack.enter_async_context(app.router.lifespan_context(app))
            yield

    routes = [r for app in (first, *others) for r in app.routes]
    return Starlette(routes=routes, middleware=first.user_middleware, lifespan=lifespan)


def auth_settings(tenant_id: str, public_url: str, scope: str, path: str = "/mcp") -> AuthSettings:
    return AuthSettings(
        issuer_url=AnyHttpUrl(f"https://login.microsoftonline.com/{tenant_id}/v2.0"),
        resource_server_url=AnyHttpUrl(f"{public_url.rstrip('/')}{path}"),
        required_scopes=[scope],
        # Entra puts our app's client id in `aud`, not this URL; the validator checks `aud`.
        validate_token_resource=False,
    )
