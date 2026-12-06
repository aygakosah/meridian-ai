"""Acceptance tests for services/knowledge/chunking.py (Week 4, task 1).

Fixtures in tests/fixtures/layout/ are real Document Intelligence output for the synthetic
corpus (data/generate/capture_layout.py), so these tests check what the service returns.
"""

import re
from pathlib import Path

import pytest

from services.knowledge.chunking import Chunk, chunk_by_heading, chunk_fixed

FIXTURES = Path(__file__).parents[1] / "fixtures" / "layout"
DOCUMENTS = sorted(FIXTURES.glob("*.md"))


def load(name: str) -> str:
    return (FIXTURES / f"{name}.md").read_text(encoding="utf-8")


def find(chunks: list[Chunk], needle: str) -> Chunk:
    matches = [c for c in chunks if needle in c.text]
    assert matches, f"no chunk contains {needle!r}"
    return matches[0]


def test_fixtures_exist() -> None:
    assert len(DOCUMENTS) == 8


# --- chunk_fixed -----------------------------------------------------------------------------


@pytest.mark.parametrize(("size", "overlap"), [(0, 0), (-5, 0), (100, -1), (100, 100), (100, 150)])
def test_fixed_rejects_bad_settings(size: int, overlap: int) -> None:
    with pytest.raises(ValueError):
        chunk_fixed("some text", size=size, overlap=overlap)


def test_fixed_empty_input() -> None:
    assert chunk_fixed("") == []


def test_fixed_short_input_is_one_chunk() -> None:
    assert chunk_fixed("hello", size=10, overlap=2) == [Chunk("hello", (), 0)]


def test_fixed_small_example() -> None:
    chunks = chunk_fixed("abcdefghij", size=4, overlap=1)
    assert [c.text for c in chunks] == ["abcd", "defg", "ghij"]
    assert [c.index for c in chunks] == [0, 1, 2]


@pytest.mark.parametrize("path", DOCUMENTS, ids=lambda p: p.stem)
def test_fixed_properties_on_real_documents(path: Path) -> None:
    text = path.read_text(encoding="utf-8")
    chunks = chunk_fixed(text, size=500, overlap=50)
    assert all(len(c.text) == 500 for c in chunks[:-1])
    assert 0 < len(chunks[-1].text) <= 500
    for prev, nxt in zip(chunks, chunks[1:], strict=False):
        assert nxt.text.startswith(prev.text[-50:])
    rebuilt = chunks[0].text + "".join(c.text[50:] for c in chunks[1:])
    assert rebuilt == text
    assert all(c.heading_path == () for c in chunks)
    assert [c.index for c in chunks] == list(range(len(chunks)))


def test_fixed_cuts_tables_which_is_why_we_compare() -> None:
    """Documents the weakness, not a requirement: fixed chunking splits the returns table."""
    chunks = chunk_fixed(load("returns-policy-v3"), size=500, overlap=50)
    assert any(c.text.count("<table>") != c.text.count("</table>") for c in chunks)


# --- chunk_by_heading: small examples -----------------------------------------------------------


def test_heading_path_follows_levels_and_drops_repeated_title() -> None:
    md = "# Policy\n\n## Policy\n\n### Windows\n\nThirty days.\n\n### Credits\n\nFive days.\n"
    chunks = chunk_by_heading(md)
    assert chunks == [
        Chunk("Thirty days.", ("Policy", "Windows"), 0),
        Chunk("Five days.", ("Policy", "Credits"), 1),
    ]


def test_heading_path_pops_back_up_a_level() -> None:
    md = "# A\n\n## B\n\n### C\n\nunder c\n\n## D\n\nunder d\n"
    paths = [c.heading_path for c in chunk_by_heading(md)]
    assert paths == [("A", "B", "C"), ("A", "D")]


def test_text_before_first_heading() -> None:
    chunks = chunk_by_heading("Preamble.\n\n# A\n\nBody.\n")
    assert chunks[0] == Chunk("Preamble.", (), 0)
    assert chunks[1].heading_path == ("A",)


def test_hash_without_space_is_not_a_heading() -> None:
    chunks = chunk_by_heading("# A\n\n#hashtag is text\n")
    assert chunks == [Chunk("#hashtag is text", ("A",), 0)]


def test_long_section_splits_at_paragraphs() -> None:
    paragraphs = [f"Paragraph {i} " + "x" * 580 for i in range(3)]
    md = "# A\n\n" + "\n\n".join(paragraphs) + "\n"
    chunks = chunk_by_heading(md, max_chars=1000)
    assert len(chunks) >= 2
    assert all(len(c.text) <= 1000 for c in chunks)
    assert all(c.heading_path == ("A",) for c in chunks)
    for p in paragraphs:  # every paragraph whole, in exactly one chunk
        assert sum(p in c.text for c in chunks) == 1


def test_oversized_table_stays_whole() -> None:
    rows = "\n".join(f"<tr>\n<td>row {i}</td>\n<td>{'y' * 50}</td>\n</tr>" for i in range(40))
    md = f"# A\n\nIntro.\n\n<table>\n{rows}\n</table>\n\nAfter.\n"
    chunks = chunk_by_heading(md, max_chars=500)
    tables = [c for c in chunks if "<table>" in c.text]
    assert len(tables) == 1
    assert "</table>" in tables[0].text and "row 39" in tables[0].text


# --- chunk_by_heading: real documents ---------------------------------------------------------


def test_returns_table_stays_with_its_section() -> None:
    chunks = chunk_by_heading(load("returns-policy-v3"))
    clearance = find(chunks, "Clearance and end-of-line items")
    assert clearance.heading_path == ("Customer Returns Policy", "Return windows")
    assert "14 days" in clearance.text  # the row's answer is in the same chunk as its label


def test_service_credit_cap_is_findable() -> None:
    chunk = find(chunk_by_heading(load("delivery-and-service-levels")), "capped at 10%")
    assert chunk.heading_path[-1] == "Service credits for key trade accounts"


_HEADING = re.compile(r"^#{1,6} ")


@pytest.mark.parametrize("path", DOCUMENTS, ids=lambda p: p.stem)
def test_heading_properties_on_real_documents(path: Path) -> None:
    text = path.read_text(encoding="utf-8")
    chunks = chunk_by_heading(text, max_chars=1500)
    assert chunks
    assert [c.index for c in chunks] == list(range(len(chunks)))
    for c in chunks:
        assert c.text and c.text == c.text.strip()
        assert c.text.count("<table>") == c.text.count("</table>")
        assert not any(_HEADING.match(line) for line in c.text.splitlines())
        assert len(c.heading_path) >= 1
        assert len(set(c.heading_path)) == len(c.heading_path)  # repeated title dropped
    for line in text.splitlines():  # nothing lost
        if line.strip() and not _HEADING.match(line):
            assert any(line.strip() in c.text for c in chunks), line
