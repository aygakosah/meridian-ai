"""Ticket triage: the model classifies, code decides (docs/architecture/week2-triage.md).

Used by the /triage endpoint and by the offline eval (evals/run_triage.py), so both exercise
exactly the same path.
"""

import re
from dataclasses import replace

from services.knowledge.llm import ChatClient, ParsedResult
from services.knowledge.prompts import Prompt
from services.knowledge.triage_schema import Category, TicketTriage

# Routing lives in code, not in the prompt: ops can change it without re-running evals,
# and it's tested without a model. (Team names are placeholders until Tom confirms them.)
TEAM_BY_CATEGORY: dict[Category, str] = {
    "late_delivery": "transport",
    "damaged_goods": "warehouse",
    "wrong_item": "warehouse",
    "invoice_query": "accounts_receivable",
    "return_request": "customer_service",
    "other": "customer_service",
}

_EMAIL_TAG = re.compile(r"<\s*/?\s*email\s*>", re.IGNORECASE)


def wrap_email(text: str) -> str:
    """Put the email inside <email> tags, removing any tags the sender typed themselves,
    so an email can't 'close' the data block and pose as instructions."""
    return f"<email>\n{_EMAIL_TAG.sub('[tag removed]', text)}\n</email>"


def route(triage: TicketTriage) -> str:
    return TEAM_BY_CATEGORY[triage.category]


def verify_order_id(triage: TicketTriage, email: str) -> TicketTriage:
    """Keep order_id only if it appears in the email exactly as returned.

    The schema checks the *format*; it can't check the ID was copied rather than
    reformatted or invented (eval case tri-016: "so-104999" came back as "SO-104999").
    A wrong ID means acting on someone else's order, so code enforces this, not the prompt.
    """
    if triage.order_id is not None and triage.order_id not in email:
        return triage.model_copy(update={"order_id": None})
    return triage


async def triage_email(
    client: ChatClient, prompt: Prompt, email: str
) -> ParsedResult[TicketTriage]:
    result = await client.parse(system=prompt.text, user=wrap_email(email), schema=TicketTriage)
    return replace(result, value=verify_order_id(result.value, email))
