"""Split Document Intelligence layout markdown into chunks for embedding (Week 4).

Two strategies, compared later with a retrieval eval (recall@k):
  - chunk_fixed:      every `size` characters, with `overlap`. Ignores structure (the baseline).
  - chunk_by_heading: one chunk per section; splits a long section at paragraph boundaries;
                      never splits inside a <table>.

What the input really looks like (tests/fixtures/layout/, captured 2026-12-06):
  - headings are `#`..`###`, one level deeper than the source, and the document title appears
    twice in a row (`# Title` then `## Title`)
  - tables are HTML <table>...</table> blocks spanning many lines
  - paragraphs are separated by blank lines; list markers (1., -) are lost

Sizes are in characters, not tokens: simpler, no tokenizer needed. Roughly 4 characters per
token in English, so 800 characters ≈ 200 tokens.
"""

from dataclasses import dataclass


@dataclass(frozen=True)
class Chunk:
    text: str  # body text only: no heading lines (heading_path carries them)
    heading_path: tuple[str, ...]  # ("Returns Policy", "Return windows"); () for fixed
    index: int  # 0, 1, 2... position in the document


def chunk_fixed(markdown: str, size: int = 800, overlap: int = 100) -> list[Chunk]:
    """Slice the raw text every `size - overlap` characters.

    Rules (tests/unit/test_chunking.py):
      - ValueError if size <= 0, overlap < 0 or overlap >= size
      - empty input -> []
      - every chunk is exactly `size` characters except possibly the last
      - each chunk starts with the last `overlap` characters of the previous one
      - no stripping: joining chunk 0 + every later chunk minus its first `overlap`
        characters gives back the input exactly
      - heading_path is () and index counts from 0
    """
    raise NotImplementedError("Learner: write this (Week 4 task 1a)")


def chunk_by_heading(markdown: str, max_chars: int = 1500) -> list[Chunk]:
    """One chunk per section, keeping tables whole.

    Rules (tests/unit/test_chunking.py):
      - a heading is a line starting with 1-6 '#' then a space
      - heading_path is the stack of headings above the text, by level (a `###` under a `##`
        under a `#`); a heading with the same text as its parent is dropped, so
        "# Title" + "## Title" + "### Return windows" -> ("Title", "Return windows")
      - chunk text excludes heading lines, is stripped, and is never empty (a heading with
        nothing under it produces no chunk)
      - a <table>...</table> block is never split across chunks
      - a section longer than max_chars is split at blank-line paragraph boundaries into
        pieces of at most max_chars, each with the same heading_path; a single paragraph or
        table longer than max_chars stays whole (oversize is allowed, cutting it is not)
      - text before the first heading gets heading_path ()
      - index counts from 0 across the whole document
    """
    raise NotImplementedError("Learner: write this (Week 4 task 1b)")
