"""Retrieve the chunks that may answer a question: embed it, then hybrid search (Week 4).

Freshness is a search filter here, in code: the retrieval eval showed a superseded policy
outranking the current one in 3-4 of 23 questions when the filter was off.

Permissions are NOT a filter in our code (ADR-003): AI Search trims results to the groups of the
user whose Search token we pass. No token = only documents marked ["all"] (fails closed).
"""

from dataclasses import dataclass
from typing import Any, Protocol

from azure.core.exceptions import AzureError
from azure.identity.aio import DefaultAzureCredential, get_bearer_token_provider
from azure.search.documents.aio import SearchClient
from azure.search.documents.models import VectorizedQuery
from openai import APIError, AsyncOpenAI

from services import telemetry
from services.knowledge.llm import TOKEN_SCOPE, ModelUnavailableError
from services.knowledge.search_retry import AsyncSearchQueryRetryPolicy
from services.knowledge.settings import Settings

CURRENT_ONLY = "status eq 'current'"
RETRIEVAL_FILTER = CURRENT_ONLY
_FIELDS = ["id", "doc_id", "title", "heading_path", "content", "effective_date", "source_file"]


class SearchUnavailableError(Exception):
    """Search could not be reached: a temporary failure (503), never answer without sources."""


@dataclass(frozen=True)
class Source:
    sid: str  # "S1".."S5": what the model cites
    chunk_id: str  # index key, e.g. returns-policy-v3-1
    doc_id: str
    title: str
    section: str  # heading path without the title, e.g. "Return windows"
    effective_date: str
    source_file: str
    content: str


def to_sources(results: list[dict[str, Any]]) -> list[Source]:
    """Search results (best first) -> numbered sources."""
    sources = []
    for n, r in enumerate(results, 1):
        path = [p for p in (r.get("heading_path") or "").split(" > ") if p and p != r["title"]]
        sources.append(
            Source(
                sid=f"S{n}",
                chunk_id=r["id"],
                doc_id=r["doc_id"],
                title=r["title"],
                section=" > ".join(path),
                effective_date=r["effective_date"],
                source_file=r["source_file"],
                content=r["content"],
            )
        )
    return sources


class Retriever(Protocol):
    async def retrieve(self, question: str, user_token: str | None = None) -> list[Source]: ...


class SearchRetriever:
    """Keyless: the app's managed identity (or your az login) needs Search Index Data Reader."""

    def __init__(self, settings: Settings) -> None:
        if not settings.search_endpoint:
            raise ValueError("KA_SEARCH_ENDPOINT is not set")
        self._credential = DefaultAzureCredential()
        self._embedder = AsyncOpenAI(
            base_url=settings.azure_endpoint.rstrip("/") + "/openai/v1/",
            api_key=get_bearer_token_provider(self._credential, TOKEN_SCOPE),
            timeout=settings.timeout_seconds,
            max_retries=3,
        )
        self._search = SearchClient(
            settings.search_endpoint,
            settings.search_index,
            self._credential,
            retry_policy=AsyncSearchQueryRetryPolicy(),  # retry dropped connections
        )
        self._settings = settings

    async def retrieve(self, question: str, user_token: str | None = None) -> list[Source]:
        """user_token: the user's token for Search (OBO). None = public documents only."""
        try:
            model = self._settings.embedding_deployment
            with telemetry.model_call("embeddings", model) as span:
                response = await self._embedder.embeddings.create(
                    model=model,
                    input=question,
                    dimensions=self._settings.embedding_dimensions,
                )
                telemetry.record_usage(span, model, response.usage.prompt_tokens, 0)
        except APIError as err:
            raise ModelUnavailableError(f"embedding: {type(err).__name__}") from err
        query = VectorizedQuery(
            vector=response.data[0].embedding,
            k_nearest_neighbors=self._settings.top_k,
            fields="content_vector",
        )
        try:
            with telemetry.step("search documents") as span:
                results = await self._search.search(
                    search_text=question,
                    vector_queries=[query],
                    filter=RETRIEVAL_FILTER,
                    top=self._settings.top_k,
                    select=_FIELDS,
                    # Never set enable_elevated_read: it bypasses permissions (ADR-003, test C).
                    query_source_authorization=user_token,
                )
                sources = to_sources([dict(r) async for r in results])
                span.set_attribute("meridian.sources", len(sources))
                return sources
        except AzureError as err:
            raise SearchUnavailableError(type(err).__name__) from err

    async def close(self) -> None:
        await self._search.close()
        await self._embedder.close()
        await self._credential.close()
