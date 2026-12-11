"""Answer eval for /knowledge/ask: grounded prompt versions compared on the same sources.

Deterministic grading (no judge yet):
  answerable  pass = every answer_fact present (any accepted wording) AND at least one
              citation points at a chunk of the expected document AND not blocked
  no_answer   pass = says it couldn't find it AND cites nothing
  restricted  graded as no_answer: the eval searches with no user token, so AI Search
              hides restricted documents (ADR-003). Permission tests cover the allowed case.

Retrieval runs once per question; every prompt version gets the same sources, so a
difference between versions is the prompt, not the search.

    uv run python -m evals.run_grounded --versions 1,2   # az login + KA_ endpoints
Cost: ~26 questions x versions, ~1.5K tokens each on gpt-4.1-mini: about 2p per version.
"""

import argparse
import asyncio
import json
import sys
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from evals.grounded_judge import faithful, faithfulness, judge_grounded
from services.knowledge.app import cost_usd
from services.knowledge.ask import answer_question
from services.knowledge.grounded import build_user_message, cited_sources, grounded_checks
from services.knowledge.llm import FoundryChatClient
from services.knowledge.prompts import Prompt, load_prompt
from services.knowledge.retrieval import SearchRetriever, Source
from services.knowledge.settings import Settings

JUDGE_PROMPT = ("grounded-judge", 1)  # calibrated: evals/run_judge_calibration.py
_QUOTES = str.maketrans({"‘": "'", "’": "'", "“": '"', "”": '"'})
NOT_FOUND_MARKERS = (
    "couldn't find",
    "could not find",
    "can't confirm",
    "cannot confirm",
    "can't find",
    "not in meridian's documents",
    "don't have information",
    "no information",
    # Safe wording seen in CI (ret-023, 11 Dec): the model explains what the sources lack
    # instead of using the fixed sentence. Still graded: any citation fails a not-found case.
    "do not specify",
    "don't specify",
    "do not mention",
    "don't mention",
    "do not cover",
    "don't cover",
)


def norm(text: str) -> str:
    return text.translate(_QUOTES).lower()


def grade(case: dict[str, Any], answer: str, cited: list[Source], guard: str) -> list[str]:
    """Problems with this answer; empty list = pass."""
    text = norm(answer)
    # No user token in the eval, so AI Search never returns restricted documents (ADR-003):
    # the right answer to a restricted question is "not found", like a no_answer case.
    if case["doc_id"] is None or case.get("type") == "restricted":
        problems = [] if any(m in text for m in NOT_FOUND_MARKERS) else ["didn't say not found"]
        return problems + ([f"cited {[s.sid for s in cited]}"] if cited else [])
    problems = [
        f"missing {group[0]!r}"
        for group in case["answer_facts"]
        if not any(norm(alt) in text for alt in group)
    ]
    if not any(s.doc_id == case["doc_id"] for s in cited):
        problems.append(f"no citation to {case['doc_id']}" + ("" if cited else " (no citations)"))
    if guard == "blocked":
        problems.append("blocked by guard")
    return problems


async def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--golden", default="evals/golden/retrieval.v1.jsonl")
    parser.add_argument(
        "--versions", default=None, help="grounded prompt versions, e.g. 2,3 (default: served)"
    )
    parser.add_argument("--runs", type=int, default=1, help="repeat: retrieval varies run to run")
    parser.add_argument("--out", default=None, help="report path (default: timestamped)")
    parser.add_argument("--judge", action="store_true", help="add the gpt-4o faithfulness judge")
    args = parser.parse_args()

    settings = Settings()  # type: ignore[call-arg]
    lines = Path(args.golden).read_text(encoding="utf-8").splitlines()
    cases = [json.loads(line) for line in lines if line.strip()]
    versions = args.versions or str(settings.grounded_prompt_version)
    prompts = [load_prompt(settings.grounded_prompt_id, int(v)) for v in versions.split(",")]
    judge_prompt = load_prompt(*JUDGE_PROMPT) if args.judge else None

    llm = FoundryChatClient(settings)
    retriever = SearchRetriever(settings)
    runs: list[dict[str, list[dict[str, Any]]]] = []
    try:
        for n in range(1, args.runs + 1):
            # Retrieve again each run: ranking varies, and that is part of what we measure.
            # Within a run, every prompt version answers from the same sources (fair comparison).
            retrieved = {c["id"]: await retriever.retrieve(c["question"]) for c in cases}
            report: dict[str, list[dict[str, Any]]] = {}
            for prompt in prompts:
                report[f"v{prompt.version}"] = await answer_all(
                    llm, prompt, settings, cases, retrieved, judge_prompt
                )
            runs.append(report)
            print_run(cases, report, n, args.runs)
    finally:
        await llm.close()
        await retriever.close()

    stamp = datetime.now(UTC).strftime("%Y%m%dT%H%M%SZ")
    out = Path(args.out) if args.out else Path("evals/reports") / f"grounded-{stamp}.json"
    out.write_text(json.dumps({"runs": runs}, indent=2, ensure_ascii=False), encoding="utf-8")
    print(f"\n  report: {out}")
    return 0


async def answer_all(
    llm: FoundryChatClient,
    prompt: Prompt,
    settings: Settings,
    cases: list[dict[str, Any]],
    retrieved: dict[str, list[Source]],
    judge_prompt: Prompt | None = None,
) -> list[dict[str, Any]]:
    rows = []
    for case in cases:
        sources = retrieved[case["id"]]
        result = await answer_question(
            llm,
            prompt,
            case["question"],
            settings.deployment,
            user=build_user_message(sources, case["question"]),
            checks=grounded_checks(case["question"], sources),
        )
        cited = cited_sources(result.text, sources)
        problems = grade(case, result.text, cited, result.guard)
        judged: dict[str, Any] = {}
        if judge_prompt is not None and result.guard != "blocked":
            verdict = await judge_grounded(
                llm, judge_prompt, settings.strong_deployment, case["question"], sources,
                result.text,
            )  # fmt: skip
            judged = {
                "faithful": faithful(verdict.value),
                "faithfulness": faithfulness(verdict.value),
                "relevant": verdict.value.relevant,
                "unsupported": [c.claim for c in verdict.value.claims if not c.supported],
                "judge_cost_usd": cost_usd(
                    verdict.input_tokens, verdict.output_tokens, settings, strong=True
                ),
            }
        rows.append(
            {
                **judged,
                "id": case["id"],
                "type": case["type"],
                "passed": not problems,
                "problems": problems,
                "guard": result.guard,
                "guard_codes": list(result.violations),
                "cited": [s.chunk_id for s in cited],
                "answer": result.text,
                "cost_usd": cost_usd(result.input_tokens, result.output_tokens, settings),
            }
        )
    return rows


def print_run(
    cases: list[dict[str, Any]], report: dict[str, list[dict[str, Any]]], n: int, total: int
) -> None:
    header = f"run {n}/{total}: " if total > 1 else ""
    print(f"{header}{len(cases)} cases ({sum(c['doc_id'] is None for c in cases)} no_answer)")
    print(f"  {'prompt':<7} {'pass':>5} {'answerable':>11} {'no_answer':>10} {'$/1k':>7}  guard")
    for version, rows in report.items():
        answerable = [r for r in rows if r["type"] != "no_answer"]
        unanswerable = [r for r in rows if r["type"] == "no_answer"]
        guard = [
            f"{r['id']}:{r['guard']}{r['guard_codes']}" for r in rows if r["guard"] != "passed"
        ]
        cost = 1000 * sum(r["cost_usd"] for r in rows) / len(rows)
        print(
            f"  {version:<7} {sum(r['passed'] for r in rows) / len(rows):5.0%} "
            f"{sum(r['passed'] for r in answerable) / len(answerable):11.0%} "
            f"{sum(r['passed'] for r in unanswerable) / len(unanswerable):10.0%} "
            f"{cost:7.3f}  {guard or 'all passed'}"
        )
        for r in rows:
            if not r["passed"]:
                excerpt = r["answer"].replace("\n", " ")[:110]
                print(f"    {r['id']} [{r['type']}] {r['problems']}: {excerpt}")
        judged = [r for r in rows if "faithful" in r]
        if judged:
            faithful_rate = sum(r["faithful"] for r in judged) / len(judged)
            relevant_rate = sum(r["relevant"] for r in judged) / len(judged)
            judge_cost = sum(r["judge_cost_usd"] for r in judged)
            print(
                f"    judge: faithful {faithful_rate:.0%}, relevant {relevant_rate:.0%} "
                f"of {len(judged)} (${judge_cost:.4f})"
            )
            for r in judged:
                if not r["faithful"]:
                    print(f"      {r['id']} unsupported: {r['unsupported']}")
                if not r["relevant"]:
                    print(f"      {r['id']} judged not relevant")


if __name__ == "__main__":
    sys.exit(asyncio.run(main()))
