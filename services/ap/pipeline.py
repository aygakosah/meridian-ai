"""One invoice from "read" to "decided": the same steps for an upload, a re-check and the eval."""

from __future__ import annotations

import logging
from collections import Counter
from dataclasses import dataclass
from datetime import date
from functools import partial

from services import telemetry
from services.ap.extract import ExtractedInvoice
from services.ap.matching import Decision, Outcome
from services.ap.note import NoteResult, build_facts, write_note
from services.ap.store import Conn, rows
from services.ap.suggest import suggest_po
from services.ap.workflow import intake, save_note
from services.knowledge.llm import ChatClient
from services.knowledge.prompts import load_prompt

logger = logging.getLogger("ap.pipeline")


@dataclass(frozen=True)
class Models:
    """The model and which deployment of it to use. It suggests POs and words notes; it never
    decides whether an invoice is paid."""

    llm: ChatClient
    deployment: str


async def check(
    conn: Conn, invoice_id: str, inv: ExtractedInvoice, as_of: date, models: Models
) -> tuple[Decision | None, NoteResult | None]:
    """Check one invoice, save the result, and write the clerk's note if it needs a person."""
    suggester = partial(
        suggest_po, models.llm, load_prompt("po-suggest.system", 1), models.deployment
    )
    d = await intake(conn, invoice_id, inv, as_of, suggester=suggester)
    if d is None or d.outcome != Outcome.EXCEPTION:
        return d, None
    # After intake has been saved: if this fails, the invoice is still safely with a clerk.
    note = await write_note(
        models.llm, load_prompt("exception-writer.system", 1),
        load_prompt("exception-evaluator.system", 1), models.deployment, build_facts(inv, d),
    )  # fmt: skip
    await save_note(conn, invoice_id, note)
    return d, note


async def recheck_held(conn: Conn, as_of: date, models: Models) -> Counter[str]:
    """Look again at invoices waiting for a delivery to be booked in."""
    held = await rows(
        conn,
        """SELECT invoice_id, extracted FROM ap.invoices
           WHERE status = 'on_hold' AND extracted IS NOT NULL ORDER BY seq""",
    )
    out: Counter[str] = Counter()
    for h in held:
        try:
            with telemetry.task("supplier_invoice_recheck") as t:
                inv = ExtractedInvoice.model_validate(h["extracted"])
                d, _ = await check(conn, h["invoice_id"], inv, as_of, models)
                t.outcome = d.outcome.value if d else "moved on"
            if d and d.outcome != Outcome.HOLD:
                out["released"] += 1
        except Exception as err:  # one bad invoice must not stop the others
            logger.error("re-check failed %s: %s", h["invoice_id"], type(err).__name__)
            out["recheck_failed"] += 1
    return out
