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

import re
from dataclasses import dataclass

_HEADING = re.compile(r"^(#{1,6}) (.+)$")  # one space after the hashes: "#hashtag" is text
_SEPARATOR = "\n\n"  # between blocks in a chunk: counts towards max_chars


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
    if size <= 0 or overlap < 0 or overlap >= size:
        raise ValueError(f"invalid size {size} or overlap {overlap}")
    chunks: list[Chunk] = []
    for start in range(0, len(markdown), size - overlap):
        chunks.append(
            Chunk(text=markdown[start : start + size], heading_path=(), index=len(chunks))
        )
        if start + size >= len(markdown):
            break  # this chunk reached the end: anything after would sit inside its overlap
    return chunks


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
    chunks: list[Chunk] = []
    stack: list[tuple[int, str]] = []  # (level, title) of the headings above the current line
    section: list[str] = []  # body lines of the current section

    def flush() -> None:
        """Close the current section: its lines become one or more chunks."""
        for text in _pack(_blocks(section), max_chars):
            chunks.append(Chunk(text=text, heading_path=_path(stack), index=len(chunks)))
        section.clear()

    for line in markdown.splitlines():
        if m := _HEADING.match(line):
            flush()  # a new heading ends the previous section
            level, title = len(m.group(1)), m.group(2).strip()
            stack = [(lv, t) for lv, t in stack if lv < level] + [(level, title)]
        else:
            section.append(line)
    flush()
    return chunks


def _path(stack: list[tuple[int, str]]) -> tuple[str, ...]:
    """Titles from the stack, dropping one that repeats its parent ("# Title" + "## Title")."""
    path: list[str] = []
    for _, title in stack:
        if not path or path[-1] != title:
            path.append(title)
    return tuple(path)


def _blocks(lines: list[str]) -> list[str]:
    """Paragraphs separated by blank lines; a <table>...</table> is always one block."""
    blocks: list[str] = []
    current: list[str] = []
    in_table = False
    for line in lines:
        if "<table" in line:
            in_table = True
        if "</table>" in line:
            in_table = False
        if line.strip() or in_table:
            current.append(line)
        elif current:  # blank line outside a table ends the block
            blocks.append("\n".join(current).strip())
            current = []
    if current:
        blocks.append("\n".join(current).strip())
    return [b for b in blocks if b]


def _pack(blocks: list[str], max_chars: int) -> list[str]:
    """Join blocks into chunks of at most max_chars; a block over max_chars stays whole."""
    chunks: list[str] = []
    current = ""
    for block in blocks:
        if current and len(current) + len(_SEPARATOR) + len(block) > max_chars:
            chunks.append(current)
            current = block
        else:
            current = f"{current}{_SEPARATOR}{block}" if current else block
    if current:
        chunks.append(current)
    return chunks
