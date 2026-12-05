"""Acceptance tests for router v1. Make these pass; add your own cases below (don't edit these)."""

import pytest

from services.knowledge.router import route_question

EASY = [
    "What does OTIF mean?",
    "What's the difference between a PO and an invoice?",
]
HARD = [
    "Draft a reply to a customer whose order SO-104233 is 3 days late. They're threatening to "
    "cancel their contract. Offer two options: ship part of the order from Daventry today, or "
    "the full order on Friday, and explain the trade-off politely.",
    "Our on-time rate is 91% on 40,000 orders a month and contracts require 95%. How many more "
    "orders a month must arrive on time, and which three changes would you try first and why?",
]


@pytest.mark.parametrize("question", EASY)
def test_easy_questions_go_to_small(question: str) -> None:
    assert route_question(question).route == "small"


@pytest.mark.parametrize("question", HARD)
def test_hard_questions_go_to_strong(question: str) -> None:
    assert route_question(question).route == "strong"


@pytest.mark.parametrize("question", EASY + HARD)
def test_every_decision_has_a_reason_without_the_question(question: str) -> None:
    reason = route_question(question).reason
    assert reason
    assert question[:20] not in reason  # reasons are logged: never echo the question


def test_routing_is_deterministic() -> None:
    assert all(route_question(q) == route_question(q) for q in EASY + HARD)


# --- learner's cases (revised in review: realistic staff questions, no punctuation rule) ---


def test_routing_is_case_insensitive() -> None:
    assert route_question("draft a reply") == route_question("Draft a reply")
    assert route_question("CALCULATE 2% of 400") == route_question("calculate 2% of 400")


def test_routing_handles_multiple_questions() -> None:
    question = "Is SO-104233 late? Which carrier has it? When will it arrive?"
    decision = route_question(question)
    assert decision.route == "strong"
    assert "multiple questions" in decision.reason


def test_two_simple_questions_stay_small() -> None:
    assert route_question("Is SO-104233 late? Who do I call?").route == "small"


def test_no_question_mark_is_not_a_difficulty_signal() -> None:
    for question in ["where is SO-104233", "Thanks!", "explain OTIF"]:
        assert route_question(question).route == "small"


def test_keywords_match_words_not_substrings() -> None:
    assert route_question("Who redrafted the returns policy?").route == "small"


def test_calculation_needs_figures() -> None:
    assert route_question("How do I calculate OTIF?").route == "small"
    assert route_question("What is 2% of £14,250 in service credits?").route == "small"  # no verb
    assert route_question("Calculate 2% of £14,250").route == "strong"
    assert route_question("How many days late is SO-104233?").route == "small"  # ID only


def test_routing_handles_short_questions() -> None:
    decision = route_question("What is a PO?")
    assert decision.route == "small"
    assert "Default route" in decision.reason


def test_routing_handles_long_questions() -> None:
    question = "Our Leeds site has had " + "several late inbound deliveries this week, " * 8
    decision = route_question(question)
    assert decision.route == "strong"
    assert "long" in decision.reason
