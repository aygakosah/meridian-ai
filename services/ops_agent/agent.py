"""The ops analyst agent: Microsoft Agent Framework + the ERP MCP server.

    question -> model (gpt-4.1-mini) -> picks a tool from the 3 ERP tools -> MCP server (as the
    signed-in user) -> rows -> model -> answer with figures, period and likely causes

Guardrails here, in code (the prompt is the learner's):
  - only the four known tools are allowed, even if the server later offers more;
  - at most `max_tool_calls` tool calls and `max_seconds` per question;
  - an unknown tool name from the model ends the run instead of being guessed at;
  - tool errors are not passed back in detail (the server already hides database errors).
The MCP server sees the USER's token, so its audit log records who asked, not the agent.
"""

from collections.abc import Awaitable, Callable
from dataclasses import dataclass, field
from datetime import date
from typing import Any

from agent_framework import Agent, FunctionInvocationConfiguration, MCPStreamableHTTPTool
from agent_framework.openai import OpenAIChatCompletionClient

from services.knowledge.prompts import Prompt, load_prompt
from services.ops_agent.settings import OpsSettings

ALLOWED_TOOLS = ("get_order", "list_at_risk_orders", "get_delivery_performance", "query_erp")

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


def build_agent(
    settings: OpsSettings,
    model_token: ModelTokenFn,
    user_erp_token: TokenFn,
    today: date | None = None,
) -> tuple[Agent, MCPStreamableHTTPTool, Prompt]:
    prompt = load_prompt(settings.prompt_id, settings.prompt_version)
    erp = MCPStreamableHTTPTool(
        name="meridian_erp",
        url=settings.mcp_url,
        header_provider=bearer_headers(user_erp_token),
        allowed_tools=ALLOWED_TOOLS,
        approval_mode="never_require",  # all three are read-only; writes would need a human
        request_timeout=settings.tool_timeout_seconds,
        load_prompts=False,
    )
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
    agent = Agent(
        client=client,
        name="ops-analyst",
        instructions=instructions(prompt, today or date.today()),
        tools=erp,
    )
    return agent, erp, prompt


def tool_calls(response: Any) -> list[ToolCall]:
    calls = []
    for message in getattr(response, "messages", []) or []:
        for content in getattr(message, "contents", []) or []:
            if getattr(content, "type", None) == "function_call":
                calls.append(ToolCall(name=str(content.name), arguments=content.arguments))
    return calls


async def ask(agent: Agent, prompt: Prompt, question: str) -> OpsAnswer:
    response = await agent.run(question)
    usage = getattr(response, "usage_details", None) or {}
    return OpsAnswer(
        text=response.text,
        prompt=f"{prompt.id} v{prompt.version}",
        tool_calls=tool_calls(response),
        input_tokens=usage.get("input_token_count"),
        output_tokens=usage.get("output_token_count"),
    )
