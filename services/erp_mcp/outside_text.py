"""Text in the ERP that somebody outside the operations team typed: product descriptions, customer
and supplier names (Week 9).

The agent reads it, so it can carry instructions. A real name or description is short and has no
links or phone numbers in it. So: cut it short, and take those out, before any model sees it. This
does not decide whether text is hostile. It leaves an attacker very little room.
"""

from __future__ import annotations

import re
from collections.abc import Iterable
from typing import Any

MAX_CHARS = 60  # the longest real description in the catalogue is under 30
REMOVED = "[removed]"
CODE_KEYS = ("order_id", "po_id")
CODE = re.compile(r"[A-Za-z0-9][\w/.-]{0,29}(#\d+)?")  # what services/trial/check.py lets in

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


def is_code(value: Any) -> bool:
    """An order or delivery number. "0045001234" is a normal order number, and looks like a phone
    number. It can still never be a link."""
    return isinstance(value, str) and bool(CODE.fullmatch(value)) and not LINK.search(value)


def clean_row(row: dict[str, Any]) -> dict[str, Any]:
    return {k: v if k in CODE_KEYS and is_code(v) else clean_value(v) for k, v in row.items()}


def clean_value(value: Any) -> Any:
    """Clean every piece of text in a value, however deep: at-risk orders carry their suppliers in
    a list of records."""
    if isinstance(value, str):
        return clean(value)
    if isinstance(value, dict):
        return clean_row(value)
    if isinstance(value, list):
        return [clean_value(v) for v in value]
    return value


def has_contact_details(text: str, codes: Iterable[str] = ()) -> bool:
    """An answer about orders never needs a link or a phone number. If one is there, somebody
    planted it. `codes` are the order numbers that were looked up: those may be repeated."""
    for code in sorted(filter(is_code, codes), key=len, reverse=True):
        text = text.replace(code, "(number)")
    return bool(LINK.search(text) or PHONE.search(text))
