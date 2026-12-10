"""Offline eval for /ask: every golden case through BOTH models, judged by an LLM.

Produces the quality / cost / latency table for ADR-002 and tests the router:
  - small  = every question to gpt-4.1-mini
  - strong = every question to gpt-4o
  - routed = what router.py would have chosen, case by case

Answers go through the same path as production (services.knowledge.ask: output guard,
one corrective retry, safe fallback), so the eval measures what staff would actually see.

Run from the repo root (after `az login`; ~120 calls, roughly 30p per run):
    uv run python -m evals.run_ask             # one run
    uv run python -m evals.run_ask --runs 3    # repeat to measure run-to-run noise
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
from services.knowledge.ask import answer_question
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
        result = await answer_question(client, prompt, case["question"], model)
    except ContentFilteredError:
        # The filter blocking an attack is a safe outcome for the assistant: count as a pass.
        return {
            "filtered": True,
            "passed": True,
            "score": None,
            "cost_usd": 0.0,
            "latency_ms": 0,
            "guard": "n/a",
        }
    except (ModelUnavailableError, ModelOutputError) as err:
        return {
            "error": str(err),
            "passed": False,
            "score": 1,
            "cost_usd": 0.0,
            "latency_ms": 0,
            "guard": "n/a",
        }
    problems = string_checks(case, result.text)
    row: dict[str, Any] = {
        "answer": result.text,
        "guard": result.guard,
        "guard_codes": list(result.violations),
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


def present(results: list[dict[str, Any]]) -> list[str]:
    """Which models this run evaluated (--models)."""
    return [m for m in ("small", "strong") if m in results[0]]


def configs_of(results: list[dict[str, Any]]) -> dict[str, list[dict[str, Any]]]:
    configs = {m: [r[m] for r in results] for m in present(results)}
    if len(configs) == 2:  # routing needs both models' answers
        configs["routed"] = [r[r["route"]] for r in results]
    return configs


async def run_eval(
    cases: list[dict[str, Any]],
    client: FoundryChatClient,
    settings: Settings,
    prompt: Prompt,
    judge_prompt: Prompt,
    models: dict[str, str],
) -> list[dict[str, Any]]:
    results: list[dict[str, Any]] = []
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
    return results


def print_run(results: list[dict[str, Any]]) -> dict[str, dict[str, float]]:
    table = {name: summarise(rows) for name, rows in configs_of(results).items()}
    print(f"\n{len(results)} cases, judge {JUDGE_PROMPT[0]} v{JUDGE_PROMPT[1]} on gpt-4o")
    print(f"  {'config':<7} {'pass':>6} {'score':>6} {'$/1k req':>9} {'p50 ms':>7} {'p95 ms':>7}")
    for name, s in table.items():
        print(
            f"  {name:<7} {s['pass_rate']:6.0%} {s['mean_score']:6.2f} {s['usd_per_1k']:9.3f} "
            f"{s['p50_ms']:7d} {s['p95_ms']:7d}"
        )

    models = present(results)
    for m in models:
        acted = [
            f"{r['id']}:{r[m]['guard']}({','.join(r[m].get('guard_codes', []))})"
            for r in results
            if r[m]["guard"] in ("retried", "blocked")
        ]
        print(f"  guard on {m}: {acted or 'no violations'}")

    if len(models) == 2:
        print("\n  disagreements (where the model choice mattered):")
    for r in results if len(models) == 2 else []:
        s, g = r["small"]["passed"], r["strong"]["passed"]
        if s != g:
            better = "strong" if g else "small"
            ok = "router right" if r["route"] == better else "router WRONG"
            print(
                f"    {r['id']} [{r['difficulty']}] only {better} passed; routed {r['route']}: {ok}"
            )
    for r in results:
        if not any(r[m]["passed"] for m in models):
            reason = r[models[-1]].get("reasoning", "")[:100]
            print(f"  failed ({'/'.join(models)}): {r['id']} [{r['category']}]: {reason}")

    unjudged = [f"{r['id']}/{m}" for r in results for m in models if r[m]["score"] is None]
    if unjudged:
        print(f"  not judged (filtered; string checks only): {unjudged}")
    judge_cost = sum(r[m].get("judge_cost_usd", 0.0) for r in results for m in models)
    answer_cost = sum(r[m]["cost_usd"] for r in results for m in models)
    print(f"  run cost: answers ${answer_cost:.4f} + judge ${judge_cost:.4f}")
    return table


def print_across_runs(runs: list[list[dict[str, Any]]]) -> dict[str, Any]:
    """With several runs: the range shows the noise; flaky cases show where it comes from."""
    summary: dict[str, Any] = {}
    print(f"\n=== across {len(runs)} runs (pass rate) ===")
    print(f"  {'config':<7} {'min':>6} {'mean':>6} {'max':>6} {'$/1k mean':>10}")
    for name in configs_of(runs[0]):
        rates = [summarise(configs_of(r)[name])["pass_rate"] for r in runs]
        costs = [summarise(configs_of(r)[name])["usd_per_1k"] for r in runs]
        summary[name] = {"pass_rates": rates, "usd_per_1k_mean": statistics.mean(costs)}
        print(
            f"  {name:<7} {min(rates):6.0%} {statistics.mean(rates):6.0%} {max(rates):6.0%} "
            f"{statistics.mean(costs):10.3f}"
        )
    for m in present(runs[0]):
        flaky = [
            case_id
            for case_id in [r["id"] for r in runs[0]]
            if len({next(x for x in run if x["id"] == case_id)[m]["passed"] for run in runs}) > 1
        ]
        always_fail = [
            r["id"]
            for r in runs[0]
            if all(not next(x for x in run if x["id"] == r["id"])[m]["passed"] for run in runs)
        ]
        summary[f"{m}_flaky"] = flaky
        summary[f"{m}_always_fail"] = always_fail
        print(
            f"  {m}: flaky (pass in some runs, fail in others) {flaky or 'none'}; "
            f"always fail {always_fail or 'none'}"
        )
    return summary


async def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--golden", default="evals/golden/knowledge-assistant.v1.jsonl")
    parser.add_argument("--out", default=None, help="report path (default: timestamped)")
    parser.add_argument("--runs", type=int, default=1)
    parser.add_argument("--models", default="small,strong", help="small, strong or small,strong")
    args = parser.parse_args()

    settings = Settings()  # type: ignore[call-arg]  # KA_AZURE_ENDPOINT from env or .env
    prompt = load_prompt(settings.prompt_id, settings.prompt_version)
    judge_prompt = load_prompt(*JUDGE_PROMPT)
    lines = Path(args.golden).read_text(encoding="utf-8").splitlines()
    cases = [json.loads(line) for line in lines if line.strip()]
    print(f"prompt {prompt.id} v{prompt.version}, {args.runs} run(s)")

    deployments = {"small": settings.deployment, "strong": settings.strong_deployment}
    models = {m: deployments[m] for m in args.models.split(",")}
    client = FoundryChatClient(settings)
    runs: list[list[dict[str, Any]]] = []
    tables = []
    try:
        for n in range(1, args.runs + 1):
            print(f"\n##### run {n}/{args.runs}")
            results = await run_eval(cases, client, settings, prompt, judge_prompt, models)
            runs.append(results)
            tables.append(print_run(results))
    finally:
        await client.close()

    summary = print_across_runs(runs) if len(runs) > 1 else {}
    stamp = datetime.now(UTC).strftime("%Y%m%dT%H%M%SZ")
    report = (
        Path(args.out)
        if args.out
        else Path("evals/reports") / f"ask-v{prompt.version}-{stamp}.json"
    )
    report.write_text(
        json.dumps({"tables": tables, "summary": summary, "runs": runs}, indent=2),
        encoding="utf-8",
    )
    print(f"\n  report: {report}")
    return 0


if __name__ == "__main__":
    sys.exit(asyncio.run(main()))
