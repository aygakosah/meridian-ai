"""Build the synthetic Meridian document set: Markdown sources → DOCX + manifest.

    uv run python -m data.generate.build_corpus

Sources: data/generate/corpus/*.md (fictional, hand-written, front matter = metadata).
Output:  data/corpus/<name>.docx and data/corpus/manifest.json (git-ignored: rebuild anytime).
DOCX, not Markdown, so ingestion has to handle a real document format via Document
Intelligence, as it would with Meridian's SharePoint. Deterministic: same input, same output.
"""

import json
import re
from pathlib import Path
from typing import Any

from docx import Document
from docx.document import Document as DocxDocument

SOURCE = Path(__file__).parent / "corpus"
OUTPUT = Path(__file__).resolve().parents[1] / "corpus"

_FRONT_MATTER = re.compile(r"\A---\n(.*?)\n---\n", re.DOTALL)
_NUMBERED = re.compile(r"^\d+\.\s+")


def parse(path: Path) -> tuple[dict[str, Any], str]:
    text = path.read_text(encoding="utf-8")
    match = _FRONT_MATTER.match(text)
    if not match:
        raise ValueError(f"{path.name}: missing front matter")
    meta: dict[str, Any] = {}
    for line in match.group(1).splitlines():
        key, _, value = line.partition(":")
        meta[key.strip()] = value.strip()
    meta["version"] = int(meta["version"])
    meta["audience"] = [a.strip() for a in meta["audience"].split(",")]
    return meta, text[match.end() :]


def _add_table(doc: DocxDocument, rows: list[str]) -> None:
    cells = [[c.strip() for c in row.strip().strip("|").split("|")] for row in rows]
    cells = [r for r in cells if not all(set(c) <= {"-", ":", " "} for c in r)]  # drop |---|
    table = doc.add_table(rows=len(cells), cols=len(cells[0]))
    table.style = "Table Grid"
    for r, row in enumerate(cells):
        for c, value in enumerate(row):
            table.cell(r, c).text = value
            if r == 0:
                for run in table.cell(r, c).paragraphs[0].runs:
                    run.bold = True


def to_docx(meta: dict[str, Any], body: str, out: Path) -> None:
    doc = Document()
    doc.core_properties.title = meta["title"]  # also visible in File > Properties
    lines = body.splitlines()
    i = 0
    while i < len(lines):
        line = lines[i]
        if line.startswith("|"):
            block = []
            while i < len(lines) and lines[i].startswith("|"):
                block.append(lines[i])
                i += 1
            _add_table(doc, block)
            continue
        if line.startswith("#"):
            level = len(line) - len(line.lstrip("#"))
            doc.add_heading(line.lstrip("#").strip(), level=min(level, 3))
        elif line.startswith("- "):
            doc.add_paragraph(line[2:], style="List Bullet")
        elif _NUMBERED.match(line):
            doc.add_paragraph(_NUMBERED.sub("", line), style="List Number")
        elif line.strip():
            doc.add_paragraph(line)
        i += 1
    doc.save(str(out))


def main() -> None:
    OUTPUT.mkdir(parents=True, exist_ok=True)
    manifest = []
    for path in sorted(SOURCE.glob("*.md")):
        meta, body = parse(path)
        out = OUTPUT / f"{path.stem}.docx"
        to_docx(meta, body, out)
        manifest.append(meta | {"file": out.name})
        print(f"  {out.name:<40} {meta['id']} v{meta['version']} ({meta['status']})")
    (OUTPUT / "manifest.json").write_text(json.dumps(manifest, indent=2), encoding="utf-8")
    print(f"{len(manifest)} documents written to {OUTPUT}")


if __name__ == "__main__":
    main()
