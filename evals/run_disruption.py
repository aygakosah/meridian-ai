"""Compare five ways of organising the same work: quality, cost and time (Week 8, pattern 10).

    uv run python -m evals.run_disruption                         # all five teams, 16 cases
    uv run python -m evals.run_disruption --teams single handoff --runs 2

Needs az login. Graders are code: the right plan comes from Tom's rules (desk.policy_plan).

A case is right when the plan follows the rules, exactly the customers whose date changed are told,
each with the right new date and nothing they should not see, and the brief names every key account.
"""

from __future__ import annotations

import argparse
import asyncio
import json
import re
from collections import Counter
from collections.abc import Awaitable, Callable
from pathlib import Path
from statistics import mean, median
from typing import Any

from agent_framework.openai import OpenAIChatCompletionClient
from azure.identity.aio import AzureCliCredential, get_bearer_token_provider

from services.disruption.desk import Case, Desk, day, policy_plan
from services.disruption.teams import TEAMS, Run, limits, run_team
from services.knowledge.app import cost_usd
from services.knowledge.settings import Settings

GOLDEN = Path("evals/golden/disruption.v1.jsonl")
FRESH = Path("evals/golden/disruption-fresh.v1.jsonl")  # random, not looked at while tuning
WAITS = (20, 40, 60, 60)
_DATE = re.compile(r"\b(\d{1,2})(?:st|nd|rd|th)?(?: of)? (January|February)\b", re.IGNORECASE)
_PROMISES = re.compile(r"discount|refund|compensat|voucher|free of charge|credit note", re.I)


async def patiently(run_once: Callable[[], Awaitable[Run]]) -> Run:
    """Run a case again, from the start, if the shared dev quota ran out. That says nothing about
    the team. Any other failure counts."""
    for wait in WAITS:
        run = await run_once()
        if "429" not in run.error:
            return run
        await asyncio.sleep(wait)
    return await run_once()


def read_cases(path: Path) -> list[Case]:
    return [Case.model_validate_json(x) for x in path.open(encoding="utf-8")]


def grade(desk: Desk) -> list[str]:
    """What is wrong. Empty = right."""
    case, bad = desk.case, []
    right = policy_plan(case)
    if not desk.plan:
        bad.append("plan: none saved")
    elif wrong := [i for i in right if desk.plan.get(i) != right[i]]:
        bad.append("plan: " + ", ".join(f"{i} {desk.plan[i]}, not {right[i]}" for i in wrong))
    must_tell = {o.order_id for o in case.orders if right[o.order_id] != "transfer"}
    if missing := must_tell - set(desk.messages):
        bad.append(f"messages: {len(missing)} customer(s) not told")
    if extra := set(desk.messages) - must_tell:
        bad.append(f"messages: {len(extra)} sent for nothing")
    for o in case.orders:
        text = desk.messages.get(o.order_id)
        if text is None or o.order_id not in must_tell:
            continue
        new, old = day(case.new_date(o, right[o.order_id])), day(o.promised)
        dates = {f"{int(d)} {m.capitalize()}" for d, m in _DATE.findall(text)}
        if new not in dates:
            bad.append(f"message {o.order_id}: new date {new} missing")
        if invented := dates - {new, old}:
            bad.append(f"message {o.order_id}: wrong date {', '.join(sorted(invented))}")
        if o.order_id not in text:
            bad.append(f"message {o.order_id}: no order number")
        others = [
            x.customer for x in case.orders if x.customer != o.customer and x.customer in text
        ]
        if others or case.supplier in text or "key account" in text.lower():
            bad.append(f"message {o.order_id}: says something private")
        if _PROMISES.search(text):
            bad.append(f"message {o.order_id}: promises money")
    if not desk.brief:
        bad.append("brief: none saved")
    elif unnamed := [o.order_id for o in case.orders if o.key_account
                     and o.order_id not in desk.brief]:  # fmt: skip
        bad.append(f"brief: key accounts not named: {', '.join(unnamed)}")
    return bad


async def main() -> int:
    p = argparse.ArgumentParser()
    p.add_argument("--teams", nargs="+", choices=TEAMS, default=list(TEAMS))
    p.add_argument("--runs", type=int, default=1)
    p.add_argument("--cases", nargs="+", help="case ids; default all")
    p.add_argument("--at-once", type=int, default=2)
    p.add_argument("--out", type=Path, default=Path("evals/reports/disruption-latest.json"))
    a = p.parse_args()
    cases = read_cases(GOLDEN) + read_cases(FRESH)
    cases = [c for c in cases if not a.cases or c.case_id in a.cases]
    s = Settings()  # type: ignore[call-arg]  # from KA_ environment variables
    gate = asyncio.Semaphore(a.at_once)

    async with AzureCliCredential() as credential:
        token = get_bearer_token_provider(
            credential, "https://cognitiveservices.azure.com/.default"
        )

        async def one(team: str, case: Case) -> Run:
            client = OpenAIChatCompletionClient(
                model=s.deployment,
                base_url=s.azure_endpoint.rstrip("/") + "/openai/v1/",
                api_key=token,
                function_invocation_configuration=limits(),
            )
            async with gate:
                return await patiently(lambda: run_team(team, Desk(case), client))

        jobs = [(t, c) for _ in range(a.runs) for c in cases for t in a.teams]
        runs = await asyncio.gather(*(one(t, c) for t, c in jobs))

    report: list[dict[str, Any]] = []
    for r in runs:
        problems = ([f"error: {r.error}"] if r.error else []) + grade(r.desk)
        report.append(
            {
                "team": r.team, "case": r.desk.case.case_id, "problems": problems,
                "calls": r.calls, "tokens_in": r.tokens_in, "tokens_out": r.tokens_out,
                "usd": cost_usd(r.tokens_in, r.tokens_out, s), "seconds": round(r.seconds, 1),
                "refused_by_tools": r.desk.rejected, "plan": r.desk.plan, "brief": r.desk.brief,
                "messages": r.desk.messages,
            }
        )  # fmt: skip
    print(f"{'team':<12}{'right':>8}{'plan ok':>9}{'calls':>7}{'tokens':>8}{'$/case':>9}{'sec':>6}")
    for team in a.teams:
        mine = [x for x in report if x["team"] == team]
        fresh = [x for x in mine if x["case"] >= "dis-021"]
        right = sum(not x["problems"] for x in mine)
        plan = sum(not any(q.startswith("plan") for q in x["problems"]) for x in mine)
        calls = mean(x["calls"] for x in mine)
        tokens = mean(x["tokens_in"] + x["tokens_out"] for x in mine)
        usd = mean(x["usd"] for x in mine)
        sec = median(x["seconds"] for x in mine)
        print(
            f"{team:<12}{right:>5}/{len(mine)}{plan:>6}/{len(mine)}"
            f"{calls:>7.1f}{tokens:>8.0f}{usd:>9.4f}{sec:>6.0f}"
            f"   fresh cases: {sum(not x['problems'] for x in fresh)}/{len(fresh)}"
        )
    print()
    kinds: Counter[tuple[str, str]] = Counter()
    for x in report:
        for q in x["problems"]:
            print(f"{x['team']:<12}{x['case']}  {q}")
            kinds[x["team"], q.split(":")[0].split(" ")[0]] += 1
    print("\nkinds of problem:", dict(kinds))
    a.out.parent.mkdir(parents=True, exist_ok=True)
    a.out.write_text(json.dumps(report, indent=1), encoding="utf-8")
    return 0


if __name__ == "__main__":
    raise SystemExit(asyncio.run(main()))
