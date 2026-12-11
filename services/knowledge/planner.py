"""Agentic RAG, step 1 (Week 5, pattern 4): plan the searches before searching.

One staff question can need facts from two places ("a clearance item arrived broken 3 days
ago": the damaged-goods deadline AND the clearance return window). One search for the whole
question tends to find only one of them. So a small model first rewrites the question into
1-3 focused search queries (the planner prompt), each query runs through the same
permission-aware retriever, and the results are merged into one numbered source list for the
unchanged grounded-answer prompt.

    question -> planner (LLM, structured output) -> queries -> retrieve each (in parallel)
             -> merge + dedupe -> grounded answer (prompt v3) -> citations checked in code

What the planner may NOT do: answer, choose documents, or skip permissions. It only writes
search text; every search still carries the user's token. If it fails, we search with the
original question (one search, as before) rather than fail the request.
"""

import asyncio
import logging
from dataclasses import dataclass, replace

from pydantic import BaseModel, Field

from services.knowledge.grounded import _strip_tags
from services.knowledge.llm import (
    ChatClient,
    ContentFilteredError,
    ModelOutputError,
    ModelUnavailableError,
)
from services.knowledge.prompts import Prompt
from services.knowledge.retrieval import Retriever, Source

logger = logging.getLogger(__name__)

MAX_QUERIES = 3
MAX_QUERY_CHARS = 200  # a search query, not an essay: also caps what a bad plan can cost


class SearchPlan(BaseModel):
    """What the planner model must return (sent as a strict JSON schema)."""

    queries: list[str] = Field(description="1 to 3 standalone search queries")


@dataclass(frozen=True)
class Plan:
    queries: list[str]
    fallback: bool  # True = the planner failed and we searched with the question itself
    input_tokens: int = 0
    output_tokens: int = 0
    latency_ms: int = 0


def clean_queries(raw: list[str], question: str) -> list[str]:
    """Model output is untrusted: trim, cut to length, drop blanks and repeats, cap the count.
    Never returns an empty list: with nothing usable, search with the question itself."""
    queries: list[str] = []
    seen: set[str] = set()
    for q in raw:
        q = " ".join(q.split())[:MAX_QUERY_CHARS]
        if q and q.casefold() not in seen:
            seen.add(q.casefold())
            queries.append(q)
        if len(queries) == MAX_QUERIES:
            break
    return queries or [" ".join(question.split())[:MAX_QUERY_CHARS]]


async def plan_searches(
    llm: ChatClient, prompt: Prompt, question: str, deployment: str | None = None
) -> Plan:
    user = f"<question>\n{_strip_tags(question)}\n</question>"
    try:
        result = await llm.parse(prompt.text, user, SearchPlan, deployment=deployment)
    except ContentFilteredError:
        raise  # the question itself was blocked: a 400, not a reason to search anyway
    except (ModelOutputError, ModelUnavailableError) as err:
        # One search with the question still gives a grounded answer: degrade, don't fail.
        logger.warning("planner failed, searching with the question: %s", type(err).__name__)
        return Plan(queries=clean_queries([], question), fallback=True)
    return Plan(
        queries=clean_queries(result.value.queries, question),
        fallback=False,
        input_tokens=result.input_tokens,
        output_tokens=result.output_tokens,
        latency_ms=result.latency_ms,
    )


def merge_sources(per_query: list[list[Source]], limit: int) -> list[Source]:
    """Round-robin: the best chunk of each query first, then the second of each, and so on,
    so every query gets a seat even if one query's results score higher overall. Duplicates
    (same chunk found by two queries) are kept once. Renumbered S1..Sn for citing."""
    merged: list[Source] = []
    seen: set[str] = set()
    for rank in range(max((len(r) for r in per_query), default=0)):
        for results in per_query:
            if rank < len(results) and results[rank].chunk_id not in seen:
                seen.add(results[rank].chunk_id)
                merged.append(results[rank])
    return [replace(s, sid=f"S{n}") for n, s in enumerate(merged[:limit], 1)]


async def retrieve_planned(
    retriever: Retriever, plan: Plan, user_token: str | None, limit: int
) -> list[Source]:
    """Run every planned query with the user's token, in parallel, then merge."""
    per_query = await asyncio.gather(*(retriever.retrieve(q, user_token) for q in plan.queries))
    return merge_sources(list(per_query), limit)
