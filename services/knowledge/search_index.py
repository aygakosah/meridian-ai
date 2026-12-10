"""The AI Search index for Meridian's documents: schema and chunk -> search document (Week 4).

Shared by ingestion (data/ingest.py writes) and /knowledge/ask (reads). Pure functions only:
no network calls, so everything here is unit-tested.

One index per chunking strategy (Free tier allows 3), so the retrieval eval can compare
them on the same questions:  meridian-docs-fixed  and  meridian-docs-heading.
"""

from collections.abc import Mapping, Sequence
from typing import Any, Literal

from azure.search.documents.indexes.models import (
    HnswAlgorithmConfiguration,
    PermissionFilter,
    SearchableField,
    SearchField,
    SearchFieldDataType,
    SearchIndex,
    SearchIndexPermissionFilterOption,
    SimpleField,
    VectorSearch,
    VectorSearchProfile,
)

from services.knowledge.chunking import Chunk

Strategy = Literal["fixed", "heading"]
STRATEGIES: tuple[Strategy, ...] = ("fixed", "heading")
VECTOR_PROFILE = "hnsw-default"


def index_name(strategy: Strategy) -> str:
    return f"meridian-docs-{strategy}"


def build_index(name: str, dimensions: int) -> SearchIndex:
    """Text fields for keywords (BM25), one vector field, and metadata for filters."""
    return SearchIndex(
        name=name,
        fields=[
            SimpleField(name="id", type=SearchFieldDataType.String, key=True),
            SimpleField(name="doc_id", type=SearchFieldDataType.String, filterable=True),
            SearchableField(name="title"),
            SearchableField(name="heading_path"),  # "Return windows" helps keyword matches
            SearchableField(name="content", analyzer_name="en.microsoft"),  # stems "returns"
            SearchField(
                name="content_vector",
                type=SearchFieldDataType.Collection(SearchFieldDataType.Single),
                searchable=True,
                vector_search_dimensions=dimensions,
                vector_search_profile_name=VECTOR_PROFILE,
                stored=False,  # never returned to callers: halves the storage
            ),
            # Freshness and permissions are filters, never left to the prompt.
            SimpleField(name="status", type=SearchFieldDataType.String, filterable=True),
            SimpleField(
                name="audience",
                type=SearchFieldDataType.Collection(SearchFieldDataType.String),
                filterable=True,
            ),
            # Week 5 (ADR-003): Entra group ids allowed to read the chunk. AI Search itself trims
            # results to the querying user's groups. ["all"] = everyone; [] = nobody.
            SearchField(
                name="group_ids",
                type=SearchFieldDataType.Collection(SearchFieldDataType.String),
                filterable=True,
                retrievable=False,  # no need to show callers who else may read a document
                permission_filter=PermissionFilter.GROUP_IDS,
            ),
            SimpleField(name="version", type=SearchFieldDataType.Int32, filterable=True),
            SimpleField(name="effective_date", type=SearchFieldDataType.String, filterable=True),
            SimpleField(name="source_file", type=SearchFieldDataType.String),
            SimpleField(name="chunk_index", type=SearchFieldDataType.Int32, sortable=True),
        ],
        permission_filter_option=SearchIndexPermissionFilterOption.ENABLED,
        vector_search=VectorSearch(
            algorithms=[HnswAlgorithmConfiguration(name="hnsw")],
            profiles=[
                VectorSearchProfile(name=VECTOR_PROFILE, algorithm_configuration_name="hnsw")
            ],
        ),
    )


def embedding_text(title: str, chunk: Chunk) -> str:
    """Contextual chunk header: the vector knows which document and section this is from.

    "Not returnable" alone could be about anything; "Customer Returns Policy > Return
    windows: ... Not returnable" is about returns. Fixed chunks have no heading path, so
    they get the title only.
    """
    path = [p for p in chunk.heading_path if p != title]
    header = " > ".join([title, *path])
    return f"{header}\n\n{chunk.text}"


def allowed_groups(audience: Sequence[str], group_ids: Mapping[str, str]) -> list[str]:
    """Audience labels from the manifest -> values for the group_ids permission field.

    An unknown label stops ingestion: silently dropping it would hide a document from the
    people who need it, and guessing could show it to people who must not see it.
    """
    if "all" in audience:
        if len(audience) > 1:
            raise ValueError(f"'all' cannot be combined with other audiences: {list(audience)}")
        return ["all"]
    missing = [a for a in audience if a not in group_ids]
    if missing or not audience:
        raise ValueError(f"no Entra group configured for audience {missing or '(empty)'}")
    return [group_ids[a] for a in audience]


def to_search_documents(
    meta: dict[str, Any],
    chunks: Sequence[Chunk],
    vectors: Sequence[Sequence[float]],
    group_ids: Mapping[str, str],
) -> list[dict[str, Any]]:
    """One search document per chunk. Keys are stable, so re-ingesting overwrites."""
    if len(chunks) != len(vectors):
        raise ValueError(f"{len(chunks)} chunks but {len(vectors)} vectors")
    allowed = allowed_groups(meta["audience"], group_ids)
    return [
        {
            "id": f"{meta['id']}-v{meta['version']}-{chunk.index}",
            "doc_id": meta["id"],
            "title": meta["title"],
            "heading_path": " > ".join(chunk.heading_path),
            "content": chunk.text,
            "content_vector": list(vector),
            "status": meta["status"],
            "audience": list(meta["audience"]),
            "group_ids": allowed,
            "version": meta["version"],
            "effective_date": meta["effective_date"],
            "source_file": meta["file"],
            "chunk_index": chunk.index,
        }
        for chunk, vector in zip(chunks, vectors, strict=True)
    ]
