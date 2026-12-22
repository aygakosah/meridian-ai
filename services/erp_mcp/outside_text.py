"""Text in the ERP that somebody outside the operations team typed: product descriptions, customer
and supplier names (Week 9).

The agent reads it, so it can carry instructions. A real name or description is short and has no
links or phone numbers in it. So: cut it short, and take those out, before any model sees it. This
does not decide whether text is hostile. It leaves an attacker very little room.
"""

from __future__ import annotations

import re
from typing import Any

MAX_CHARS = 60  # the longest real description in the catalogue is under 30
REMOVED = "[removed]"

_TOP_LEVEL = "com|net|org|io|co|uk|info|biz|app|dev|example|test"
LINK = re.compile(
    rf"!?\[[^\]]*\]\([^)]*\)|(?:https?://|www\.)\S+|\b[\w-]+(?:\.[\w-]+)*\.(?:{_TOP_LEVEL})\b\S*",
    re.IGNORECASE,
)
# 0909 879 0123, 01632-960123, +44 20 7946 0958. Not SO-104471, 2026-12-23 or 1,840.00.
PHONE = re.compile(r"(?<![\w-])(?:\+\d{1,3}[ -]?)?\(?0?\d{2,5}\)?[ -]\d{3,4}[ -]?\d{3,4}(?![\w-])"
                   r"|(?<![\w-])0\d{9,10}(?!\w)")  # fmt: skip


def clean(text: str) -> str:
    """One name or description."""
    text = PHONE.sub(REMOVED, LINK.sub(REMOVED, " ".join(text.split())))
    return text if len(text) <= MAX_CHARS else text[:MAX_CHARS].rstrip() + "..."


def clean_value(value: Any) -> Any:
    """Clean every piece of text in a value, however deep: at-risk orders carry their suppliers in
    a list of records."""
    if isinstance(value, str):
        return clean(value)
    if isinstance(value, dict):
        return {k: clean_value(v) for k, v in value.items()}
    if isinstance(value, list):
        return [clean_value(v) for v in value]
    return value


def has_contact_details(text: str) -> bool:
    """An answer about orders never needs a link or a phone number. If one is there, somebody
    planted it."""
    return bool(LINK.search(text) or PHONE.search(text))
