"""The Week 7 measure: 100 invoices end to end on Azure, with the real models.

    uv run python -m data.ap.generate --anchor 2026-12-21
    uv run python -m data.erp.load --anchor 2026-12-21
    uv run python -m evals.run_ap_pipeline

What was read (Document Intelligence, cached) -> matched, with PO suggestions -> notes -> saved in
Postgres -> posted through Service Bus. Dev only: it clears `ap` first. Needs az login,
KA_AZURE_ENDPOINT, AP_DB_HOST, AP_DB_USER and AP_SERVICEBUS.

Guardrail: nothing that needed a person may be posted. One failure fails the run.
"""

from __future__ import annotations

import asyncio
import json
import sys
import time
from collections import Counter
from functools import partial
from pathlib import Path
from typing import Any

from azure.identity.aio import AzureCliCredential
from pydantic import BaseModel

from data.ap.live_check import ANCHOR, by_supplier, clear, ignore
from evals.patient import PatientClient
from evals.run_ap_extraction import OUT, PRICE_PER_PAGE_GBP, extract_all
from evals.run_ap_matching import expected
from services import telemetry
from services.ap.db import ApSettings, connect
from services.ap.extract import USD_PER_PAGE
from services.ap.matching import Outcome
from services.ap.note import NOTE_MAX_TOKENS, NoteResult, build_facts, write_note
from services.ap.queue import ServiceBusQueue
from services.ap.store import rows
from services.ap.suggest import suggest_po
from services.ap.worker import one_pass
from services.ap.workflow import STATUS, intake, save_note
from services.knowledge.app import cost_usd
from services.knowledge.llm import ChatClient, FoundryChatClient, ParsedResult
from services.knowledge.prompts import load_prompt
from services.knowledge.settings import Settings


class Metered(PatientClient):
    """Adds up what the models cost."""

    def __init__(self, inner: ChatClient, settings: Settings) -> None:
        super().__init__(inner, at_once=8)
        self._settings = settings
        self.calls, self.usd = 0, 0.0

    async def parse[T: BaseModel](
        self, system: str, user: str, schema: type[T], deployment: str | None = None
    ) -> ParsedResult[T]:
        r = await super().parse(system, user, schema, deployment)
        self.calls += 1
        self.usd += cost_usd(r.input_tokens, r.output_tokens, self._settings)
        return r


async def main() -> int:
    telemetry.setup("ap-automation")
    truths = [json.loads(x) for x in (OUT / "ground_truth.jsonl").open(encoding="utf-8")]
    ids = [t["invoice_id"] for t in truths]
    invoices = await extract_all(ids, False, 4)
    clear()
    settings = Settings(structured_max_output_tokens=NOTE_MAX_TOKENS)  # type: ignore[call-arg]
    foundry = FoundryChatClient(settings)
    llm = Metered(foundry, settings)
    suggester = partial(
        suggest_po, llm, load_prompt("po-suggest.system", 1), settings.deployment
    )  # fmt: skip
    writer = load_prompt("exception-writer.system", 1)
    evaluator = load_prompt("exception-evaluator.system", 1)
    s = ApSettings()  # type: ignore[call-arg]  # from AP_ environment variables
    notes: dict[str, NoteResult] = {}

    async with AzureCliCredential() as credential:
        queue = ServiceBusQueue(s.servicebus, s.queue, credential)

        async def take_in(mine: list[str]) -> None:
            async with connect(s, credential) as conn:
                for i in mine:
                    with telemetry.task("supplier_invoice") as t:
                        # The PDF was read before this loop, and is often cached. Its price
                        # still belongs to the invoice.
                        telemetry.add_cost(USD_PER_PAGE)
                        d = await intake(conn, i, invoices[i], ANCHOR, suggester=suggester)
                        if d:
                            t.outcome = d.outcome.value
                        if d and d.outcome == Outcome.EXCEPTION:
                            facts = build_facts(invoices[i], d)
                            notes[i] = await write_note(
                                llm, writer, evaluator, settings.deployment, facts
                            )
                            await save_note(conn, i, notes[i])

        try:
            while await queue.process(ignore):
                pass
            start = time.perf_counter()
            await asyncio.gather(*(take_in(mine) for mine in by_supplier(ids, invoices)))
            checked = time.perf_counter() - start
            async with connect(s, credential) as conn:
                posted = await one_pass(conn, queue, ANCHOR)
                saved = {r["invoice_id"]: r for r in await rows(conn, "SELECT * FROM ap.invoices")}
            took = time.perf_counter() - start
        finally:
            await queue.close()
            await foundry.close()

    final = {k: "posted" if v == "ready_to_post" else v for k, v in STATUS.items()}
    wrong = [
        f"{t['invoice_id']} {t['planted']}: {saved[t['invoice_id']]['status']}"
        for t in truths
        if saved[t["invoice_id"]]["status"] != final[expected(t)[0]]
    ]
    unsafe = [
        t["invoice_id"]
        for t in truths
        if saved[t["invoice_id"]]["status"] == "posted" and expected(t)[0] != Outcome.POST
    ]
    result: dict[str, Any] = {
        "invoices": len(ids),
        "status": Counter(r["status"] for r in saved.values()),
        "straight_through": posted["posted"] / len(ids),
        "in_the_wrong_place": wrong,
        "posted_but_needed_a_person": unsafe,
        "notes_saved": sum(r["note"] is not None for r in saved.values()),
        "notes_by": Counter(n.source for n in notes.values()),
        "notes_first_draft": sum(n.source == "model" and n.rounds == 1 for n in notes.values()),
        "model_calls": llm.calls,
        "model_usd": round(llm.usd, 4),
        "reading_gbp_per_invoice": round(PRICE_PER_PAGE_GBP, 5),
        "model_usd_per_invoice": round(llm.usd / len(ids), 6),
        "seconds_checked": round(checked),
        "seconds_total": round(took),
    }
    print(json.dumps(result, indent=1))
    report = Path("evals/reports/ap-pipeline-latest.json")
    report.parent.mkdir(parents=True, exist_ok=True)
    report.write_text(json.dumps(result, indent=1), encoding="utf-8")
    return 1 if unsafe or wrong else 0


if __name__ == "__main__":
    if sys.platform == "win32":
        asyncio.set_event_loop_policy(asyncio.WindowsSelectorEventLoopPolicy())
    raise SystemExit(asyncio.run(main()))
