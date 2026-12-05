"""Acceptance tests for the ticket triage contract. Make these pass; don't edit them."""

from typing import Any

import pytest
from pydantic import ValidationError

from services.knowledge.prompts import load_prompt
from services.knowledge.triage_schema import TicketTriage

CATEGORIES = [
    "late_delivery",
    "damaged_goods",
    "wrong_item",
    "invoice_query",
    "return_request",
    "other",
]
FIELDS = {"category", "urgency", "order_id", "summary", "needs_human"}


def valid(**overrides: Any) -> dict[str, Any]:
    data: dict[str, Any] = {
        "category": "late_delivery",
        "urgency": "high",
        "order_id": "SO-104233",
        "summary": "Customer's pallet of packaging was due Monday and has not arrived.",
        "needs_human": False,
    }
    return data | overrides


def test_valid_ticket_parses() -> None:
    t = TicketTriage.model_validate(valid())
    assert t.category == "late_delivery"
    assert t.order_id == "SO-104233"


@pytest.mark.parametrize("category", CATEGORIES)
def test_every_category_accepted(category: str) -> None:
    TicketTriage.model_validate(valid(category=category))


@pytest.mark.parametrize(
    "bad",
    [
        {"category": "refund"},
        {"urgency": "critical"},
        {"order_id": "104233"},
        {"order_id": "SO-1042"},
        {"order_id": "so-104233"},
        {"summary": ""},
        {"summary": "x" * 201},
        {"sentiment": "angry"},  # extra field
    ],
)
def test_invalid_values_rejected(bad: dict[str, Any]) -> None:
    with pytest.raises(ValidationError):
        TicketTriage.model_validate(valid(**bad))


def test_order_id_may_be_null() -> None:
    assert TicketTriage.model_validate(valid(order_id=None)).order_id is None


def test_schema_is_strict_mode_compatible() -> None:
    schema = TicketTriage.model_json_schema()
    assert set(schema["properties"]) == FIELDS
    assert set(schema["required"]) == FIELDS, "strict mode: every field required, no defaults"
    assert schema.get("additionalProperties") is False, "strict mode: forbid extra fields"
    for name in FIELDS:
        assert schema["properties"][name].get("description"), f"describe {name} for the model"


def test_prompt_is_written_and_names_every_category() -> None:
    prompt = load_prompt("ticket-triage.system", 1)
    assert "TODO" not in prompt.text
    for category in CATEGORIES:
        assert category in prompt.text, f"prompt should define {category}"
