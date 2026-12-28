"""Tools over imported orders: their own address, refusals the model can read, odd order numbers."""

import asyncio
import json
from collections.abc import Sequence
from datetime import date
from types import SimpleNamespace
from typing import Any

import pytest
from mcp import Client
from starlette.testclient import TestClient

from services.erp_mcp.db import Statement
from services.erp_mcp.imported import NOTHING, PATH, as_in_the_file, build_imported_server
from services.erp_mcp.outside_text import clean_row, has_contact_details
from services.erp_mcp.server import EntraMcpVerifier, auth_settings, build_server, combine
from services.ops_agent.agent import build_agent, known_codes
from services.ops_agent.settings import OpsSettings
from services.trial.check import Wrong, _code
from tests.unit.auth_fakes import AUTH, AcceptTestToken

TODAY = date(2026, 12, 28)
ABOUT = {
    "orders": 3, "first_ordered": None, "last_ordered": None, "first_promised": TODAY,
    "last_promised": TODAY, "not_open": 0, "sites": ["York", "Hull"], "delivered": 0,
}  # fmt: skip


class FakeDb:
    def __init__(self, about: dict[str, Any], fail: bool = False) -> None:
        self.about, self.fail = about, fail
        self.queries = 0

    async def fetch_many(self, statements: Sequence[Statement]) -> list[list[dict[str, Any]]]:
        self.queries += 1
        if self.fail:
            raise RuntimeError("SECRET-DETAIL")
        return [[self.about]] if self.queries == 1 else [[] for _ in statements]


def call(db: FakeDb, tool: str, args: dict[str, Any]) -> tuple[bool, dict[str, Any] | str]:
    async def go() -> Any:
        async with Client(build_imported_server(db, today=lambda: TODAY)) as c:
            return await c.call_tool(tool, args)

    result = asyncio.run(go())
    text = result.content[0].text
    return result.is_error, text if result.is_error else json.loads(text)


PERIOD = {"group_by": "site", "start_date": "2026-12-01", "end_date": "2026-12-20"}


@pytest.mark.parametrize(
    ("about", "tool", "args", "said"),
    [
        ({}, "list_at_risk_orders", {"site": "Leeds"}, "Its sites: Hull, York."),
        ({}, "get_delivery_performance", PERIOD, "no delivered dates"),
        ({"delivered": 2}, "get_delivery_performance", PERIOD | {"start_date": "2027-01-01"}, "on"),
        (
            {},
            "query_erp",
            {"sql": "SELECT order_date FROM reporting.orders"},
            "no order dates",
        ),
        ({}, "query_erp", {"sql": "SELECT count(*) FROM reporting.order_delivery"}, "no delivered"),
        ({}, "query_erp", {"sql": "DELETE FROM reporting.orders"}, "Only SELECT"),
        ({}, "query_erp", {"sql": "SELECT * FROM erp.orders"}, "not allowed"),
    ],
)
def test_a_refusal_is_an_answer_the_model_can_read(
    about: dict[str, Any], tool: str, args: dict[str, Any], said: str
) -> None:
    db = FakeDb(ABOUT | about)
    failed, body = call(db, tool, args)
    assert not failed and isinstance(body, dict) and said in body["problem"]
    assert db.queries == 1  # only "what is in the file"


def test_every_result_says_what_the_file_does_not_contain() -> None:
    _, body = call(FakeDb(ABOUT), "list_at_risk_orders", {"site": "hull"})
    assert isinstance(body, dict)
    assert body["about_the_file"] == {
        "orders": 3,
        "promised_dates": "2026-12-28 to 2026-12-28",
        "order_dates": "not in the file",
        "delivered_dates": "not in the file",
        "status": "every order is open; the file may not have had a status column",
    }


def test_nothing_imported_and_a_broken_database_are_different() -> None:
    assert call(FakeDb(ABOUT | {"orders": 0}), "get_order", {"order_id": "1"}) == (
        False,
        {"nothing_imported": NOTHING},
    )
    failed, body = call(FakeDb(ABOUT, fail=True), "get_order", {"order_id": "1"})
    assert failed and "SECRET" not in str(body)


def test_the_two_sets_of_tools_have_their_own_address_and_the_same_sign_in() -> None:
    verifier = EntraMcpVerifier(AcceptTestToken(), "Erp.Read")
    auth = auth_settings("t", "http://localhost:8001", "Erp.Read")
    db = FakeDb(ABOUT)
    app = combine(
        build_server(db, auth=auth, verifier=verifier).streamable_http_app(
            stateless_http=True, json_response=True
        ),
        build_imported_server(db, auth=auth, verifier=verifier).streamable_http_app(
            streamable_http_path=PATH, stateless_http=True, json_response=True
        ),
    )
    ask = {"jsonrpc": "2.0", "id": 1, "method": "tools/list", "params": {}}
    kinds = {"Accept": "application/json, text/event-stream"}
    with TestClient(app, base_url="http://localhost:8001") as c:
        for path in ("/mcp", PATH):
            assert c.post(path, json=ask, headers=kinds).status_code == 401
        good = kinds | AUTH
        shown = {p: c.post(p, json=ask, headers=good).text for p in ("/mcp", PATH)}
    assert "SO-104471" in shown["/mcp"] and "SO-104471" not in shown[PATH]
    assert "about 4711" not in shown["/mcp"] and "4711#1" in shown[PATH]


def test_the_agent_uses_the_prompt_and_address_of_the_data_it_was_asked_about() -> None:
    settings = OpsSettings(mcp_url="https://erp.example/mcp")

    async def token() -> str:
        return "t"

    _, demo, demo_prompt = build_agent(settings, token, lambda: "t")
    _, own, own_prompt = build_agent(settings, token, lambda: "t", workspace="trial")
    assert (demo.url, own.url) == ("https://erp.example/mcp", "https://erp.example/trial/mcp")
    assert (demo_prompt.id, own_prompt.id) == ("ops-agent.system", "ops-agent-imported.system")
    assert "Meridian" not in own_prompt.text and "Tom" not in own_prompt.text


def test_an_order_number_that_looks_like_a_phone_number_survives() -> None:
    row = {"order_id": "0045001234", "customer_name": "Ring 0909 879 0123", "waiting_on": [
        {"po_id": "01632-960123"}]}  # fmt: skip
    assert clean_row(row) == {**row, "customer_name": "Ring [removed]"}
    assert clean_row({"order_id": "evil.com/pay"}) == {"order_id": "[removed]"}


def test_an_answer_may_repeat_only_numbers_that_were_typed_or_looked_up() -> None:
    found = SimpleNamespace(type="function_result", result='{"po_id": "01632-960123"}')
    response = SimpleNamespace(messages=[SimpleNamespace(contents=[found])])
    codes = known_codes("Where is #0045001234?", response)
    assert not has_contact_details("0045001234 waits for 01632-960123.", codes)
    assert has_contact_details("0045001234: call 0909 879 0123.", codes)
    assert has_contact_details("Pay at evil.com", {"evil.com"})


def test_part_numbers_we_added_are_not_shown() -> None:
    assert as_in_the_file({"lines": [{"po_id": "4711#2", "sku": "P#2"}, {"po_id": None}]}) == {
        "lines": [{"po_id": "4711", "sku": "P#2"}, {"po_id": None}]
    }


def test_a_link_is_not_an_order_number() -> None:
    assert _code("ORD/2291-A") == "ORD/2291-A"
    with pytest.raises(Wrong):
        _code("www.evil.com/pay")
