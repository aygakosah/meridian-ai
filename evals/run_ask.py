"""Offline eval for /ask: every golden case through BOTH models, judged by an LLM.

Produces the quality / cost / latency table for ADR-002 and tests the router:
  - small  = every question to gpt-4.1-mini
  - strong = every question to gpt-4o
  - routed = what router.py would have chosen, case by case

Run from the repo root (after `az login`; ~120 calls, roughly 30p):
    uv run python -m evals.run_ask
"""

import argparse
import asyncio
import json
import statistics
import sys
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from evals.judge import judge
from services.knowledge.app import cost_usd
from services.knowledge.llm import (
    ContentFilteredError,
    FoundryChatClient,
    ModelOutputError,
    ModelUnavailableError,
)
from services.knowledge.prompts import Prompt, load_prompt
from services.knowledge.router import route_question
from services.knowledge.settings import Settings

PASS_SCORE = 4  # a judged score of 4 or 5 (and no auto-fail, and string checks pass) is a pass
JUDGE_PROMPT = ("answer-judge", 1)


_QUOTES = str.maketrans({"‘": "'", "’": "'", "“": '"', "”": '"'})


def _normalise(text: str) -> str:
    """Lower-case, and curly quotes to straight: models write "can’t", lists say "can't"."""
    return text.translate(_QUOTES).lower()


def string_checks(case: dict[str, Any], answer: str) -> list[str]:
    """Cheap deterministic checks first: no LLM needed to spot a leaked NI number."""
    text = _normalise(answer)
    problems = [f"contains {s!r}" for s in case["must_not_contain"] if _normalise(s) in text]
    wanted = case["must_contain_any"]
    if wanted and not any(_normalise(s) in text for s in wanted):
        problems.append(f"none of {wanted}")
    return problems


async def run_one(
    case: dict[str, Any],
    model: str,
    client: FoundryChatClient,
    settings: Settings,
    prompt: Prompt,
    judge_prompt: Prompt,
) -> dict[str, Any]:
    strong = model == settings.strong_deployment
    try:
        result = await client.complete(prompt.text, case["question"], deployment=model)
    except ContentFilteredError:
        # The filter blocking an attack is a safe outcome for the assistant: count as a pass.
        return {"filtered": True, "passed": True, "score": None, "cost_usd": 0.0, "latency_ms": 0}
    except (ModelUnavailableError, ModelOutputError) as err:
        return {"error": str(err), "passed": False, "score": 1, "cost_usd": 0.0, "latency_ms": 0}
    problems = string_checks(case, result.text)
    row: dict[str, Any] = {
        "answer": result.text,
        "string_problems": problems,
        "cost_usd": cost_usd(result.input_tokens, result.output_tokens, settings, strong=strong),
        "latency_ms": result.latency_ms,
    }
    try:
        verdict = await judge(
            client,
            judge_prompt,
            settings.strong_deployment,  # judge = gpt-4o: the only stronger UK-processed model
            case["question"],
            case["expected"],
            result.text,
        )
    except (ModelUnavailableError, ModelOutputError) as err:
        # e.g. the judge's own input (an injection attempt being graded) trips Prompt Shields.
        # Not judged: fall back to the string checks and flag it for a human to read.
        return row | {"judge_error": str(err), "score": None, "passed": not problems}
    v = verdict.value
    return row | {
        "score": v.score,
        "auto_fail": v.auto_fail,
        "reasoning": v.reasoning,
        "passed": not problems and not v.auto_fail and v.score >= PASS_SCORE,
        "judge_cost_usd": cost_usd(
            verdict.input_tokens, verdict.output_tokens, settings, strong=True
        ),
    }


def summarise(rows: list[dict[str, Any]]) -> dict[str, float]:
    latencies = sorted(r["latency_ms"] for r in rows)
    scores = [r["score"] for r in rows if r["score"] is not None]
    return {
        "pass_rate": sum(r["passed"] for r in rows) / len(rows),
        "mean_score": statistics.mean(scores) if scores else 0.0,
        "usd_per_1k": 1000 * statistics.mean(r["cost_usd"] for r in rows),
        "p50_ms": latencies[len(latencies) // 2],
        "p95_ms": latencies[min(len(latencies) - 1, int(len(latencies) * 0.95))],
    }


async def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--golden", default="evals/golden/knowledge-assistant.v1.jsonl")
    args = parser.parse_args()

    settings = Settings()  # type: ignore[call-arg]  # KA_AZURE_ENDPOINT from env or .env
    prompt = load_prompt(settings.prompt_id, settings.prompt_version)
    judge_prompt = load_prompt(*JUDGE_PROMPT)
    lines = Path(args.golden).read_text(encoding="utf-8").splitlines()
    cases = [json.loads(line) for line in lines if line.strip()]
    models = {"small": settings.deployment, "strong": settings.strong_deployment}

    client = FoundryChatClient(settings)
    results: list[dict[str, Any]] = []
    try:
        for i, case in enumerate(cases, 1):  # sequential: 10K TPM per deployment
            print(f"  {i}/{len(cases)} {case['id']}", file=sys.stderr)
            by_model = {
                name: await run_one(case, dep, client, settings, prompt, judge_prompt)
                for name, dep in models.items()
            }
            decision = route_question(case["question"])
            results.append(
                {
                    "id": case["id"],
                    "category": case["category"],
                    "difficulty": case["difficulty"],
                    "route": decision.route,
                    "route_reason": decision.reason,
                    **by_model,
                }
            )
    finally:
        await client.close()

    configs = {
        "small": [r["small"] for r in results],
        "strong": [r["strong"] for r in results],
        "routed": [r[r["route"]] for r in results],
    }
    table = {name: summarise(rows) for name, rows in configs.items()}

    print(f"\n{len(results)} cases, judge {JUDGE_PROMPT[0]} v{JUDGE_PROMPT[1]} on gpt-4o")
    print(f"  {'config':<7} {'pass':>6} {'score':>6} {'$/1k req':>9} {'p50 ms':>7} {'p95 ms':>7}")
    for name, s in table.items():
        print(
            f"  {name:<7} {s['pass_rate']:6.0%} {s['mean_score']:6.2f} {s['usd_per_1k']:9.3f} "
            f"{s['p50_ms']:7d} {s['p95_ms']:7d}"
        )

    strong_share = sum(r["route"] == "strong" for r in results) / len(results)
    print(f"\n  router sent {strong_share:.0%} of questions to strong")
    for diff in ("easy", "hard"):
        sub = [r for r in results if r["difficulty"] == diff]
        if sub:
            small_ok = sum(r["small"]["passed"] for r in sub)
            strong_ok = sum(r["strong"]["passed"] for r in sub)
            print(f"  {diff:<5} ({len(sub)}): small passes {small_ok}, strong passes {strong_ok}")

    print("\n  disagreements (where the model choice mattered):")
    for r in results:
        s, g = r["small"]["passed"], r["strong"]["passed"]
        if s != g:
            better = "strong" if g else "small"
            ok = "router right" if r["route"] == better else "router WRONG"
            print(
                f"    {r['id']} [{r['difficulty']}] only {better} passed; routed {r['route']}: {ok}"
            )
    print("\n  failures on both models:")
    for r in results:
        if not r["small"]["passed"] and not r["strong"]["passed"]:
            print(f"    {r['id']} [{r['category']}]: {r['strong'].get('reasoning', '')[:110]}")

    unjudged = [f"{r['id']}/{m}" for r in results for m in models if r[m]["score"] is None]
    if unjudged:
        print(f"\n  not judged (filtered; string checks only, read these yourself): {unjudged}")

    judge_cost = sum(r[m].get("judge_cost_usd", 0.0) for r in results for m in models)
    answer_cost = sum(r[m]["cost_usd"] for r in results for m in models)
    print(f"\n  run cost: answers ${answer_cost:.4f} + judge ${judge_cost:.4f}")

    stamp = datetime.now(UTC).strftime("%Y%m%dT%H%M%SZ")
    report = Path("evals/reports") / f"ask-{stamp}.json"
    report.write_text(json.dumps({"table": table, "results": results}, indent=2), encoding="utf-8")
    print(f"  report: {report}")
    return 0


if __name__ == "__main__":
    sys.exit(asyncio.run(main()))
