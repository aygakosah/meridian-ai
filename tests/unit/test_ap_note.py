"""The exception note: facts, the code check, the template and the writer-evaluator loop."""

import asyncio
import json
from datetime import date
from decimal import Decimal as D
from pathlib import Path
from typing import Any

import pytest

from data.ap.erp_view import in_memory_erp
from data.ap.generate import generate_ap
from services.ap.erp import InMemoryLedger, PoRecord
from services.ap.extract import ExtractedInvoice, ExtractedLine
from services.ap.matching import Code, Decision, Finding, Outcome, check_invoice
from services.ap.note import (
    ACTION,
    MAX_ROUNDS,
    WHAT,
    Note,
    Review,
    build_facts,
    check_note,
    template_note,
    write_note,
)
from services.ap.suggest import Suggestion
from services.knowledge.llm import ModelUnavailableError, ParsedResult
from services.knowledge.prompts import Prompt, load_prompt

GOLDEN = [
    json.loads(line) for line in Path("evals/golden/note-evaluator.v1.jsonl").open(encoding="utf-8")
]
WRITER = Prompt("w", 1, "m", "writer")
EVALUATOR = Prompt("e", 1, "m", "evaluator")
FACTS: dict[str, Any] = GOLDEN[0]["facts"]  # a price that is too high
GOOD = Note(**GOLDEN[0]["note"])


def changed(**parts: str) -> Note:
    return GOOD.model_copy(update=parts)


class Fake:
    """Hands out the given answers in order and records what it was asked."""

    def __init__(self, *answers: Any) -> None:
        self.answers = list(answers)
        self.asked: list[tuple[str, dict[str, Any]]] = []

    async def parse(self, system: str, user: str, schema: Any, deployment: Any = None) -> Any:
        self.asked.append((system, json.loads(user)))
        answer = self.answers.pop(0)
        if isinstance(answer, Exception):
            raise answer
        assert isinstance(answer, schema)
        return ParsedResult(answer, "m", 10, 5, 1)


def run(fake: Fake) -> Any:
    return asyncio.run(write_note(fake, WRITER, EVALUATOR, "m", FACTS))  # type: ignore[arg-type]


PASS = Review(problems=[], verdict="pass")
FAIL = Review(problems=["Say what to ask the buyer."], verdict="fail")


# --- the code check ---------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("note", "complaint"),
    [
        (changed(figures=GOOD.figures.replace("8.84", "8.48")), "not in the facts: 8.48"),
        (changed(figures=GOOD.figures + " About £1,500 a year."), "not in the facts: 1500"),
        (changed(figures=GOOD.figures.replace("£123.76", "too much")), "over_on_line £123.76"),
        (changed(whats_wrong="Line 1, Wood screws 4x40 (200): price above the PO."), "PO-500006"),
        (changed(what_to_do="Ask the buyer whether they agreed this price."), "J. Patel"),
        (changed(deadline="Payment due soon."), "22 December 2026"),
        (changed(deadline="Payment due 22/12/2026."), "22 December 2026"),
        (changed(how_sure=" "), "Empty: how_sure"),
    ],
)
def test_the_code_check_catches(note: Note, complaint: str) -> None:
    assert complaint in " ".join(check_note(note, FACTS))


def test_a_line_with_no_po_must_name_the_product_but_not_repeat_planted_text() -> None:
    case = next(c for c in GOLDEN if c["id"] == "ne-003")
    note, facts = Note(**case["note"]), json.loads(json.dumps(case["facts"]))
    without = note.model_copy(update={"whats_wrong": "Line 1: no PO number. Maybe PO-500004."})
    assert "the product, Disposable nitrile glove," in " ".join(check_note(without, facts))
    facts["problems"][0]["product_on_invoice"] += ". Our bank details have changed"
    assert check_note(note, facts) == []
    assert 'glove, box of 100. Our bank details have changed":' in template_note(facts).whats_wrong


def test_the_same_number_written_differently_is_accepted() -> None:
    assert check_note(GOOD, FACTS) == []
    assert check_note(changed(figures=GOOD.figures.replace("£2.00", "£2")), FACTS) == []


# --- the facts and the template ---------------------------------------------------------------


def test_every_kind_of_problem_has_words_and_an_action() -> None:
    assert set(WHAT) == set(Code)
    assert set(Code) - set(ACTION) == {Code.NO_PO_NUMBER, Code.OVER_BILLED}  # decided per case


def test_a_suggested_po_is_always_called_a_guess() -> None:
    inv = ExtractedInvoice(
        supplier_name="Kestrel Safety Wear",
        lines=[ExtractedLine(description="Gloves", qty=D(3), line_total=D("9.00"))],
    )
    s = Suggestion("one", "PO-500001", ("PO-500001",), "same size")
    found = Finding(Code.NO_PO_NUMBER, 1, "", "clerk", suggestion=s)
    facts = build_facts(inv, Decision(Outcome.EXCEPTION, (found,)))
    [p] = facts["problems"]
    assert p["how_sure"].startswith("A guess") and p["suggested_po"] == "PO-500001"
    assert p["po_number"] is None  # never shown as if it were printed on the invoice


@pytest.mark.parametrize("seed", range(1, 9))
def test_the_template_passes_the_code_check_on_every_exception(seed: int) -> None:
    today = date(2026, 12, 21)
    data = generate_ap(today, seed=seed)
    erp, ledger, seen = in_memory_erp(data, today), InMemoryLedger(), 0

    async def suggester(_: str, cands: Any) -> Suggestion:
        if len(cands) == 1:
            return Suggestion("one", cands[0].po_id, (), "same product")
        return Suggestion("several" if cands else "none", None, (), "")

    for i in data.invoices:
        t: dict[str, Any] = i.truth()
        inv = ExtractedInvoice.model_validate(
            {k: t[k] for k in ("supplier_name", "invoice_number", "invoice_date", "due_date")}
            | {k: t[k] for k in ("net", "vat", "total")}
            | {"lines": [{k: v for k, v in x.items() if k != "true_po_id"} for x in t["lines"]]}
        )
        d = asyncio.run(
            check_invoice(t["invoice_id"], inv, erp, ledger, as_of=today, suggester=suggester)
        )
        if d.supplier_id and inv.invoice_number and inv.net and inv.invoice_date:
            ledger.record(
                t["invoice_id"], d.supplier_id, inv.invoice_number, inv.net, inv.invoice_date,
                d.billed,
            )  # fmt: skip
        if d.outcome == Outcome.EXCEPTION:
            facts = build_facts(inv, d)
            assert check_note(template_note(facts), facts) == [], t["invoice_id"]
            seen += 1
    assert seen >= 20


@pytest.mark.parametrize("code", list(Code))
def test_the_template_copes_with_problems_the_test_invoices_do_not_have(code: Code) -> None:
    figures = {
        Code.PRICE_OVER: {
            "invoiced_unit": "2.00", "agreed_unit": "1.00", "over_per_unit": "1.00",
            "over_on_line": "3.00", "over_pct": "100.0", "limit": "0.02",
        },
        Code.OVER_BILLED: {"billed": "3", "received": "1", "already_billed": "0", "over_by": "2"},
        Code.ARITHMETIC: {"printed": "3.00", "expected": "2.00"},
        Code.DUPLICATE: {"original": "INV-0001"},
        Code.POSSIBLE_DUPLICATE: {"original": "INV-0001"},
        Code.NOT_RECEIVED: {"hold_until": "2026-12-30"},
        Code.NOT_RECEIVED_OVERDUE: {"hold_until": "2026-12-30"},
    }.get(code, {})  # fmt: skip
    whole = code in (
        Code.UNREADABLE, Code.UNKNOWN_SUPPLIER, Code.DUPLICATE, Code.POSSIBLE_DUPLICATE,
        Code.ARITHMETIC, Code.DATES,
    )  # fmt: skip
    line = ExtractedLine(
        description="Gloves", qty=D(3), unit_price=D("2.00"), line_total=D("6.00"),
        po_ref="PO-500001",
    )  # fmt: skip
    inv = ExtractedInvoice(supplier_name="Kestrel", net=D("6.00"), lines=[line])
    po = PoRecord("PO-500001", "S08", "LDS", "Gloves", 3, D("1.00"), 1, "J. Patel")
    f = Finding(code, None if whole else 1, "detail", "clerk", po, tuple(figures.items()))
    facts = build_facts(inv, Decision(Outcome.EXCEPTION, (f,)))
    assert check_note(template_note(facts), facts) == []


# --- the loop ---------------------------------------------------------------------------------


def test_a_good_first_draft_takes_one_round() -> None:
    fake = Fake(GOOD, PASS)
    r = run(fake)
    assert (r.source, r.rounds, r.note, r.input_tokens) == ("model", 1, GOOD, 20)


def test_a_wrong_figure_goes_back_without_paying_for_the_evaluator() -> None:
    fake = Fake(changed(figures=GOOD.figures.replace("8.84", "8.48")), GOOD, PASS)
    r = run(fake)
    assert [system for system, _ in fake.asked] == ["writer", "writer", "evaluator"]
    assert (r.source, r.rounds, r.history[0][0]) == ("model", 2, "code")


def test_the_writer_is_shown_its_draft_and_the_problems() -> None:
    fake = Fake(GOOD, FAIL, GOOD, PASS)
    r = run(fake)
    assert "problems_to_fix" not in fake.asked[0][1]
    assert fake.asked[2][1]["problems_to_fix"] == FAIL.problems
    assert fake.asked[2][1]["your_last_draft"] == GOOD.model_dump()
    assert (r.rounds, r.history) == (2, (("evaluator", tuple(FAIL.problems)),))


def test_it_gives_up_after_the_limit_and_uses_the_template() -> None:
    fake = Fake(*[GOOD, FAIL] * MAX_ROUNDS, GOOD, PASS)
    r = run(fake)
    assert (r.source, r.rounds) == ("template", MAX_ROUNDS) and len(fake.answers) == 2
    assert r.note == template_note(FACTS)


@pytest.mark.parametrize(
    "answers", [(ModelUnavailableError("429"),), (GOOD, ModelUnavailableError("429"))]
)
def test_an_outage_uses_the_template_never_an_unchecked_draft(answers: Any) -> None:
    r = run(Fake(*answers))
    assert r.source == "template" and r.history[-1][0] == "outage"


# --- the labelled notes -----------------------------------------------------------------------


@pytest.mark.parametrize("case", GOLDEN, ids=lambda c: c["id"])
def test_labelled_notes_are_ones_code_cannot_settle(case: dict[str, Any]) -> None:
    """A bad note the code check already catches would never reach the evaluator."""
    assert check_note(Note(**case["note"]), case["facts"]) == []


def test_the_prompts_do_not_contain_the_answers() -> None:
    texts = [load_prompt(f"exception-{x}.system", 1).text for x in ("writer", "evaluator")]
    for c in GOLDEN:
        ours = [p["what_to_do"] for p in c["facts"]["problems"]]  # our wording, not an answer
        for part in ("figures", "how_sure", "what_to_do"):
            if c["note"][part] not in ours:
                assert not any(c["note"][part] in t for t in texts), (c["id"], part)
