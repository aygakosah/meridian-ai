"""Ticket triage: the model classifies, code decides (docs/architecture/week2-triage.md).

Used by the /triage endpoint and by the offline eval (evals/run_triage.py), so both exercise
exactly the same path.
"""

import re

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


async def triage_email(
    client: ChatClient, prompt: Prompt, email: str
) -> ParsedResult[TicketTriage]:
    return await client.parse(system=prompt.text, user=wrap_email(email), schema=TicketTriage)
