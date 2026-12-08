"""Retrieval eval: recall@k for each chunking strategy on the retrieval golden set.

A case is a hit at rank r if the r-th chunk is from the expected document and contains every
evidence string. recall@k = share of answerable cases with a hit in the top k.
no_answer cases are skipped here (they're for the answer eval: does the model say so?).

Runs each strategy twice: with the production filter (status eq 'current') and without, to
measure how often a superseded chunk would outrank the right one.

    uv run python -m evals.run_retrieval   # az login, KA_AZURE_ENDPOINT, KA_SEARCH_ENDPOINT
Cost: ~25 embeddings, a fraction of a penny. Search on the Free tier: £0.
"""

import argparse
import json
import sys
from pathlib import Path
from typing import Any

from azure.identity import DefaultAzureCredential, get_bearer_token_provider
from azure.search.documents import SearchClient
from azure.search.documents.models import VectorizedQuery
from openai import OpenAI

from services.knowledge.llm import TOKEN_SCOPE
from services.knowledge.search_index import STRATEGIES, index_name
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
    args = parser.parse_args()

    settings = Settings()  # type: ignore[call-arg]
    if not settings.search_endpoint:
        raise SystemExit("Set KA_SEARCH_ENDPOINT (terraform output search_endpoint)")
    lines = Path(args.golden).read_text(encoding="utf-8").splitlines()
    cases = [c for c in map(json.loads, filter(str.strip, lines)) if c["doc_id"]]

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

    report: dict[str, Any] = {}
    print(f"{len(cases)} answerable cases; hybrid search (BM25 + vector), top {max(KS)}")
    print(
        f"  {'index':<9} {'filter':<8} "
        + " ".join(f"{'R@' + str(k):>5}" for k in KS)
        + "  stale>hit"
    )
    for strategy in STRATEGIES:
        with SearchClient(settings.search_endpoint, index_name(strategy), credential) as search:
            for label, flt in (("current", CURRENT_ONLY), ("none", None)):
                ranks: list[int | None] = []
                stale: list[str] = []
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
                        )
                    )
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
                report[f"{strategy}/{label}"] = scores | {"stale_above_hit": stale, "cases": rows}
                print(
                    f"  {strategy:<9} {label:<8} "
                    + " ".join(f"{scores[f'recall@{k}']:5.0%}" for k in KS)
                    + f"  {len(stale)} {stale or ''}"
                )
                if label == "current":
                    misses = [f"{r['id']}[{r['type']}]" for r in rows if r["rank"] != 1]
                    print(f"    not at rank 1: {misses or 'none'}")

    out = Path("evals/reports") / "retrieval-latest.json"
    out.write_text(json.dumps(report, indent=2), encoding="utf-8")
    print(f"\n  report: {out}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
