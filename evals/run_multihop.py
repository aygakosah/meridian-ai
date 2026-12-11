"""Agentic RAG eval (Week 5, pattern 4): does planning the searches find BOTH halves of a
two-part question, without losing the single-part questions we already get right?

    uv run python -m evals.run_multihop              # needs az login, KA_AZURE_ENDPOINT,
    uv run python -m evals.run_multihop --runs 2     # KA_SEARCH_ENDPOINT

Modes (same index, no user token = public documents only):
  single@5   one search for the question, top 5 (what /knowledge/ask does today)
  single@8   one search, top 8: so "more chunks" is not mistaken for "better queries"
  planned@8  planner prompt -> 1-3 queries -> top 5 each -> merged to 8 (agentic)

Scores:
  multi-hop coverage  share of evals/golden/multihop.v1.jsonl cases where EVERY evidence
                      group appears in some chunk of the final source list
  single-hop hit      share of answerable retrieval.v1 cases with the evidence anywhere in
                      the final list (the no-regression check)

Cost: planner calls on gpt-4.1-mini, about 34 questions per run, well under 1p.
"""

import argparse
import asyncio
import json
import time
from pathlib import Path
from typing import Any

from services.knowledge.llm import FoundryChatClient
from services.knowledge.planner import plan_searches, retrieve_planned
from services.knowledge.prompts import load_prompt
from services.knowledge.retrieval import SearchRetriever, Source
from services.knowledge.settings import Settings

MODES = ("single@5", "single@8", "planned@8")


def covered(need: dict[str, Any], sources: list[Source]) -> bool:
    return any(
        s.doc_id == need["doc_id"] and all(e in s.content for e in need["evidence"])
        for s in sources
    )


def multihop_pass(case: dict[str, Any], sources: list[Source]) -> bool:
    return all(covered(need, sources) for need in case["needs"])


def single_hit(case: dict[str, Any], sources: list[Source]) -> bool:
    return covered({"doc_id": case["doc_id"], "evidence": case["evidence"]}, sources)


def load(path: str) -> list[dict[str, Any]]:
    lines = Path(path).read_text(encoding="utf-8").splitlines()
    return [json.loads(line) for line in lines if line.strip()]


async def run_once(
    settings: Settings, multihop: list[dict[str, Any]], single: list[dict[str, Any]]
) -> dict[str, Any]:
    llm = FoundryChatClient(settings)
    prompt = load_prompt(settings.planner_prompt_id, settings.planner_prompt_version)
    top5 = SearchRetriever(replace_top_k(settings, 5))
    top8 = SearchRetriever(replace_top_k(settings, settings.agentic_max_sources))
    report: dict[str, Any] = {m: {"multihop": {}, "single": {}} for m in MODES}
    planner: dict[str, Any] = {
        "calls": 0,
        "fallbacks": 0,
        "queries": 0,
        "in": 0,
        "out": 0,
        "latency_ms": [],
    }
    try:
        for kind, cases in (("multihop", multihop), ("single", single)):
            score = multihop_pass if kind == "multihop" else single_hit
            for case in cases:
                q = case["question"]
                plan = await plan_searches(llm, prompt, q, settings.deployment)
                planner["calls"] += 1
                planner["fallbacks"] += int(plan.fallback)
                planner["queries"] += len(plan.queries)
                planner["in"] += plan.input_tokens
                planner["out"] += plan.output_tokens
                planner["latency_ms"].append(plan.latency_ms)
                results = {
                    "single@5": await top5.retrieve(q),
                    "single@8": await top8.retrieve(q),
                    "planned@8": await retrieve_planned(
                        top5, plan, None, settings.agentic_max_sources
                    ),
                }
                for mode, sources in results.items():
                    report[mode][kind][case["id"]] = score(case, sources)
                if kind == "multihop":
                    report.setdefault("plans", {})[case["id"]] = plan.queries
    finally:
        await top5.close()
        await top8.close()
        await llm.close()
    report["planner"] = planner
    return report


def replace_top_k(settings: Settings, k: int) -> Settings:
    return settings.model_copy(update={"top_k": k})


def rate(results: dict[str, bool]) -> float:
    return sum(results.values()) / len(results) if results else 0.0


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--runs", type=int, default=1)
    parser.add_argument("--multihop", default="evals/golden/multihop.v1.jsonl")
    parser.add_argument("--single", default="evals/golden/retrieval.v1.jsonl")
    parser.add_argument("--out", default="evals/reports/multihop-latest.json")
    args = parser.parse_args()

    settings = Settings()  # type: ignore[call-arg]
    if not settings.search_endpoint:
        raise SystemExit("Set KA_SEARCH_ENDPOINT (terraform output search_endpoint)")
    multihop = load(args.multihop)
    single = [c for c in load(args.single) if c["doc_id"] and c.get("type") != "restricted"]
    print(f"{len(multihop)} multi-hop cases, {len(single)} single-hop cases, public documents")
    print(f"  {'mode':<10} {'multi-hop':>9} {'single-hop':>10}")

    runs = []
    for n in range(1, args.runs + 1):
        start = time.perf_counter()
        report = asyncio.run(run_once(settings, multihop, single))
        runs.append(report)
        if args.runs > 1:
            print(f"  run {n}/{args.runs} ({time.perf_counter() - start:.0f}s)")
        for mode in MODES:
            print(
                f"  {mode:<10} {rate(report[mode]['multihop']):>9.0%} "
                f"{rate(report[mode]['single']):>10.0%}"
            )
        p = report["planner"]
        lat = sorted(p["latency_ms"])
        cost = (p["in"] * settings.usd_per_m_input + p["out"] * settings.usd_per_m_output) / 1e6
        print(
            f"  planner: {p['queries'] / max(p['calls'], 1):.1f} queries/question, "
            f"{p['fallbacks']} fallbacks, p50 {lat[len(lat) // 2] if lat else 0} ms, "
            f"${cost / max(p['calls'], 1) * 1000:.3f} per 1,000 questions"
        )
        misses = [cid for cid, ok in report["planned@8"]["multihop"].items() if not ok]
        if misses:
            print(f"  planned@8 multi-hop misses: {', '.join(misses)}")

    out = Path(args.out)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps({"runs": runs}, indent=2), encoding="utf-8")
    print(f"\n  report: {out}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
