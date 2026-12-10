import pytest
from azure.search.documents.indexes.models import PermissionFilter

from services.knowledge.chunking import Chunk
from services.knowledge.search_index import (
    allowed_groups,
    build_index,
    embedding_text,
    index_name,
    to_search_documents,
)

META = {
    "id": "returns-policy",
    "title": "Customer Returns Policy",
    "version": 3,
    "status": "current",
    "effective_date": "2025-09-01",
    "audience": ["all"],
    "file": "returns-policy-v3.docx",
}
GROUPS = {"procurement": "group-proc", "finance": "group-fin"}


def test_index_names() -> None:
    assert index_name("fixed") == "meridian-docs-fixed"
    assert index_name("heading") == "meridian-docs-heading"


def test_index_schema() -> None:
    index = build_index("meridian-docs-heading", dimensions=1024)
    fields = {f.name: f for f in index.fields}
    assert fields["id"].key
    assert fields["content_vector"].vector_search_dimensions == 1024
    assert fields["content_vector"].stored is False  # vectors never sent back to callers
    # freshness and permissions must be filterable: they are enforced as search filters
    assert fields["status"].filterable and fields["audience"].filterable


def test_index_enforces_group_permissions() -> None:
    # ADR-003: the search service trims results to the user's groups.
    index = build_index("meridian-docs-heading", dimensions=1024)
    fields = {f.name: f for f in index.fields}
    assert index.permission_filter_option == "enabled"
    assert fields["group_ids"].permission_filter == PermissionFilter.GROUP_IDS
    assert fields["group_ids"].retrievable is False


def test_allowed_groups_maps_labels_to_group_ids() -> None:
    assert allowed_groups(["all"], GROUPS) == ["all"]
    assert allowed_groups(["procurement", "finance"], GROUPS) == ["group-proc", "group-fin"]


@pytest.mark.parametrize("audience", [["hr"], [], ["all", "finance"]])
def test_allowed_groups_refuses_to_guess(audience: list[str]) -> None:
    # Unknown label, nobody, or "all" mixed with groups: stop ingestion, don't guess.
    with pytest.raises(ValueError):
        allowed_groups(audience, GROUPS)


def test_embedding_text_adds_title_and_path_without_repeating_title() -> None:
    chunk = Chunk("Not returnable", ("Customer Returns Policy", "Return windows"), 0)
    assert embedding_text("Customer Returns Policy", chunk) == (
        "Customer Returns Policy > Return windows\n\nNot returnable"
    )


def test_embedding_text_for_fixed_chunk_has_title_only() -> None:
    assert embedding_text("Policy", Chunk("abc", (), 0)) == "Policy\n\nabc"


def test_to_search_documents() -> None:
    chunks = [Chunk("a", ("Customer Returns Policy", "Credits"), 0), Chunk("b", (), 1)]
    docs = to_search_documents(META, chunks, [[0.1], [0.2]], GROUPS)
    assert [d["id"] for d in docs] == ["returns-policy-v3-0", "returns-policy-v3-1"]
    assert docs[0]["heading_path"] == "Customer Returns Policy > Credits"
    assert docs[0]["status"] == "current" and docs[0]["audience"] == ["all"]
    assert docs[1]["content_vector"] == [0.2]
    assert docs[0]["group_ids"] == ["all"]


def test_restricted_document_gets_group_ids() -> None:
    meta = {**META, "audience": ["procurement", "finance"]}
    docs = to_search_documents(meta, [Chunk("rate", (), 0)], [[0.1]], GROUPS)
    assert docs[0]["group_ids"] == ["group-proc", "group-fin"]


def test_to_search_documents_rejects_mismatched_vectors() -> None:
    with pytest.raises(ValueError):
        to_search_documents(META, [Chunk("a", (), 0)], [], GROUPS)
