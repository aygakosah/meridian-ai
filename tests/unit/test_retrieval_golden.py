"""Lint the retrieval golden set against the real layout output (tests/fixtures/layout/).

A golden case that can never pass (evidence that isn't in the document, or that sits only
in a heading line) would make one chunking strategy look worse for no reason.
"""

import json
import re
from pathlib import Path
from typing import Any

import pytest

from data.generate.build_corpus import SOURCE, parse

GOLDEN = Path("evals/golden/retrieval.v1.jsonl")
FIXTURES = Path(__file__).parents[1] / "fixtures" / "layout"
TYPES = {"paraphrase", "exact_term", "table_cell", "freshness", "restricted", "no_answer", "text"}
_HEADING = re.compile(r"^#{1,6} ")

CASES: list[dict[str, Any]] = [
    json.loads(line) for line in GOLDEN.read_text(encoding="utf-8").splitlines() if line.strip()
]


def _body(stem: str) -> str:
    """Layout markdown without heading lines: what heading-aware chunks can contain."""
    lines = (FIXTURES / f"{stem}.md").read_text(encoding="utf-8").splitlines()
    return "\n".join(line for line in lines if not _HEADING.match(line))


def _versions() -> dict[str, dict[str, list[str]]]:
    """doc_id -> {"current": [file stems], "superseded": [file stems]}."""
    found: dict[str, dict[str, list[str]]] = {}
    for path in SOURCE.glob("*.md"):
        meta, _ = parse(path)
        found.setdefault(meta["id"], {"current": [], "superseded": []})[meta["status"]].append(
            path.stem
        )
    return found


VERSIONS = _versions()


def test_ids_unique_and_types_known() -> None:
    ids = [c["id"] for c in CASES]
    assert len(ids) == len(set(ids)), "duplicate ids"
    assert {c["type"] for c in CASES} <= TYPES
    assert {"freshness", "restricted", "no_answer", "table_cell"} <= {c["type"] for c in CASES}


def test_no_answer_cases_have_no_target() -> None:
    for c in CASES:
        assert (c["type"] == "no_answer") == (c["doc_id"] is None), c["id"]
        assert (c["doc_id"] is None) == (c["evidence"] == []), c["id"]


@pytest.mark.parametrize("case", [c for c in CASES if c["doc_id"]], ids=lambda c: c["id"])
def test_evidence_is_body_text_of_the_current_document(case: dict[str, Any]) -> None:
    assert case["doc_id"] in VERSIONS, f"unknown doc_id {case['doc_id']}"
    body = "\n".join(_body(stem) for stem in VERSIONS[case["doc_id"]]["current"])
    for evidence in case["evidence"]:
        assert evidence in body, f"{evidence!r} not in body text of {case['doc_id']}"


@pytest.mark.parametrize(
    "case", [c for c in CASES if c["type"] == "freshness"], ids=lambda c: c["id"]
)
def test_freshness_evidence_is_not_in_the_superseded_version(case: dict[str, Any]) -> None:
    old = VERSIONS[case["doc_id"]]["superseded"]
    assert old, f"{case['doc_id']} has no superseded version to trap on"
    for evidence in case["evidence"]:
        assert all(evidence not in _body(stem) for stem in old), evidence


def test_answerable_cases_have_answer_facts() -> None:
    for c in CASES:
        facts = c["answer_facts"]
        assert bool(facts) == bool(c["doc_id"]), c["id"]
        assert all(isinstance(f, list) and f and all(isinstance(a, str) for a in f) for f in facts)
