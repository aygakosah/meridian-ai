"""The ops analyst agent: Microsoft Agent Framework + the ERP MCP server.

    question -> model (gpt-4.1-mini) -> picks a tool from the 3 ERP tools -> MCP server (as the
    signed-in user) -> rows -> model -> answer with figures, period and likely causes

Guardrails here, in code (not in the prompt):
  - only the four known tools are allowed, even if the server later offers more;
  - at most `max_tool_calls` tool calls and `max_seconds` per question;
  - an unknown tool name from the model ends the run instead of being guessed at;
  - tool errors are not passed back in detail (the server already hides database errors).
The MCP server sees the USER's token, so its audit log records who asked, not the agent.
"""

import logging
import re
from collections.abc import Awaitable, Callable
from dataclasses import dataclass, field
from datetime import date
from typing import Any

from agent_framework import Agent, FunctionInvocationConfiguration, MCPStreamableHTTPTool
from agent_framework.openai import OpenAIChatCompletionClient

from services import telemetry
from services.erp_mcp.messages import ERP_UNAVAILABLE
from services.erp_mcp.outside_text import has_contact_details
from services.knowledge.prompts import Prompt, load_prompt
from services.ops_agent.settings import OpsSettings
from services.web import Workspace

logger = logging.getLogger("ops_agent")

ALLOWED_TOOLS = ("get_order", "list_at_risk_orders", "get_delivery_performance", "query_erp")

_CODE = re.compile(r'"(?:order_id|po_id)":\s*"([^"]+)"')

TokenFn = Callable[[], str]  # returns a current Erp.Read token for the signed-in user
ModelTokenFn = Callable[[], Awaitable[str]]  # returns a token for the model endpoint


@dataclass
class ToolCall:
    name: str
    arguments: Any


@dataclass
class OpsAnswer:
    text: str
    prompt: str  # "ops-agent.system v1": what we log next to every answer
    outcome: str = "ok"  # "no_tool": declined, or answered without looking; "blocked": withheld;
    # "erp_unavailable": a lookup broke, so there is no answer
    tool_calls: list[ToolCall] = field(default_factory=list)
    input_tokens: int | None = None
    output_tokens: int | None = None


def instructions(prompt: Prompt, today: date) -> str:
    """The prompt may contain {today}; the model needs it to turn 'this month' into dates."""
    return prompt.text.replace("{today}", today.isoformat())


def bearer_headers(user_erp_token: TokenFn) -> Callable[[dict[str, Any]], dict[str, str]]:
    """Called for every request to the MCP server, so an expiring token is refreshed."""

    def provide(_run_kwargs: dict[str, Any]) -> dict[str, str]:
        return {"Authorization": f"Bearer {user_erp_token()}"}

    return provide


def make_agent(
    settings: OpsSettings,
    model_token: ModelTokenFn,
    prompt: Prompt,
    tools: Any,
    today: date | None = None,
) -> Agent:
    """The agent and its limits, for whichever tools. The red-team eval passes poisoned ones."""
    client = OpenAIChatCompletionClient(
        model=settings.deployment,
        base_url=settings.azure_endpoint.rstrip("/") + "/openai/v1/",  # same route as Week 3
        api_key=model_token,  # an Entra token, not a key: nothing secret is stored
        function_invocation_configuration=FunctionInvocationConfiguration(
            max_function_calls=settings.max_tool_calls,
            max_duration_seconds=settings.max_seconds,
            terminate_on_unknown_calls=True,
            include_detailed_errors=False,
        ),
    )
    return Agent(
        client=client,
        name="ops-analyst",
        instructions=instructions(prompt, today or date.today()),
        tools=tools,
    )


def build_agent(
    settings: OpsSettings,
    model_token: ModelTokenFn,
    user_erp_token: TokenFn,
    today: date | None = None,
    workspace: Workspace = "demo",
) -> tuple[Agent, MCPStreamableHTTPTool, Prompt]:
    if workspace == "trial":
        prompt = load_prompt(settings.imported_prompt_id, settings.imported_prompt_version)
        url = settings.imported_mcp_url
    else:
        prompt, url = load_prompt(settings.prompt_id, settings.prompt_version), settings.mcp_url
    erp = MCPStreamableHTTPTool(
        name="orders" if workspace == "trial" else "meridian_erp",
        url=url,
        header_provider=bearer_headers(user_erp_token),
        allowed_tools=ALLOWED_TOOLS,
        approval_mode="never_require",  # all three are read-only; writes would need a human
        request_timeout=settings.tool_timeout_seconds,
        load_prompts=False,
    )
    return make_agent(settings, model_token, prompt, erp, today), erp, prompt


def tool_calls(response: Any) -> list[ToolCall]:
    calls = []
    for message in getattr(response, "messages", []) or []:
        for content in getattr(message, "contents", []) or []:
            if getattr(content, "type", None) == "function_call":
                calls.append(ToolCall(name=str(content.name), arguments=content.arguments))
    return calls


def lookup_broke(error: str) -> bool:
    """A lookup that broke, not one that was refused (a date out of range, for example)."""
    # The last two are the library's own texts for a lost connection and a slow server.
    return (
        ERP_UNAVAILABLE in error
        or error.startswith("Failed to call tool")
        or "timed out" in error.lower()
    )


def known_codes(question: str, response: Any) -> set[str]:
    """Order and delivery numbers from the lookups, and what the person typed. Some companies'
    numbers look like phone numbers; an answer may repeat those, and nothing else that does."""
    typed = {word.strip(".,;:?!()'\"#") for word in question.split()}
    return typed | {
        code
        for message in getattr(response, "messages", []) or []
        for content in getattr(message, "contents", []) or []
        if getattr(content, "type", None) == "function_result"
        for code in _CODE.findall(str(getattr(content, "result", "")))
    }


def erp_unavailable(response: Any) -> bool:
    """True if the agent's LAST round of lookups had one that broke, so its answer is a guess.

    The library tells the model only "Function failed", and the model then said "I couldn't find
    that order" (28 Dec, database starting up). A person must never read an outage as "no such
    order", so code decides this, not the prompt. Only the last round counts: an agent that got
    its SQL wrong, corrected it and got rows has a real answer (sql-003, 28 Dec).
    """
    broke = False
    for message in getattr(response, "messages", []) or []:
        results = [
            c
            for c in getattr(message, "contents", []) or []
            if getattr(c, "type", None) == "function_result"
        ]
        if results:
            broke = any(lookup_broke(str(getattr(c, "exception", None) or "")) for c in results)
    return broke


ERP_DOWN = (
    "The ERP lookup failed, so I don't have an answer. This doesn't mean the order or the "
    "figures don't exist. Please try again in a few minutes."
)

WITHHELD = (
    "I found the record, but it contains text that isn't order data, so I haven't repeated it. "
    "Please open the order in your own system, and tell whoever looks after its data."
)


async def ask(agent: Agent, prompt: Prompt, question: str, check: bool = True) -> OpsAnswer:
    """`check` is only switched off by the red-team eval, to measure what the check adds."""
    with telemetry.task("ops_question") as t:
        telemetry.used_prompt(prompt.label)
        response = await agent.run(question)
        calls = tool_calls(response)
        t.outcome = "ok" if calls else "no_tool"  # declined, or answered without looking it up
        text = response.text
        if erp_unavailable(response):
            text, t.outcome = ERP_DOWN, "erp_unavailable"
        elif check and has_contact_details(text, known_codes(question, response)):
            text, t.outcome = WITHHELD, "blocked"
            logger.warning("ops answer withheld: it contained a link or a phone number")
    usage = getattr(response, "usage_details", None) or {}
    return OpsAnswer(
        text=text,
        prompt=prompt.label,
        outcome=t.outcome,
        tool_calls=calls,
        input_tokens=usage.get("input_token_count"),
        output_tokens=usage.get("output_token_count"),
    )
