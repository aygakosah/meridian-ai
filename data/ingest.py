"""Ingest Meridian's documents: Blob -> Document Intelligence -> chunk -> embed -> AI Search.

    uv run python -m data.generate.build_corpus     # Markdown sources -> DOCX + manifest.json
    $env:KA_AZURE_ENDPOINT = "<terraform output foundry_endpoint>"
    $env:KA_SEARCH_ENDPOINT = "<terraform output search_endpoint>"
    $env:KA_GROUP_IDS = terraform -chdir=infra/envs/dev output -json group_ids
    uv run python -m data.ingest                    # all keyless: needs `az login`

Builds one index per chunking strategy (meridian-docs-fixed, meridian-docs-heading) so the
retrieval eval can compare them. Each run rebuilds the indexes from scratch: with 8 documents
that takes seconds and avoids stale chunks from an older run.

Blob storage is the source of truth: the script uploads the DOCX files, then reads them back
from Blob for analysis, as a scheduled job would. Layout output is cached in
data/corpus/layout/ (Document Intelligence costs ~1p a page); --refresh re-analyses.

Cost per run: embeddings for ~40 chunks x 2 strategies, a few thousand tokens: well under 1p.
"""

import argparse
import json
from pathlib import Path
from typing import Any

from azure.ai.documentintelligence import DocumentIntelligenceClient
from azure.ai.documentintelligence.models import AnalyzeDocumentRequest, DocumentContentFormat
from azure.core.exceptions import ResourceNotFoundError
from azure.identity import DefaultAzureCredential, get_bearer_token_provider
from azure.search.documents import SearchClient
from azure.search.documents.indexes import SearchIndexClient
from azure.storage.blob import ContainerClient
from openai import OpenAI

from services.knowledge.chunking import Chunk, chunk_by_heading, chunk_fixed
from services.knowledge.llm import TOKEN_SCOPE
from services.knowledge.search_index import (
    STRATEGIES,
    Strategy,
    allowed_groups,
    build_index,
    embedding_text,
    index_name,
    to_search_documents,
)
from services.knowledge.settings import Settings
from services.knowledge.shields import SCOPE as SHIELDS_SCOPE
from services.knowledge.shields import PromptShields

CORPUS = Path(__file__).parent / "corpus"
LAYOUT_CACHE = CORPUS / "layout"
DEFAULT_CONTAINER = "https://stmeridiandocs6600.blob.core.windows.net/documents"


def chunk(strategy: Strategy, markdown: str) -> list[Chunk]:
    return chunk_fixed(markdown) if strategy == "fixed" else chunk_by_heading(markdown)


def upload_documents(container: ContainerClient, manifest: list[dict[str, Any]]) -> None:
    for meta in manifest:
        with (CORPUS / meta["file"]).open("rb") as f:
            container.upload_blob(
                meta["file"],
                f,
                overwrite=True,  # versioning is on: the previous copy is kept
                metadata={
                    "doc_id": meta["id"],
                    "version": str(meta["version"]),
                    "status": meta["status"],
                },
            )
    print(f"uploaded {len(manifest)} documents to {container.url}")


def layout_markdown(
    container: ContainerClient, di: DocumentIntelligenceClient, file: str, refresh: bool
) -> str:
    cached = LAYOUT_CACHE / f"{Path(file).stem}.md"
    if cached.exists() and not refresh:
        return cached.read_text(encoding="utf-8")
    data = container.download_blob(file).readall()
    poller = di.begin_analyze_document(
        "prebuilt-layout",
        AnalyzeDocumentRequest(bytes_source=data),
        output_content_format=DocumentContentFormat.MARKDOWN,
    )
    markdown = str(poller.result().content)
    cached.write_text(markdown, encoding="utf-8", newline="\n")
    return markdown


def recreate_index(indexes: SearchIndexClient, name: str, dimensions: int) -> None:
    try:
        indexes.delete_index(name)
    except ResourceNotFoundError:
        pass  # first run
    indexes.create_index(build_index(name, dimensions))


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--container-url", default=DEFAULT_CONTAINER)
    parser.add_argument("--refresh", action="store_true", help="re-run Document Intelligence")
    args = parser.parse_args()

    settings = Settings()  # type: ignore[call-arg]  # KA_AZURE_ENDPOINT, KA_SEARCH_ENDPOINT
    if not settings.search_endpoint:
        raise SystemExit("Set KA_SEARCH_ENDPOINT (terraform output search_endpoint)")
    manifest: list[dict[str, Any]] = json.loads((CORPUS / "manifest.json").read_text("utf-8"))
    # Check every document's audience maps to Entra groups BEFORE deleting any index.
    for meta in manifest:
        allowed_groups(meta["audience"], settings.group_ids)

    credential = DefaultAzureCredential()  # your `az login`: roles granted in rag.tf
    container = ContainerClient.from_container_url(args.container_url, credential=credential)
    di = DocumentIntelligenceClient(settings.azure_endpoint, credential)
    embedder = OpenAI(
        base_url=settings.azure_endpoint.rstrip("/") + "/openai/v1/",
        api_key=get_bearer_token_provider(credential, TOKEN_SCOPE),
    )
    indexes = SearchIndexClient(settings.search_endpoint, credential)
    shields = PromptShields(
        settings.azure_endpoint, lambda: credential.get_token(SHIELDS_SCOPE).token
    )

    upload_documents(container, manifest)
    LAYOUT_CACHE.mkdir(exist_ok=True)
    markdown = {
        m["file"]: layout_markdown(container, di, m["file"], args.refresh) for m in manifest
    }

    tokens = 0
    quarantined: list[str] = []
    for strategy in STRATEGIES:
        name = index_name(strategy)
        recreate_index(indexes, name, settings.embedding_dimensions)
        docs: list[dict[str, Any]] = []
        for meta in manifest:
            chunks = chunk(strategy, markdown[meta["file"]])
            # Prompt Shields: chunks with injected instructions never reach the index.
            # ShieldError (scan failed) stops the ingest: never index unscanned text.
            flags = shields.scan([c.text for c in chunks])
            for c, flagged in zip(chunks, flags, strict=True):
                if flagged:
                    quarantined.append(f"{name}/{meta['id']}#{c.index}: {c.text[:80]!r}")
            chunks = [c for c, flagged in zip(chunks, flags, strict=True) if not flagged]
            response = embedder.embeddings.create(
                model=settings.embedding_deployment,
                input=[embedding_text(meta["title"], c) for c in chunks],
                dimensions=settings.embedding_dimensions,
            )
            tokens += response.usage.total_tokens
            vectors = [d.embedding for d in response.data]
            docs.extend(to_search_documents(meta, chunks, vectors, settings.group_ids))
        with SearchClient(settings.search_endpoint, name, credential) as search:
            results = search.upload_documents(docs)
        failed = [r.key for r in results if not r.succeeded]
        if failed:
            raise SystemExit(f"{name}: {len(failed)} chunks failed to index: {failed}")
        print(f"{name}: {len(docs)} chunks from {len(manifest)} documents")
    shields.close()
    print(f"quarantined by Prompt Shields: {len(quarantined)} chunks")
    for q in quarantined:
        print(f"  {q}  -> tell the document owner")
    print(f"embedding tokens: {tokens:,} (about ${tokens * 0.13 / 1_000_000:.4f} at $0.13/1M)")


if __name__ == "__main__":
    main()
