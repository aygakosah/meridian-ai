"""Matching eval: does each invoice end up where the Financial Controller's rules say it should?

    uv run python -m data.ap.generate --anchor 2026-12-21     # the invoices
    uv run python -m evals.run_ap_extraction                  # read them (cached afterwards)
    uv run python -m evals.run_ap_matching --anchor 2026-12-21
    ... --suggest       # also ask the model which PO fits each line with no PO number (under 1p)

Uses what Document Intelligence read, not the ground truth, so extraction errors count. Free
without --suggest: no model is called. A line with no PO number goes to a clerk with or without a
suggestion.

Guardrail: an invoice that needed a person must never be posted. One failure fails the run.
"""

from __future__ import annotations

import argparse
import asyncio
import json
from collections import Counter
from dataclasses import dataclass
from datetime import date
from decimal import Decimal
from functools import partial
from pathlib import Path
from typing import Any

from data.ap.erp_view import in_memory_erp
from data.ap.generate import APPROVAL_THRESHOLD, generate_ap
from services.ap.erp import InMemoryErp, InMemoryLedger
from services.ap.extract import ExtractedInvoice
from services.ap.matching import Code, Decision, Outcome, Suggester, check_invoice
from services.ap.rules import ApRules

# planted problem -> (where it must end up, the findings it must carry)
EXPECTED: dict[str, tuple[Outcome, set[Code]]] = {
    "price_over": (Outcome.EXCEPTION, {Code.PRICE_OVER}),
    "price_rounding": (Outcome.POST, set()),  # 16p to 34p over: inside the tolerance
    "qty_over_received": (Outcome.EXCEPTION, {Code.OVER_BILLED}),
    "not_received": (Outcome.HOLD, {Code.NOT_RECEIVED}),
    "unknown_po": (Outcome.EXCEPTION, {Code.UNKNOWN_PO}),
    "missing_po_ref": (Outcome.EXCEPTION, {Code.NO_PO_NUMBER}),
    "duplicate": (Outcome.EXCEPTION, {Code.DUPLICATE}),
    # The resend bills POs the original already used, so both findings are right.
    "resend": (Outcome.EXCEPTION, {Code.POSSIBLE_DUPLICATE, Code.OVER_BILLED}),
    "arithmetic": (Outcome.EXCEPTION, {Code.ARITHMETIC}),
}


@dataclass(frozen=True)
class Row:
    invoice_id: str
    planted: str
    net: Decimal
    want: Outcome
    want_codes: frozenset[Code]
    got: Decision

    @property
    def codes(self) -> frozenset[Code]:
        return frozenset(f.code for f in self.got.findings)

    @property
    def ok(self) -> bool:
        return self.got.outcome == self.want and self.codes == self.want_codes

    @property
    def wrongly_posted(self) -> bool:
        return self.got.outcome == Outcome.POST and self.want != Outcome.POST


def expected(truth: dict[str, Any]) -> tuple[Outcome, set[Code]]:
    if truth["planted"]:
        return EXPECTED[truth["planted"]]
    over = Decimal(truth["net"]) > APPROVAL_THRESHOLD
    return (Outcome.APPROVE if over else Outcome.POST), set()


async def run_all(
    truths: list[dict[str, Any]],
    invoices: dict[str, ExtractedInvoice],
    erp: InMemoryErp,
    as_of: date,
    rules: ApRules | None = None,
    suggester: Suggester | None = None,
) -> list[Row]:
    """In arrival order, one at a time: whether something is a duplicate depends on what came
    before it. The lines inside each invoice run together."""
    ledger = InMemoryLedger()
    rows = []
    for t in truths:
        inv = invoices[t["invoice_id"]]
        got = await check_invoice(
            t["invoice_id"], inv, erp, ledger, as_of=as_of, rules=rules, suggester=suggester
        )
        if got.supplier_id and inv.invoice_number and inv.net is not None and inv.invoice_date:
            ledger.record(
                t["invoice_id"], got.supplier_id, inv.invoice_number, inv.net, inv.invoice_date,
                got.billed,
            )  # fmt: skip
        want, codes = expected(t)
        kind = t["planted"] or ("large" if want == Outcome.APPROVE else "clean")
        rows.append(Row(t["invoice_id"], kind, Decimal(t["net"]), want, frozenset(codes), got))
    return rows


async def run_with_model(
    truths: list[dict[str, Any]],
    invoices: dict[str, ExtractedInvoice],
    erp: InMemoryErp,
    as_of: date,
    rules: ApRules,
) -> list[Row]:
    from services.ap.suggest import suggest_po
    from services.knowledge.llm import FoundryChatClient
    from services.knowledge.prompts import load_prompt
    from services.knowledge.settings import Settings

    settings = Settings()  # type: ignore[call-arg]  # from KA_ environment variables
    llm = FoundryChatClient(settings)
    suggester = partial(suggest_po, llm, load_prompt("po-suggest.system", 1), settings.deployment)
    try:
        return await run_all(truths, invoices, erp, as_of, rules, suggester)
    finally:
        await llm.close()


def report_suggestions(truths: list[dict[str, Any]], rows: list[Row]) -> int:
    """Print every suggestion beside the true PO. Returns how many named the wrong PO."""
    wrong = 0
    print("\nsuggestions for lines with no PO number:")
    for t, r in zip(truths, rows, strict=True):
        for f in r.got.findings:
            if f.suggestion is None or f.line_no is None:
                continue
            s, line = f.suggestion, t["lines"][f.line_no - 1]
            true = line["true_po_id"]
            bad = s.po_id is not None and s.po_id != true
            wrong += bad
            print(f"  {r.invoice_id} '{line['description']}': {s.status} {s.po_id or ''} "
                  f"(true {true}, shortlist {len(s.considered)}){' WRONG' if bad else ''}. "
                  f"{s.reason}")  # fmt: skip
    print(f"GUARDRAIL wrong PO suggested: {wrong}")
    return wrong


def main() -> int:
    from evals.run_ap_extraction import OUT, extract_all

    p = argparse.ArgumentParser()
    p.add_argument("--anchor", type=date.fromisoformat, required=True, help="as given to generate")
    p.add_argument("--tolerance", choices=["lower", "higher"], default="lower")
    p.add_argument("--suggest", action="store_true")
    p.add_argument("--out", type=Path, default=Path("evals/reports/ap-matching-latest.json"))
    a = p.parse_args()
    truths = [json.loads(line) for line in (OUT / "ground_truth.jsonl").open(encoding="utf-8")]
    data = generate_ap(a.anchor)
    if [i.truth() for i in data.invoices] != truths:
        p.error("data/ap/out was generated with a different --anchor; run data.ap.generate again")
    invoices = asyncio.run(extract_all([t["invoice_id"] for t in truths], False, 4))
    rules = ApRules(price_tolerance_uses=a.tolerance)
    run = run_with_model if a.suggest else run_all
    rows = asyncio.run(run(truths, invoices, in_memory_erp(data, a.anchor), a.anchor, rules))

    outcomes = Counter(r.got.outcome.value for r in rows)
    wrongly = [r for r in rows if r.wrongly_posted]
    print(f"\n{'kind':<18} {'right':>7}   expected")
    for kind in dict.fromkeys(r.planted for r in rows):
        group = [r for r in rows if r.planted == kind]
        print(f"{kind:<18} {sum(r.ok for r in group):>3}/{len(group):<3}   {group[0].want.value}")
    print(f"\nright: {sum(r.ok for r in rows)}/{len(rows)}   outcomes: {dict(outcomes)}")
    print(f"straight-through rate: {outcomes['post'] / len(rows):.0%}")
    worth = sum((r.net for r in wrongly), Decimal(0))
    print(f"GUARDRAIL posted but needed a person: {len(wrongly)} (GBP {worth:,.2f})")
    for r in rows:
        if not r.ok:
            details = [f"{f.code.value}: {f.detail}" for f in r.got.findings]
            print(f"  {r.invoice_id} {r.planted}: got {r.got.outcome.value} {details}")
    wrong_po = report_suggestions(truths, rows) if a.suggest else 0
    report = [
        {
            "id": r.invoice_id,
            "planted": r.planted,
            "ok": r.ok,
            "outcome": r.got.outcome.value,
            "approver": r.got.approver,
            "findings": [
                {"code": f.code.value, "line": f.line_no, "detail": f.detail, "owner": f.owner}
                for f in r.got.findings
            ],
        }
        for r in rows
    ]  # fmt: skip
    a.out.parent.mkdir(parents=True, exist_ok=True)
    a.out.write_text(json.dumps(report, indent=1), encoding="utf-8")
    return 1 if wrongly or wrong_po else 0


if __name__ == "__main__":
    raise SystemExit(main())
