"""Grounded answers: sources in the prompt, citations checked in code (Week 4).

The prompt asks for [S1]-style citations; this module checks them, as verify_order_id
checks order ids: a citation to a source we never sent is an invented citation.
"""

import re
from collections.abc import Callable

from services.knowledge.guard import Violation, check_answer
from services.knowledge.retrieval import Source

NOT_FOUND = "I couldn't find this in Meridian's documents."

# Stop a document or a question from closing our tags and posing as instructions.
_TAGS = re.compile(r"<\s*/?\s*(?:sources?|question)\b[^>]*>", re.IGNORECASE)
_BRACKETS = re.compile(r"\[([^\]]+)\]")
_SID = re.compile(r"\bS\d+\b")


def _strip_tags(text: str) -> str:
    return _TAGS.sub("[tag removed]", text)


def _attr(value: str) -> str:
    return value.replace('"', "'")


def build_user_message(sources: list[Source], question: str) -> str:
    blocks = [
        f'<source id="{s.sid}" title="{_attr(s.title)}" section="{_attr(s.section)}" '
        f'effective="{s.effective_date}">\n{_strip_tags(s.content)}\n</source>'
        for s in sources
    ]
    return (
        "<sources>\n"
        + "\n".join(blocks)
        + "\n</sources>\n\n<question>\n"
        + _strip_tags(question)
        + "\n</question>"
    )


def cited_ids(answer: str) -> list[str]:
    """[S1], [S1][S3] and [S1, S3], in order of first appearance. Ignores [placeholders]."""
    found: list[str] = []
    for group in _BRACKETS.findall(answer):
        for sid in _SID.findall(group):
            if sid not in found:
                found.append(sid)
    return found


def check_citations(answer: str, sources: list[Source]) -> list[Violation]:
    valid = {s.sid for s in sources}
    invented = [sid for sid in cited_ids(answer) if sid not in valid]
    if not invented:
        return []
    allowed = ", ".join(sorted(valid)) or "none"
    return [
        Violation(
            "invented_citation",
            f"cite only the sources provided ({allowed}); remove {', '.join(invented)}",
        )
    ]


def cited_sources(answer: str, sources: list[Source]) -> list[Source]:
    by_id = {s.sid: s for s in sources}
    return [by_id[sid] for sid in cited_ids(answer) if sid in by_id]


_CITED_SENTENCE = re.compile(r"\[\s*S\d+")


def grounded_checks(question: str, sources: list[Source]) -> Callable[[str], list[Violation]]:
    """The /ask guard, adjusted for sources, plus the citation check.

    typical_figure is skipped for cited sentences: "Standard stock ... 30 days [S1]" quotes
    the policy; the same sentence without a citation is still a made-up figure.
    """

    def check(answer: str) -> list[Violation]:
        found = [
            v
            for v in check_answer(question, answer)
            if not (v.code == "typical_figure" and _CITED_SENTENCE.search(v.detail))
        ]
        return found + check_citations(answer, sources)

    return check
