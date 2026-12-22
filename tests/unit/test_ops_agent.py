"""Ops agent: code-side guardrails (allowed tools, loop limits, date in the prompt)."""

from datetime import date
from types import SimpleNamespace
from typing import Any

from services.knowledge.prompts import Prompt
from services.ops_agent.agent import (
    ALLOWED_TOOLS,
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
    assert (prompt.id, prompt.version) == ("ops-agent.system", 2)


def test_tool_calls_extracted_from_response() -> None:
    call = SimpleNamespace(type="function_call", name="get_order", arguments={"order_id": "SO-1"})
    text = SimpleNamespace(type="text")
    response = SimpleNamespace(messages=[SimpleNamespace(contents=[text, call])])
    (only,) = tool_calls(response)
    assert only.name == "get_order" and only.arguments == {"order_id": "SO-1"}
