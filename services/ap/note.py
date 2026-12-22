"""The note a clerk reads when an invoice needs a person (Week 7 step 5, evaluator-optimizer).

  code       build_facts: everything the note may say, with every sum already done
  writer     model: turns the facts into Ruth's five parts
  code       check_note: figures not in the facts, or a required one missing? free and exact
  evaluator  model: what code cannot judge (right meaning, honest about guesses, clear, no filler)
  code       problems go back to the writer; after MAX_ROUNDS, a plain template is used instead

The clerk always gets a correct note. The model can only make it read better.
"""

from __future__ import annotations

import json
import re
from dataclasses import dataclass
from datetime import date
from decimal import Decimal
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field

from services.ap.extract import ExtractedInvoice
from services.ap.matching import PENNY, Code, Decision, Finding
from services.knowledge.llm import ChatClient, ModelOutputError, ModelUnavailableError
from services.knowledge.prompts import Prompt

MAX_ROUNDS = 3
# For Settings(structured_max_output_tokens=...). The default, 300, is sized for ticket triage and
# cut off the note for an invoice with five problems.
NOTE_MAX_TOKENS = 600

WHAT: dict[Code, str] = {
    Code.UNREADABLE: "some values could not be read",
    Code.UNKNOWN_SUPPLIER: "the supplier is not in the ERP",
    Code.DUPLICATE: "same supplier and invoice number as an earlier invoice",
    Code.POSSIBLE_DUPLICATE: "same supplier and amount as an earlier invoice, different number",
    Code.ARITHMETIC: "the printed figures do not add up",
    Code.DATES: "the dates do not make sense",
    Code.NO_PO_NUMBER: "no PO number on the line",
    Code.UNKNOWN_PO: "the PO number is not in the ERP",
    Code.WRONG_SUPPLIER: "the PO belongs to another supplier",
    Code.DIFFERENT_PRODUCT: "the invoice and the PO describe different products",
    Code.NOT_RECEIVED: "delivery not booked in yet",
    Code.NOT_RECEIVED_OVERDUE: "delivery still not booked in after the hold",
    Code.OVER_BILLED: "billed for more than was received",
    Code.PRICE_OVER: "price above the PO",
}
# What to do is decided here, not by the model: a clerk will act on it.
ACTION: dict[Code, str] = {
    Code.UNREADABLE: "Open the PDF and type in the missing values.",
    Code.UNKNOWN_SUPPLIER: "Check whether this is a supplier we use.",
    Code.DUPLICATE: "Compare it with the earlier one. Do not delete it; it may be a correction.",
    Code.POSSIBLE_DUPLICATE: "Compare it with the earlier invoice: same bill, or a repeat order?",
    Code.ARITHMETIC: "Ask the supplier for a corrected invoice.",
    Code.DATES: "Check the dates on the PDF.",
    Code.UNKNOWN_PO: "Ask the supplier for the right PO number.",
    Code.WRONG_SUPPLIER: "Ask the supplier for the right PO number.",
    Code.DIFFERENT_PRODUCT: "Check whether the line and the PO are for the same product.",
    Code.NOT_RECEIVED: "Nothing yet: it is checked again until the hold ends.",
    Code.NOT_RECEIVED_OVERDUE: "Ask the warehouse whether the delivery arrived.",
    Code.PRICE_OVER: "Ask the buyer whether they agreed this price.",
}
CERTAIN = "Certain: worked out from the invoice and our records."


class Note(BaseModel):
    """Ruth's five parts, in her order."""

    model_config = ConfigDict(extra="forbid")

    whats_wrong: str = Field(description="Line, PO, product and the problem.")
    figures: str = Field(description="Per unit and per line, %, and how far outside the limit.")
    how_sure: str = Field(description="How sure the system is, and why if it guessed.")
    what_to_do: str = Field(description="What to do and who to ask.")
    deadline: str = Field(description="The date that is at risk.")

    def text(self) -> str:
        return "\n".join(
            [self.whats_wrong, self.figures, self.how_sure, self.what_to_do, self.deadline]
        )


class Review(BaseModel):
    """The evaluator's answer. Field order matters: it lists problems before it decides."""

    model_config = ConfigDict(extra="forbid")

    problems: list[str] = Field(description="One per problem: what is wrong and how to fix it.")
    verdict: Literal["pass", "fail"]


@dataclass(frozen=True)
class NoteResult:
    note: Note
    source: Literal["model", "template"]
    rounds: int  # drafts written
    history: tuple[tuple[str, tuple[str, ...]], ...]  # (who objected, problems) for each round
    input_tokens: int = 0
    output_tokens: int = 0


# --- the facts --------------------------------------------------------------------------------


def _day(d: date) -> str:
    return f"{d.day} {d:%B %Y}"


def _qty(q: Decimal | int | str) -> str:
    return f"{Decimal(q).normalize():f}"


def _money(d: Decimal) -> str:
    return f"£{d.quantize(PENNY):,.2f}"


def _who(f: Finding, supplier: str) -> str:
    if f.owner == "clerk":
        return "you (the clerk)"
    if f.owner == "supplier":
        return f"the supplier, {supplier}"
    if f.owner.startswith("buyer "):
        return f"the buyer, {f.owner.removeprefix('buyer ')}"
    return "the warehouse" if f.owner == "warehouse" else "nobody yet"


def _action(f: Finding) -> str:
    if f.code == Code.NO_PO_NUMBER:
        s = f.suggestion
        if s and s.status == "one":
            return f"Check {s.po_id} against the line, then confirm or reject it."
        if s and s.status in ("none", "several"):
            return "Ask the supplier to reissue the invoice with the PO number."
        return "Find the PO by hand."
    if f.code == Code.OVER_BILLED:
        if f.owner == "warehouse":
            return "Ask the warehouse to check how many arrived. Do not part-pay."
        return "Check the earlier invoices for this PO. Do not part-pay."
    return ACTION[f.code]


def _sure(f: Finding) -> str:
    s = f.suggestion
    if s and s.status == "one":
        return f"A guess: the PO was suggested by AI from the wording. Its reason: {s.reason}"
    if s and s.status == "several":
        return "Certain there is no PO number. More than one PO fits, so none is suggested."
    if s and s.status == "none":
        return "Certain there is no PO number. No PO was found that fits."
    if f.code == Code.POSSIBLE_DUPLICATE:
        return "Not certain: a genuine repeat order can have the same amount."
    if f.code == Code.DIFFERENT_PRODUCT:
        return "Not certain: suppliers often word the same product differently."
    return CERTAIN


def _figures(f: Finding, inv: ExtractedInvoice) -> dict[str, str]:
    """Every figure the note may use. The model copies; it never calculates."""
    g = dict(f.figures)
    line = inv.lines[f.line_no - 1] if f.line_no else None
    if f.code == Code.PRICE_OVER:
        assert line and line.qty is not None
        over, limit = Decimal(g["over_on_line"]), Decimal(g["limit"])
        return {
            "quantity": _qty(line.qty),
            "invoiced_per_unit": _money(Decimal(g["invoiced_unit"])),
            "agreed_per_unit": _money(Decimal(g["agreed_unit"])),
            "over_per_unit": _money(Decimal(g["over_per_unit"])),
            "over_percent": f"{g['over_pct']}%",
            "over_on_line": _money(over),
            "limit_for_line": _money(limit),
            "above_limit_by": _money(over - limit),
        }
    if f.code == Code.OVER_BILLED:
        assert line and line.unit_price is not None
        by = Decimal(g["over_by"])
        out = {"billed": _qty(g["billed"]), "received": _qty(g["received"])}
        if Decimal(g["already_billed"]):
            out["already_billed_on_earlier_invoices"] = _qty(g["already_billed"])
        value = _money(by * line.unit_price)
        return out | {"too_many_by": _qty(by), "value_of_the_extra": value}
    if f.code == Code.ARITHMETIC:
        printed, expected = Decimal(g["printed"]), Decimal(g["expected"])
        return {
            "printed": _money(printed),
            "should_be": _money(expected),
            "difference": _money(abs(printed - expected)),
        }
    if f.code in (Code.DUPLICATE, Code.POSSIBLE_DUPLICATE):
        assert inv.net is not None
        return {"earlier_invoice": g["original"], "net_amount": _money(inv.net)}
    if "hold_until" in g:
        return {"hold_ends": _day(date.fromisoformat(g["hold_until"]))}
    if line and line.qty is not None and line.line_total is not None:
        return {"quantity": _qty(line.qty), "line_total": _money(line.line_total)}
    return {}


# Figures a note is useless without. The others may be left out.
REQUIRED: dict[Code, tuple[str, ...]] = {
    Code.PRICE_OVER: (
        "invoiced_per_unit", "agreed_per_unit", "over_percent", "over_on_line", "limit_for_line",
    ),
    Code.OVER_BILLED: ("billed", "received"),
    Code.ARITHMETIC: ("printed", "should_be"),
    Code.DUPLICATE: ("earlier_invoice",),
    Code.POSSIBLE_DUPLICATE: ("earlier_invoice",),
    Code.NOT_RECEIVED_OVERDUE: ("hold_ends",),
}  # fmt: skip


def build_facts(inv: ExtractedInvoice, decision: Decision) -> dict[str, Any]:
    supplier = inv.supplier_name or "unknown"
    problems = []
    for f in decision.findings:
        line = inv.lines[f.line_no - 1] if f.line_no else None
        suggested = f.suggestion.po_id if f.suggestion else None
        what = WHAT[f.code]
        if f.code in (Code.UNREADABLE, Code.ARITHMETIC, Code.DATES):
            what += f" ({f.detail.split(':')[0] if f.code == Code.ARITHMETIC else f.detail})"
        problems.append(
            {
                "code": f.code.value,
                "line": f.line_no,
                "po_number": f.po.po_id if f.po else (line.po_ref if line else None),
                "suggested_po": suggested,
                "product_on_invoice": line.description if line else None,
                "product_on_po": f.po.description if f.po else None,
                "problem": what,
                "figures": _figures(f, inv),
                "how_sure": _sure(f),
                "what_to_do": _action(f),
                "who": _who(f, supplier),
            }
        )
    return {
        "invoice_number": inv.invoice_number,
        "supplier": supplier,
        "payment_due": _day(inv.due_date) if inv.due_date else None,
        "problems": problems,
    }


# --- the code check ---------------------------------------------------------------------------

# "PO-500004", "£1,047.59", "9.4%", "9": digits, with commas and one decimal point inside.
_NUMBER = re.compile(r"\d+(?:,\d{3})*(?:\.\d+)?")


def _numbers(text: str) -> set[Decimal]:
    return {Decimal(n.replace(",", "")) for n in _NUMBER.findall(text)}


def check_note(note: Note, facts: dict[str, Any]) -> list[str]:
    """Problems that code can prove. An empty list does not mean the note is good."""
    text = note.text()
    out = []
    allowed = _numbers(json.dumps(facts, ensure_ascii=False)) | {Decimal(len(facts["problems"]))}
    if invented := _numbers(text) - allowed:
        found = ", ".join(str(n) for n in sorted(invented))
        out.append(
            f"These numbers are not in the facts: {found}. Copy figures, never work them out."
        )
    present = _numbers(text)
    for p in facts["problems"]:
        where = f"line {p['line']}" if p["line"] else "the invoice"
        for key in REQUIRED.get(Code(p["code"]), ()):
            if not _numbers(p["figures"][key]) <= present:
                out.append(f"Missing for {where}: {key} {p['figures'][key]}.")
        for po in (p["po_number"], p["suggested_po"]):
            if po and po not in text:
                out.append(f"Missing for {where}: {po}.")
        if p["code"] == Code.NO_PO_NUMBER and p["product_on_invoice"]:
            # With no PO number, the product is all the clerk has to go on. The first words are
            # enough: demanding the whole text would force planted instructions into the note.
            start = " ".join(p["product_on_invoice"].split()[:3])
            if start.casefold() not in text.casefold():
                out.append(f"Missing for {where}: the product, {start}...")
        name = p["who"].partition(", ")[2]
        if name and name not in note.what_to_do:
            out.append(f"what_to_do must name {p['who']}.")
    if facts["payment_due"] and facts["payment_due"] not in note.deadline:
        out.append(f"deadline must give the payment date: {facts['payment_due']}.")
    if empty := [k for k, v in note.model_dump().items() if not v.strip()]:
        out.append(f"Empty: {', '.join(empty)}.")
    return list(dict.fromkeys(out))


# --- the template: the fallback, and the baseline the model has to beat ------------------------


def template_note(facts: dict[str, Any]) -> Note:
    wrong, figures, sure, todo = [], [], [], []
    for p in facts["problems"]:
        bits = [f"Line {p['line']}" if p["line"] else "Whole invoice", p["po_number"]]
        # In quotes: these are the supplier's words, not ours.
        bits.append(f'"{p["product_on_invoice"]}"' if p["product_on_invoice"] else None)
        where = ", ".join(b for b in bits if b)
        wrong.append(f"{where}: {p['problem']}.")
        shown = "; ".join(f"{k.replace('_', ' ')} {v}" for k, v in p["figures"].items())
        figures.append(shown[:1].upper() + shown[1:] + "." if shown else "No figures.")
        sure.append(p["how_sure"])
        todo.append(f"{p['what_to_do']} Who: {p['who']}.")
    due = facts["payment_due"]
    return Note(
        whats_wrong=" ".join(wrong),
        figures=" ".join(figures),
        how_sure=" ".join(dict.fromkeys(sure)),
        what_to_do=" ".join(dict.fromkeys(todo)),
        deadline=f"Payment due {due}." if due else "No due date on the invoice.",
    )


# --- the loop ---------------------------------------------------------------------------------


def writer_message(facts: dict[str, Any], draft: Note | None, problems: list[str]) -> str:
    msg: dict[str, Any] = {"facts": facts}
    if draft:
        msg |= {"your_last_draft": draft.model_dump(), "problems_to_fix": problems}
    return json.dumps(msg, ensure_ascii=False, indent=1)


def evaluator_message(facts: dict[str, Any], note: Note) -> str:
    return json.dumps({"facts": facts, "note": note.model_dump()}, ensure_ascii=False, indent=1)


async def write_note(
    client: ChatClient, writer: Prompt, evaluator: Prompt, deployment: str, facts: dict[str, Any]
) -> NoteResult:
    draft: Note | None = None
    problems: list[str] = []
    history: list[tuple[str, tuple[str, ...]]] = []
    tokens_in = tokens_out = rounds = 0
    try:
        while rounds < MAX_ROUNDS:
            drafted = await client.parse(
                system=writer.text,
                user=writer_message(facts, draft, problems),
                schema=Note,
                deployment=deployment,
            )
            rounds += 1
            draft = drafted.value
            tokens_in += drafted.input_tokens
            tokens_out += drafted.output_tokens
            # Code first: it is free and exact, so the evaluator never sees a wrong figure.
            if problems := check_note(draft, facts):
                history.append(("code", tuple(problems)))
                continue
            judged = await client.parse(
                system=evaluator.text,
                user=evaluator_message(facts, draft),
                schema=Review,
                deployment=deployment,
            )
            tokens_in += judged.input_tokens
            tokens_out += judged.output_tokens
            if judged.value.verdict == "pass":
                return NoteResult(
                    draft, "model", rounds, tuple(history), tokens_in, tokens_out
                )  # fmt: skip
            problems = judged.value.problems or ["Failed, but no reason was given."]
            history.append(("evaluator", tuple(problems)))
    except (ModelUnavailableError, ModelOutputError) as err:
        history.append(("outage", (type(err).__name__,)))
    return NoteResult(
        template_note(facts), "template", rounds, tuple(history), tokens_in, tokens_out
    )
