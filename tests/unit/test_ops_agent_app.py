"""Ops agent web service: sign-in, whose token reaches the ERP, limits, failures, audit log."""

import asyncio
import logging
from collections.abc import Iterator
from typing import Any

import pytest
from agent_framework.exceptions import (
    ChatClientContentFilterException,
    ChatClientException,
    ToolException,
)
from fastapi.testclient import TestClient

from services.knowledge.auth import AuthError, User
from services.knowledge.obo import TokenExchangeError
from services.limits import HourlyLimit
from services.ops_agent.agent import ERP_DOWN, OpsAnswer, ToolCall
from services.ops_agent.app import create_app
from services.ops_agent.settings import OpsSettings
from tests.unit.auth_fakes import AUTH, AcceptTestToken

QUESTION = "Which orders for Fosse Homes are late?"


class FakeErpTokens:
    def __init__(self, fail: bool = False) -> None:
        self.fail = fail

    async def token_for(self, user: User) -> str:
        if self.fail:
            raise TokenExchangeError("ClientAuthenticationError")
        return f"erp-token-for-{user.oid}"


class FakeAgent:
    def __init__(self, error: BaseException | None = None, wait: float = 0) -> None:
        self.error, self.wait = error, wait
        self.seen: list[tuple[str, str]] = []
        self.data: list[str] = []

    async def __call__(self, question: str, erp_token: str, workspace: str) -> OpsAnswer:
        self.seen.append((question, erp_token))
        self.data.append(workspace)
        await asyncio.sleep(self.wait)
        if self.error:
            raise self.error
        return OpsAnswer(
            text="2 orders are late.",
            prompt="ops-agent.system v2",
            tool_calls=[ToolCall("get_order", {"order_id": "SO-104471"})],
            input_tokens=1_000_000,
            output_tokens=0,
        )


@pytest.fixture(autouse=True)
def no_azure_settings(monkeypatch: pytest.MonkeyPatch) -> Iterator[None]:
    for name in ("OPS_AUTH_TENANT_ID", "OPS_AUTH_CLIENT_ID", "AZURE_CLIENT_ID"):
        monkeypatch.delenv(name, raising=False)
    yield


def client(agent: FakeAgent | None = None, **kw: Any) -> TestClient:
    settings = OpsSettings(**kw.pop("settings", {}))
    kw.setdefault("authenticator", AcceptTestToken())
    kw.setdefault("erp_tokens", FakeErpTokens())
    return TestClient(create_app(settings=settings, answer=agent or FakeAgent(), **kw))


def post(c: TestClient, question: str = QUESTION, headers: Any = AUTH) -> Any:
    return c.post("/ask", json={"question": question}, headers=headers)


def test_the_erp_sees_the_users_token_never_the_one_they_sent_us() -> None:
    agent = FakeAgent()
    with client(agent) as c:
        assert post(c).status_code == 200
    assert agent.seen == [(QUESTION, "erp-token-for-user-oid-1")]


def test_the_page_says_which_data_and_unknown_data_is_refused() -> None:
    agent = FakeAgent()
    with client(agent) as c:
        for name in ("trial", "demo"):
            assert post(c, headers=AUTH | {"X-Workspace": name}).status_code == 200
        assert post(c).status_code == 200  # nothing said: the Meridian data
        assert post(c, headers=AUTH | {"X-Workspace": "erp"}).status_code == 422
    assert agent.data == ["trial", "demo", "demo"]


def test_answer_shows_what_was_looked_up_and_the_cost() -> None:
    with client() as c:
        body = post(c).json()
    assert body["answer"] == "2 orders are late."
    assert body["looked_up"] == [{"tool": "get_order", "arguments": {"order_id": "SO-104471"}}]
    assert body["outcome"] == "ok"
    assert body["cost_usd"] == pytest.approx(0.484)


@pytest.mark.parametrize("headers", [{}, {"Authorization": "Bearer wrong"}])
def test_no_or_bad_token_is_401_and_the_agent_never_runs(headers: dict[str, str]) -> None:
    agent = FakeAgent()
    with client(agent) as c:
        r = post(c, headers=headers)
    assert r.status_code == 401 and r.headers["WWW-Authenticate"] == "Bearer"
    assert agent.seen == []


def test_token_without_the_permission_is_403() -> None:
    class NoScope:
        async def authenticate(self, token: str) -> User:
            raise AuthError(403, "Token lacks the Ops.Ask permission")

    with client(authenticator=NoScope()) as c:
        assert post(c).status_code == 403


def test_without_settings_it_refuses_instead_of_running_open() -> None:
    agent = FakeAgent()
    with TestClient(create_app(settings=OpsSettings(), answer=agent)) as c:
        assert post(c).status_code == 503
        assert c.get("/health").status_code == 200
    assert agent.seen == []


def test_failed_token_exchange_is_503_and_the_agent_never_runs() -> None:
    agent = FakeAgent()
    with client(agent, erp_tokens=FakeErpTokens(fail=True)) as c:
        assert post(c).status_code == 503
    assert agent.seen == []


@pytest.mark.parametrize(
    ("error", "status"),
    [
        (ChatClientException("quota"), 503),
        (ToolException("no connection"), 503),
        (ChatClientContentFilterException("filtered"), 400),
    ],
)
def test_failures_have_a_plain_answer_and_no_detail(error: Exception, status: int) -> None:
    with client(FakeAgent(error)) as c:
        r = post(c)
    assert r.status_code == status
    assert str(error) not in r.json()["detail"].split()


def test_erp_outage_is_503_and_says_the_order_may_still_exist() -> None:
    class Outage(FakeAgent):
        async def __call__(self, question: str, erp_token: str, workspace: str) -> OpsAnswer:
            return OpsAnswer(text=ERP_DOWN, prompt="p", outcome="erp_unavailable")

    with client(Outage()) as c:
        r = post(c)
    assert r.status_code == 503 and "doesn't mean" in r.json()["detail"]


def test_a_slow_answer_is_cut_off() -> None:
    with client(FakeAgent(wait=5), settings={"request_seconds": 0.05}) as c:
        assert post(c).status_code == 504


def test_question_length_is_limited() -> None:
    with client() as c:
        assert post(c, "").status_code == 422
        assert post(c, "x" * 2001).status_code == 422


def test_hourly_limit_stops_the_extra_question() -> None:
    agent = FakeAgent()
    with client(agent, settings={"questions_per_hour": 2}) as c:
        assert [post(c).status_code for _ in range(3)] == [200, 200, 429]
    assert len(agent.seen) == 2


def test_limit_is_per_person_and_frees_up_after_an_hour() -> None:
    now = [0.0]
    limit = HourlyLimit(1, clock=lambda: now[0])
    assert limit.allow("ann") and not limit.allow("ann")
    assert limit.allow("bob")
    now[0] = 3600
    assert limit.allow("ann")


def test_log_has_who_and_which_tool_but_not_the_content(caplog: pytest.LogCaptureFixture) -> None:
    with caplog.at_level(logging.INFO), client() as c:
        post(c)
    ours = " ".join(r.getMessage() for r in caplog.records if r.name == "ops_agent")
    assert "user=user-oid-1" in ours and "get_order" in ours
    for private in ("Fosse", "SO-104471", "2 orders", "erp-token", "test-user-token"):
        assert private not in ours
