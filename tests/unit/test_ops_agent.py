"""Ops agent: code-side guardrails (allowed tools, loop limits, date in the prompt)."""

import asyncio
from datetime import date
from types import SimpleNamespace
from typing import Any

import pytest

from services.erp_mcp.messages import ERP_UNAVAILABLE
from services.knowledge.prompts import Prompt
from services.ops_agent.agent import (
    ALLOWED_TOOLS,
    ERP_DOWN,
    ask,
    bearer_headers,
    build_agent,
    instructions,
    tool_calls,
)
from services.ops_agent.settings import OpsSettings


async def _model_token() -> str:
    return "not-a-real-token"


def _build() -> tuple[Any, Any, Any]:
    return build_agent(OpsSettings(), _model_token, lambda: "t", today=date(2026, 12, 15))


def test_today_filled_into_instructions() -> None:
    p = Prompt(id="x", version=1, model="m", text="Today is {today}.")
    assert instructions(p, date(2026, 12, 15)) == "Today is 2026-12-15."


def test_only_the_four_erp_tools_are_allowed() -> None:
    _, erp, _ = _build()
    assert (
        set(erp.allowed_tools)
        == set(ALLOWED_TOOLS)
        == {
            "get_order",
            "list_at_risk_orders",
            "get_delivery_performance",
            "query_erp",
        }
    )


def test_loop_limits_set_and_unknown_tools_stop_the_run() -> None:
    agent, _, _ = _build()
    cfg = agent.client.function_invocation_configuration
    assert cfg["max_function_calls"] == 6
    assert cfg["max_duration_seconds"] == 60
    assert cfg["terminate_on_unknown_calls"] is True
    assert cfg["include_detailed_errors"] is False


def test_user_token_fetched_per_request_and_sent_as_bearer() -> None:
    tokens = iter(["first", "second"])
    provide = bearer_headers(lambda: next(tokens))
    assert provide({}) == {"Authorization": "Bearer first"}
    assert provide({}) == {"Authorization": "Bearer second"}  # refreshed, not captured once


def test_prompt_version_loaded() -> None:
    _, _, prompt = _build()
    assert (prompt.id, prompt.version) == ("ops-agent.system", 3)


def test_tool_calls_extracted_from_response() -> None:
    call = SimpleNamespace(type="function_call", name="get_order", arguments={"order_id": "SO-1"})
    text = SimpleNamespace(type="text")
    response = SimpleNamespace(messages=[SimpleNamespace(contents=[text, call])])
    (only,) = tool_calls(response)
    assert only.name == "get_order" and only.arguments == {"order_id": "SO-1"}


class Lookups:
    """An agent whose lookups ended as given, one inner list per round. The model guessed anyway."""

    def __init__(self, *rounds: list[str | None]) -> None:
        self.rounds = rounds

    async def run(self, question: str) -> Any:
        messages = []
        for errors in self.rounds:
            call = SimpleNamespace(type="function_call", name="get_order", arguments={})
            messages.append(SimpleNamespace(contents=[call for _ in errors]))
            results = [SimpleNamespace(type="function_result", exception=e) for e in errors]
            messages.append(SimpleNamespace(contents=results))
        messages.append(SimpleNamespace(contents=[SimpleNamespace(type="text")]))
        return SimpleNamespace(messages=messages, text="I couldn't find that order.")


def outcome(*rounds: list[str | None]) -> str:
    agent: Any = Lookups(*rounds)
    answer = asyncio.run(ask(agent, Prompt(id="x", version=1, model="m", text=""), "q"))
    assert (answer.text == ERP_DOWN) == (answer.outcome == "erp_unavailable")
    return answer.outcome


@pytest.mark.parametrize(
    "error",
    [
        ERP_UNAVAILABLE,
        "Failed to call tool 'get_order' after retries.",
        "Request 'tools/call' timed out",
    ],
)
def test_an_outage_is_never_reported_as_not_found(error: str) -> None:
    assert outcome([error]) == "erp_unavailable"
    assert outcome([None], [error]) == "erp_unavailable"  # the last thing it tried broke
    assert outcome([error, None]) == "erp_unavailable"  # two orders asked for, one lookup broke


def test_an_agent_that_corrects_its_own_query_keeps_its_answer() -> None:
    assert outcome([ERP_UNAVAILABLE], [None]) == "ok"


@pytest.mark.parametrize("error", [None, "end_date must be on or before today."])
def test_a_refused_or_normal_lookup_keeps_the_models_answer(error: str | None) -> None:
    assert outcome([error]) == "ok"
