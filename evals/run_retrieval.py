"""Retrieval eval: recall@k for each chunking strategy on the retrieval golden set.

A case is a hit at rank r if the r-th chunk is from the expected document and contains every
evidence string. recall@k = share of answerable cases with a hit in the top k.
no_answer cases are skipped here (they're for the answer eval: does the model say so?).

Runs each strategy twice: with the production filter (status eq 'current') and without, to
measure how often a superseded chunk would outrank the right one.

Permissions (Week 5, ADR-003): the indexes trim results to the querying user's Entra groups.
  - default: no user token, like a caller who isn't allowed restricted documents. Restricted
    cases are NOT scored for recall; instead any restricted chunk returned is a LEAK (must be 0).
  - --as-me: sends YOUR token for Search, so you see what your groups allow. If you are in
    sg-meridian-procurement, restricted cases are scored for recall like the others.

    uv run python -m evals.run_retrieval   # az login, KA_AZURE_ENDPOINT, KA_SEARCH_ENDPOINT
Cost: ~25 embeddings, a fraction of a penny. Search on the Free tier: £0.
"""

import argparse
import json
import sys
from collections.abc import Sequence
from pathlib import Path
from typing import Any

from azure.identity import AzureCliCredential, DefaultAzureCredential, get_bearer_token_provider
from azure.search.documents import SearchClient
from azure.search.documents.models import VectorizedQuery
from openai import OpenAI

from services.knowledge.llm import TOKEN_SCOPE
from services.knowledge.search_index import STRATEGIES, Strategy, index_name
from services.knowledge.search_retry import SearchQueryRetryPolicy
from services.knowledge.settings import Settings

KS = (1, 3, 5)
CURRENT_ONLY = "status eq 'current'"


def hit_rank(case: dict[str, Any], results: list[dict[str, Any]]) -> int | None:
    """1-based rank of the first chunk that answers the case, or None."""
    for rank, r in enumerate(results, 1):
        if r["doc_id"] == case["doc_id"] and all(e in r["content"] for e in case["evidence"]):
            return rank
    return None


def stale_above_hit(results: list[dict[str, Any]], rank: int | None) -> bool:
    """A superseded chunk ranked above the right answer (or there is no right answer)."""
    cutoff = (rank or len(results) + 1) - 1
    return any(r["status"] == "superseded" for r in results[:cutoff])


def recall(ranks: list[int | None], k: int) -> float:
    return sum(r is not None and r <= k for r in ranks) / len(ranks)


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--golden", default="evals/golden/retrieval.v1.jsonl")
    parser.add_argument("--as-me", action="store_true", help="query with your own Search token")
    parser.add_argument("--runs", type=int, default=1, help="repeat: ranking varies run to run")
    parser.add_argument("--strategies", default=",".join(STRATEGIES))
    parser.add_argument("--filters", default="current,none", help="current, none or both")
    parser.add_argument("--out", default="evals/reports/retrieval-latest.json")
    args = parser.parse_args()
    strategies = [s for s in STRATEGIES if s in args.strategies.split(",")]
    options: list[tuple[str, str | None]] = [("current", CURRENT_ONLY), ("none", None)]
    filters = [f for f in options if f[0] in args.filters.split(",")]

    settings = Settings()  # type: ignore[call-arg]
    if not settings.search_endpoint:
        raise SystemExit("Set KA_SEARCH_ENDPOINT (terraform output search_endpoint)")
    lines = Path(args.golden).read_text(encoding="utf-8").splitlines()
    all_cases = [c for c in map(json.loads, filter(str.strip, lines)) if c["doc_id"]]
    user_token = (
        AzureCliCredential().get_token("https://search.azure.com/.default").token
        if args.as_me
        else None
    )
    # Without a user token, restricted documents must be invisible: check for leaks instead.
    scored = all_cases if args.as_me else [c for c in all_cases if c["type"] != "restricted"]
    leak_checks = [] if args.as_me else [c for c in all_cases if c["type"] == "restricted"]
    cases = scored + leak_checks

    credential = DefaultAzureCredential()
    embedder = OpenAI(
        base_url=settings.azure_endpoint.rstrip("/") + "/openai/v1/",
        api_key=get_bearer_token_provider(credential, TOKEN_SCOPE),
    )
    response = embedder.embeddings.create(
        model=settings.embedding_deployment,
        input=[c["question"] for c in cases],
        dimensions=settings.embedding_dimensions,
    )
    vectors = [d.embedding for d in response.data]

    runs: list[dict[str, Any]] = []
    who = "your token (--as-me)" if args.as_me else "no user token"
    print(
        f"{len(scored)} answerable cases scored, {len(leak_checks)} leak checks; "
        f"hybrid search, top {max(KS)}; permissions: {who}"
    )
    print(
        f"  {'index':<9} {'filter':<8} "
        + " ".join(f"{'R@' + str(k):>5}" for k in KS)
        + "  stale>hit"
    )
    for n in range(1, args.runs + 1):
        report: dict[str, Any] = {}
        runs.append(report)
        if args.runs > 1:
            print(f"  run {n}/{args.runs}")
        for strategy in strategies:
            run_strategy(
                settings,
                credential,
                strategy,
                filters,
                cases,
                vectors,
                leak_checks,
                user_token,
                report,
            )

    out = Path(args.out)
    out.write_text(json.dumps({"runs": runs}, indent=2), encoding="utf-8")
    print(f"\n  report: {out}")
    leaked = sorted({k for run in runs for k, v in run.items() if v["restricted_leaks"]})
    if leaked:
        print(f"  FAIL: restricted chunks returned without a user token in {leaked}")
        return 1
    if leak_checks:
        print(f"  restricted chunks returned without a user token: 0 ({len(leak_checks)} checks)")
    return 0


def run_strategy(
    settings: Settings,
    credential: DefaultAzureCredential,
    strategy: Strategy,
    filters: Sequence[tuple[str, str | None]],
    cases: list[dict[str, Any]],
    vectors: list[list[float]],
    leak_checks: list[dict[str, Any]],
    user_token: str | None,
    report: dict[str, Any],
) -> None:
    """One strategy, each filter: recall@k and leak checks, stored in report."""
    assert settings.search_endpoint
    with SearchClient(
        settings.search_endpoint,
        index_name(strategy),
        credential,
        retry_policy=SearchQueryRetryPolicy(),
    ) as search:
        for label, flt in filters:
            ranks: list[int | None] = []
            stale: list[str] = []
            leaks: list[str] = []
            rows = []
            for case, vector in zip(cases, vectors, strict=True):
                query = VectorizedQuery(
                    vector=vector, k_nearest_neighbors=max(KS), fields="content_vector"
                )
                results = list(
                    search.search(
                        search_text=case["question"],
                        vector_queries=[query],
                        filter=flt,
                        top=max(KS),
                        select=["id", "doc_id", "content", "status"],
                        query_source_authorization=user_token,
                    )
                )
                if case in leak_checks:
                    if any(r["doc_id"] == case["doc_id"] for r in results):
                        leaks.append(case["id"])
                    continue
                rank = hit_rank(case, results)
                ranks.append(rank)
                if stale_above_hit(results, rank):
                    stale.append(case["id"])
                rows.append(
                    {
                        "id": case["id"],
                        "type": case["type"],
                        "rank": rank,
                        "top": [r["id"] for r in results],
                    }
                )
            scores = {f"recall@{k}": recall(ranks, k) for k in KS}
            report[f"{strategy}/{label}"] = scores | {
                "stale_above_hit": stale,
                "restricted_leaks": leaks,
                "cases": rows,
            }
            print(
                f"  {strategy:<9} {label:<8} "
                + " ".join(f"{scores[f'recall@{k}']:5.0%}" for k in KS)
                + f"  {len(stale)} {stale or ''}"
                + (f"  LEAKS: {leaks}" if leaks else "")
            )
            if label == "current":
                misses = [f"{r['id']}[{r['type']}]" for r in rows if r["rank"] != 1]
                print(f"    not at rank 1: {misses or 'none'}")


if __name__ == "__main__":
    sys.exit(main())
