"""Run Document Intelligence layout on the built corpus and save its markdown as test fixtures.

    uv run python -m data.generate.build_corpus      # first: Markdown sources -> DOCX
    uv run python -m data.generate.capture_layout    # then: DOCX -> layout markdown (az login)

Why fixtures: chunking is tested against what the service really returns (tables come back
as HTML <table>, headings one level deeper than the source), not against what we assume.
Re-run only when the corpus changes. Cost: DOCX is billed per 3,000 characters (~1p each);
the corpus is 8 "pages" (every document is under 3,000 characters), about 8p.
"""

import argparse
import os
from pathlib import Path

from azure.ai.documentintelligence import DocumentIntelligenceClient
from azure.ai.documentintelligence.models import AnalyzeDocumentRequest, DocumentContentFormat
from azure.identity import DefaultAzureCredential

CORPUS = Path(__file__).resolve().parents[1] / "corpus"
FIXTURES = Path(__file__).resolve().parents[2] / "tests" / "fixtures" / "layout"
DEFAULT_ENDPOINT = "https://ais-meridian-dev-6600.cognitiveservices.azure.com"


def analyse(client: DocumentIntelligenceClient, path: Path) -> str:
    poller = client.begin_analyze_document(
        "prebuilt-layout",
        AnalyzeDocumentRequest(bytes_source=path.read_bytes()),
        output_content_format=DocumentContentFormat.MARKDOWN,
    )
    return str(poller.result().content)


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--endpoint", default=os.environ.get("KA_DI_ENDPOINT", DEFAULT_ENDPOINT))
    args = parser.parse_args()

    FIXTURES.mkdir(parents=True, exist_ok=True)
    client = DocumentIntelligenceClient(args.endpoint, DefaultAzureCredential())  # keyless
    with client:
        for path in sorted(CORPUS.glob("*.docx")):
            markdown = analyse(client, path)
            out = FIXTURES / f"{path.stem}.md"
            out.write_text(markdown, encoding="utf-8", newline="\n")
            print(f"  {out.name:<40} {len(markdown):>6} chars")


if __name__ == "__main__":
    main()
