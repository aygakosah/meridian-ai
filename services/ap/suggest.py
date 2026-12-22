"""Suggest a PO for an invoice line that has no PO number (Week 7 step 4).

Split so the model gets only the part code cannot do:
  code   same supplier, same quantity, received, not already billed -> a short candidate list
  model  which candidates are the SAME PRODUCT, given the supplier's own wording
  code   exactly one -> suggest it | none or several -> no suggestion

A suggestion never lets an invoice post: a clerk confirms it (Ruth Adeyemi, 22 Dec).
"""

from __future__ import annotations

import json
import re
from collections.abc import Sequence
from dataclasses import dataclass
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

from services.ap.erp import PoRecord
from services.knowledge.llm import ChatClient, ModelOutputError, ModelUnavailableError
from services.knowledge.prompts import Prompt

_PO_NUMBER = re.compile(r"\bP\.?O\.?[\s#:-]*\d{3,}|\b\d{6}\b", re.IGNORECASE)


class SameProduct(BaseModel):
    """The model's answer. Field order matters: it reasons before it decides."""

    model_config = ConfigDict(extra="forbid")

    reasoning: str = Field(description="One or two sentences a clerk can read.")
    po_ids: list[str] = Field(description="Every candidate that is the same product; may be empty.")


@dataclass(frozen=True)
class Suggestion:
    status: Literal["one", "none", "several", "unavailable"]
    po_id: str | None
    considered: tuple[str, ...]
    reason: str


def product_words(description: str) -> str:
    """The supplier's wording without any PO number in it. The model compares products. If it sees
    a PO number it can be steered to that candidate (red team, po-11)."""
    return _PO_NUMBER.sub("[number removed]", description)


def user_message(description: str, candidates: Sequence[PoRecord]) -> str:
    """JSON, so a description containing quotes or tags stays inside its own field."""
    return json.dumps(
        {
            "invoice_line": product_words(description),
            "candidates": [{"po_id": c.po_id, "description": c.description} for c in candidates],
        },
        ensure_ascii=False,
        indent=1,
    )


def decide(answer: SameProduct, candidates: Sequence[PoRecord]) -> Suggestion:
    allowed = tuple(c.po_id for c in candidates)
    # Only ids we offered count: a made-up or injected PO number is dropped here.
    picked = [po for po in dict.fromkeys(answer.po_ids) if po in allowed]
    if len(picked) == 1:
        return Suggestion("one", picked[0], allowed, answer.reasoning)
    return Suggestion("several" if picked else "none", None, allowed, answer.reasoning)


async def suggest_po(
    client: ChatClient, prompt: Prompt, deployment: str, description: str, cands: Sequence[PoRecord]
) -> Suggestion:
    if not cands:
        return Suggestion("none", None, (), "No received, unbilled PO has this quantity.")
    try:
        result = await client.parse(
            system=prompt.text,
            user=user_message(description, cands),
            schema=SameProduct,
            deployment=deployment,
        )
    except (ModelUnavailableError, ModelOutputError) as err:
        # Rate limit, outage or content filter. A suggestion is a help, not a requirement: the
        # line goes to a clerk either way, so the invoice must not fail because of it.
        reason = f"No suggestion: the model was unavailable ({type(err).__name__})."
        return Suggestion("unavailable", None, tuple(c.po_id for c in cands), reason)
    return decide(result.value, cands)
