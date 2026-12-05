"""Model router v1: decide which model answers a question (docs/architecture/week3-router.md).

Rules only (no model call): free, instant and explainable. Default is the small model;
a question goes to the strong model only if it shows a signal of real difficulty:

1. It asks for writing: draft, write, reply, rewrite, compose (word match, not substring).
2. It asks for a calculation AND gives figures (a digit beyond an order ID). "How do I
   calculate OTIF?" is a definition question, so it stays small.
3. It asks 3+ questions at once.
4. It is long (> LONG_CHARS): long questions usually carry context to reason over.

Punctuation is NOT a signal: staff type "where is SO-104233" without a question mark.
Thresholds are v1 guesses; tune them with the golden set (difficulty labels), not by feel.
"""

import re
from dataclasses import dataclass
from typing import Literal

Route = Literal["small", "strong"]

LONG_CHARS = 300
MIN_QUESTIONS = 3

_WRITING = re.compile(r"\b(draft|write|reply|rewrite|compose)\b", re.IGNORECASE)
_CALCULATION = re.compile(r"\b(calculate|how many|how much|percentage|total)\b", re.IGNORECASE)
_ORDER_ID = re.compile(r"\bSO-\d{6}\b", re.IGNORECASE)
_DIGIT = re.compile(r"\d")


@dataclass(frozen=True)
class RouteDecision:
    route: Route
    reason: str  # short, human-readable, safe to log (no question text)


def route_question(question: str) -> RouteDecision:
    signals: list[str] = []
    if _WRITING.search(question):
        signals.append("asks for writing")
    if _CALCULATION.search(question) and _DIGIT.search(_ORDER_ID.sub("", question)):
        signals.append("calculation with figures")
    if question.count("?") >= MIN_QUESTIONS:
        signals.append("multiple questions")
    if len(question) > LONG_CHARS:
        signals.append(f"long (>{LONG_CHARS} chars)")

    if signals:
        return RouteDecision(route="strong", reason="; ".join(signals))
    return RouteDecision(route="small", reason="Default route: no difficulty signals")
