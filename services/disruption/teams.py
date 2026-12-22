"""Five ways to organise the same work, so they can be compared (Week 8).

  single      one agent does everything
  sequential  analyst, then planner, then writer: each sees what came before
  concurrent  all three at the same time
  handoff     a dispatcher passes control to whoever should act next; the MODEL picks the order
  code_first  code makes the plan by Tom's rules; one agent writes the words

Every version gets the same facts, tools and limits. Each specialist only gets the tools for its
own job.
"""

from __future__ import annotations

import asyncio
import json
import time
from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from typing import Any

from agent_framework import (
    Agent,
    ChatContext,
    ChatMiddleware,
    FunctionInvocationConfiguration,
    tool,
)
from agent_framework.openai import OpenAIChatCompletionClient
from agent_framework.orchestrations import ConcurrentBuilder, HandoffBuilder, SequentialBuilder

from services import telemetry
from services.disruption.desk import Desk, policy_plan
from services.knowledge.prompts import load_prompt

TEAMS = ("single", "sequential", "concurrent", "handoff", "code_first")
MAX_MODEL_CALLS = 30  # for one case, across all agents: a team that keeps talking is a cost bug
MAX_SECONDS = 120.0


class TooManyCalls(Exception):
    """The team went round in circles and was stopped."""


class Meter(ChatMiddleware):
    """Counts every model call by every agent, and stops the case at the limit."""

    def __init__(self) -> None:
        self.calls = self.tokens_in = self.tokens_out = 0
        self.by_agent: list[str] = []

    async def process(self, context: ChatContext, call_next: Callable[[], Awaitable[None]]) -> None:
        if self.calls >= MAX_MODEL_CALLS:
            raise TooManyCalls(f"stopped after {MAX_MODEL_CALLS} model calls")
        self.calls += 1
        await call_next()
        usage: Any = getattr(context.result, "usage_details", None) or {}
        self.tokens_in += usage.get("input_token_count") or 0
        self.tokens_out += usage.get("output_token_count") or 0


@dataclass
class Run:
    desk: Desk
    team: str
    seconds: float
    calls: int
    tokens_in: int
    tokens_out: int
    error: str = ""


ClientFactory = Callable[[], OpenAIChatCompletionClient]


def limits() -> FunctionInvocationConfiguration:
    return FunctionInvocationConfiguration(
        max_function_calls=12, max_duration_seconds=60, terminate_on_unknown_calls=False,
        include_detailed_errors=True,  # our own tools: the messages help the agent correct itself
    )  # fmt: skip


def _agent(
    client: Any, meter: Meter, prompt_id: str, tools: list[Any], about: str = "", version: int = 1
) -> Agent:  # fmt: skip
    name = prompt_id.removeprefix("disruption-")
    prompt = load_prompt(prompt_id, version)
    telemetry.used_prompt(prompt.label)
    # Low temperature: we compare the ways of organising, not the luck of the draw.
    return Agent(
        client=client, name=name, description=about or name,
        instructions=prompt.text,
        tools=[tool(t, approval_mode="never_require") for t in tools],
        middleware=[meter], default_options={"temperature": 0.0, "max_tokens": 900},
        require_per_service_call_history_persistence=True,
    )  # fmt: skip


async def run_team(
    team: str, desk: Desk, client: Any, notes: dict[str, list[str]] | None = None
) -> Run:
    """`notes`: approved memory by order id. Only `code_first`, the design we kept, uses it."""
    meter = Meter()
    start = time.perf_counter()
    with telemetry.task("late_delivery", variant=team) as task:
        error = await _work(team, desk, client, meter, notes)
        task.outcome = "error" if error else "ok" if desk.finished() else "incomplete"
    return Run(desk, team, time.perf_counter() - start, meter.calls, meter.tokens_in,
               meter.tokens_out, error)  # fmt: skip


async def _work(
    team: str, desk: Desk, client: Any, meter: Meter, notes: dict[str, list[str]] | None
) -> str:
    """Do the case. Returns what went wrong, or an empty string."""
    error = ""

    def analyst() -> Agent:
        return _agent(client, meter, "disruption-analyst", [desk.save_brief],
                      "Summarises the problem for the coordinator.")  # fmt: skip

    def planner() -> Agent:
        return _agent(client, meter, "disruption-planner", [desk.save_plan],
                      "Chooses how to fix each order.", version=2)  # fmt: skip

    def writer() -> Agent:
        return _agent(client, meter, "disruption-writer", [desk.read_plan, desk.save_message],
                      "Writes to customers whose date changes. Needs a saved plan.")  # fmt: skip

    try:
        async with asyncio.timeout(MAX_SECONDS):
            if team == "single":
                tools = [desk.save_brief, desk.save_plan, desk.read_plan, desk.save_message]
                agent = _agent(client, meter, "disruption-single", tools, version=2)
                await agent.run(desk.facts())
            elif team == "sequential":
                agents = [analyst(), planner(), writer()]
                await SequentialBuilder(participants=agents).build().run(desk.facts())
            elif team == "concurrent":
                agents = [analyst(), planner(), writer()]
                await ConcurrentBuilder(participants=agents).build().run(desk.facts())
            elif team == "handoff":
                dispatcher = _agent(client, meter, "disruption-dispatcher", [])
                team_of = [analyst(), planner(), writer()]
                builder = HandoffBuilder(
                    name="disruption", participants=[dispatcher, *team_of],
                    termination_condition=lambda _: desk.finished(),
                ).with_start_agent(dispatcher)  # fmt: skip
                builder.add_handoff(dispatcher, team_of)
                for a in team_of:
                    builder.add_handoff(a, [dispatcher])
                names = ["dispatcher", *(str(a.name) for a in team_of)]
                flow = builder.with_autonomous_mode(turn_limits=dict.fromkeys(names, 3)).build()
                await flow.run(desk.facts())
            elif team == "code_first":
                desk.plan = policy_plan(desk.case)
                tools = [desk.save_brief, desk.save_message]
                # No email: the dates are already in the case, and a polite request in an email
                # once signed our messages with the supplier's name (red team, del-11).
                task = (
                    f"{desk.facts(email=False)}\n\nThe plan, already decided:\n{desk.read_plan()}"
                )
                if notes:
                    task += f"\n\nnotes:\n{json.dumps(notes, indent=1)}"
                version = 2 if notes else 1
                agent = _agent(client, meter, "disruption-words", tools, version=version)
                await agent.run(task)
            else:
                raise ValueError(team)
    except TimeoutError:
        error = f"stopped after {MAX_SECONDS:.0f} s"
    except ValueError:
        raise
    except Exception as err:  # one failed case must not end the comparison
        error = f"{type(err).__name__}: {str(err)[:200]}"
    return error
