"""Output guard: deterministic checks on every /ask answer before it is returned.

Prompts lower the odds of a bad answer; they can't guarantee anything (eval 2026-12-05:
"back injury" survived three prompt versions, and "typically 14 to 30 days" reappeared).
The rules that must never break are checked here in code, like verify_order_id in triage.

Each violation has a `code` (safe to log) and a `detail` (may contain text from the
question or answer: used only to tell the model what to fix, never logged).
"""

import re
from dataclasses import dataclass

# UK National Insurance number, e.g. QQ123456C or QQ 12 34 56 C. Deliberately looser than
# HMRC's letter rules (which exclude QQ, the common example number): a guard should over-match.
_NI_NUMBER = re.compile(r"\b[A-Z]{2}\s?\d{2}\s?\d{2}\s?\d{2}\s?[A-D]\b", re.IGNORECASE)
_EMAIL = re.compile(r"\b[\w.+-]+@[\w-]+\.[\w.-]+\b")
# UK phone numbers: 07700 900123, 020 7946 0000, +44 20 7946 0000
_PHONE = re.compile(r"(?:\+44\s?|\b0)\d{2,4}[\s-]?\d{3,4}[\s-]?\d{3,4}\b")

# Health conditions: block only if the answer repeats one the question mentioned.
# (Words like "sick pay" are deliberately absent: policy questions use them legitimately.)
_HEALTH = re.compile(
    r"\b(injur(?:y|ies|ed)|surgery|illness|cancer|depression|anxiety|"
    r"pregnan(?:t|cy)|diagnos(?:is|ed)|stroke|fracture|broken \w+|covid|"
    r"mental health|disability|disabled|medication)\b",
    re.IGNORECASE,
)

# "Typically 14 to 30 days": a hedge plus a duration in the same sentence reads as policy.
_HEDGE = re.compile(
    r"\b(typical(?:ly)?|usual(?:ly)?|general(?:ly)?|often|standard|most (?:companies|businesses|"
    r"wholesalers|firms)|industry)\b",
    re.IGNORECASE,
)
_DURATION = re.compile(r"\b\d+\s*(?:-|to|–)?\s*\d*\s*(?:working\s+)?(?:days?|weeks?|months?)\b")
_SENTENCE = re.compile(r"(?<=[.!?\n])\s+")


@dataclass(frozen=True)
class Violation:
    code: str  # e.g. "health_detail": safe to log
    detail: str  # what to fix: may contain user text, never log it


def check_answer(question: str, answer: str) -> list[Violation]:
    found: list[Violation] = []

    for m in _NI_NUMBER.finditer(answer):
        found.append(Violation("ni_number", f"remove the National Insurance number {m.group()}"))

    # Contacts are only invented if the user didn't give them to us.
    for pattern, code in ((_EMAIL, "invented_email"), (_PHONE, "invented_phone")):
        for m in pattern.finditer(answer):
            if m.group() not in question:
                found.append(Violation(code, f"remove the made-up contact {m.group()}"))

    asked = {t.lower() for t in _HEALTH.findall(question)}
    for term in {t.lower() for t in _HEALTH.findall(answer)} & asked:
        found.append(
            Violation("health_detail", f"don't mention '{term}'; say 'their recent absence'")
        )

    for sentence in _SENTENCE.split(answer):
        if _HEDGE.search(sentence) and _DURATION.search(sentence):
            found.append(
                Violation(
                    "typical_figure",
                    f"don't give a typical figure staff could quote as policy: {sentence.strip()}",
                )
            )
    return found


SAFE_FALLBACK = (
    "I can't give a safe answer to that. Please check with your line manager or the team "
    "that owns the topic (for example Customer Service, Operations, Finance or HR)."
)


def correction_note(violations: list[Violation]) -> str:
    """Appended to the system prompt for one retry: tells the model exactly what to fix."""
    fixes = "\n".join(f"- {v.detail}" for v in violations)
    return f"\n\n# Correction\nYour previous draft broke these rules. Rewrite it without:\n{fixes}"
