"""ERP MCP server: tools come from the prompt file, inputs are checked, every call is audited,
database errors never reach the agent, and bad tokens are refused. No real database: a fake."""

import asyncio
import json
import logging
from collections.abc import Sequence
from datetime import date, timedelta
from pathlib import Path
from typing import Any

import pytest
from mcp import Client

from services.erp_mcp.db import Statement
from services.erp_mcp.server import HISTORY_DAYS, EntraMcpVerifier, build_server, check_period
from services.erp_mcp.tool_specs import load_specs, require
from services.knowledge.auth import AuthError, User
from services.knowledge.prompts import load_prompt
from services.ops_agent.settings import OpsSettings

TODAY = date(2026, 12, 14)


class FakeDb:
    def __init__(self, results: list[list[dict[str, Any]]] | None = None, fail: bool = False):
        self.results = results or []
        self.fail = fail
        self.calls: list[Sequence[Statement]] = []

    async def fetch_many(self, statements: Sequence[Statement]) -> list[list[dict[str, Any]]]:
        self.calls.append(statements)
        if self.fail:
            raise RuntimeError('relation "erp.orders" permission denied for SECRET-DETAIL')
        return self.results or [[] for _ in statements]


def call(db: FakeDb, tool: str, args: dict[str, Any]) -> Any:
    async def go() -> Any:
        async with Client(build_server(db, today=lambda: TODAY)) as c:
            return await c.call_tool(tool, args)

    return asyncio.run(go())


def text(result: Any) -> str:
    return " ".join(getattr(x, "text", "") for x in result.content)


# ---- the prompt file is the single source of tool descriptions ---------------------------------
def test_specs_load_from_prompt_file() -> None:
    specs = load_specs("erp-tools.v2")
    assert set(specs) == {"get_order", "list_at_risk_orders", "get_delivery_performance"}
    assert "SO-" in specs["get_order"].params["order_id"]


def test_listed_tools_use_reviewed_descriptions_and_are_read_only() -> None:
    specs = load_specs("erp-tools.v2")

    async def go() -> Any:
        async with Client(build_server(FakeDb())) as c:
            return await c.list_tools()

    tools = asyncio.run(go()).tools
    assert {t.name for t in tools} == set(specs) | {"query_erp"}
    sql_tool = load_prompt("erp-sql.tool", 2).text
    for tool in tools:
        want = sql_tool if tool.name == "query_erp" else specs[tool.name].description
        assert tool.description == want
        assert tool.annotations is not None and tool.annotations.read_only_hint is True


def test_missing_tool_or_parameter_fails_at_start(tmp_path: Path) -> None:
    (tmp_path / "t.md").write_text('## Tool 1: x\nname: get_order\ndescription: "d"\n')
    specs = load_specs("t", root=tmp_path)
    with pytest.raises(ValueError, match="parameters"):
        require(specs, "get_order", ["order_id"])
    with pytest.raises(ValueError, match="not described"):
        require(specs, "list_at_risk_orders", [])


# ---- input checks happen before any SQL runs -------------------------------------------------
@pytest.mark.parametrize("bad", ["SO-1", "so-104471", "SO-104471; DROP TABLE x", "104471"])
def test_bad_order_id_rejected_without_touching_db(bad: str) -> None:
    db = FakeDb()
    assert call(db, "get_order", {"order_id": bad}).is_error
    assert db.calls == []


@pytest.mark.parametrize("args", [{"days_ahead": 0}, {"days_ahead": 15}, {"site": "LEEDS"}])
def test_at_risk_inputs_checked(args: dict[str, Any]) -> None:
    db = FakeDb()
    assert call(db, "list_at_risk_orders", args).is_error
    assert db.calls == []


def test_group_by_outside_allowed_values_rejected() -> None:
    db = FakeDb()
    args = {"group_by": "customer; DROP", "start_date": "2026-12-01", "end_date": "2026-12-14"}
    assert call(db, "get_delivery_performance", args).is_error
    assert db.calls == []


@pytest.mark.parametrize(
    ("start", "end", "msg"),
    [
        (date(2026, 12, 10), date(2026, 12, 1), "on or before end_date"),
        (date(2026, 10, 12), date(2026, 12, 1), "on or after 2026-10-13"),
        (date(2026, 12, 1), date(2026, 12, 20), "on or before today"),
    ],
)
def test_period_limits(start: date, end: date, msg: str) -> None:
    with pytest.raises(Exception, match=msg):
        check_period(start, end, TODAY)


def test_period_rejection_does_not_query() -> None:
    db = FakeDb()
    args = {"group_by": "site", "start_date": "2026-01-01", "end_date": "2026-12-14"}
    result = call(db, "get_delivery_performance", args)
    assert result.is_error and "2026-10-13" in text(result)
    assert db.calls == []


# ---- behaviour ----------------------------------------------------------------------------
def test_unknown_order_returns_not_found() -> None:
    result = call(FakeDb(), "get_order", {"order_id": "SO-999999"})
    assert not result.is_error
    assert result.structured_content == {"not_found": True, "order_id": "SO-999999"}


def test_values_bound_as_parameters_not_pasted_into_sql() -> None:
    db = FakeDb()
    call(db, "list_at_risk_orders", {"site": "LDS", "days_ahead": 7})
    ((query, params),) = db.calls[0]
    assert params is not None
    assert params["site"] == "LDS" and params["days"] == 7 and params["limit"] == 51
    assert "LDS" not in str(query)


def test_at_risk_truncates_at_50() -> None:
    rows = [{"order_id": f"SO-{100000 + i}"} for i in range(51)]
    result = call(FakeDb([rows]), "list_at_risk_orders", {})
    assert result.structured_content["truncated"] is True
    assert len(result.structured_content["orders"]) == 50


def test_db_error_is_hidden_from_agent_and_audited(caplog: pytest.LogCaptureFixture) -> None:
    caplog.set_level(logging.INFO, logger="erp_mcp.audit")
    result = call(FakeDb(fail=True), "get_order", {"order_id": "SO-104471"})
    assert result.is_error
    assert "SECRET-DETAIL" not in text(result) and "erp.orders" not in text(result)
    entry = json.loads(caplog.records[-1].getMessage())
    assert entry["outcome"] == "error" and entry["tool"] == "get_order"
    assert entry["args"] == {"order_id": "SO-104471"} and entry["caller"] == "local"


def test_every_successful_call_is_audited(caplog: pytest.LogCaptureFixture) -> None:
    caplog.set_level(logging.INFO, logger="erp_mcp.audit")
    call(FakeDb(), "list_at_risk_orders", {"site": "BRS"})
    entry = json.loads(caplog.records[-1].getMessage())
    assert entry["outcome"] == "ok" and entry["args"]["site"] == "BRS" and "ms" in entry


# ---- sign-in -------------------------------------------------------------------------------
class StubValidator:
    def __init__(self, ok: bool) -> None:
        self.ok = ok

    async def authenticate(self, token: str) -> User:
        if not self.ok:
            raise AuthError(401, "Invalid token")
        return User(oid="oid-123", token=token)


def test_verifier_refuses_bad_token() -> None:
    v = EntraMcpVerifier(StubValidator(ok=False), "Erp.Read")
    assert asyncio.run(v.verify_token("x")) is None


def test_verifier_passes_user_oid_for_audit() -> None:
    tok = asyncio.run(EntraMcpVerifier(StubValidator(ok=True), "Erp.Read").verify_token("x"))
    assert tok is not None and tok.subject == "oid-123" and tok.scopes == ["Erp.Read"]


# ---- text-to-SQL -------------------------------------------------------------------------------
def test_query_erp_rejected_sql_never_reaches_db() -> None:
    db = FakeDb()
    result = call(db, "query_erp", {"sql": "DELETE FROM reporting.orders"})
    assert result.is_error and "Query rejected" in text(result)
    assert db.calls == []


def test_query_erp_runs_capped_query_without_parameters() -> None:
    db = FakeDb([[{"n": 3}]])
    result = call(
        db,
        "query_erp",
        {"sql": "SELECT count(*) AS n FROM reporting.orders WHERE customer_name LIKE '%Homes%'"},
    )
    assert not result.is_error
    assert result.structured_content == {"row_count": 1, "rows": [{"n": 3}], "truncated": False}
    ((query, params),) = db.calls[0]
    assert params is None  # so the '%' in LIKE is not read as a placeholder
    assert str(query).endswith("LIMIT 201")


def test_query_erp_audits_the_sql(caplog: pytest.LogCaptureFixture) -> None:
    caplog.set_level(logging.INFO, logger="erp_mcp.audit")
    call(FakeDb(), "query_erp", {"sql": "SELECT * FROM erp.orders"})
    entry = json.loads(caplog.records[-1].getMessage())
    assert entry["outcome"] == "rejected" and entry["args"]["sql"] == "SELECT * FROM erp.orders"


def test_at_risk_returns_count() -> None:
    rows = [{"order_id": f"SO-{100000 + i}"} for i in range(9)]
    result = call(FakeDb([rows]), "list_at_risk_orders", {})
    assert result.structured_content["count"] == 9


def test_last_month_can_be_asked_on_any_day() -> None:
    day = date(2026, 1, 1)
    while day < date(2030, 1, 1):  # four years, so a leap year too
        end = day.replace(day=1) - timedelta(days=1)
        check_period(end.replace(day=1), end, day)
        day += timedelta(days=1)


def test_every_prompt_states_the_same_history_as_the_code() -> None:
    cfg = OpsSettings()
    texts = {
        "agent": load_prompt(cfg.prompt_id, cfg.prompt_version).text,
        "sql tool": load_prompt("erp-sql.tool", 2).text,
        "performance tool": load_specs("erp-tools.v2")["get_delivery_performance"].description,
        "start_date": load_specs("erp-tools.v2")["get_delivery_performance"].params["start_date"],
    }
    for name, text in texts.items():
        assert f"{HISTORY_DAYS} days" in text and "56 days" not in text, name
