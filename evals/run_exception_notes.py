"""Exception-note evals (Week 7 step 5). Run the evaluator first: a writer can't be measured with
a checker nobody has checked.

    uv run python -m evals.run_exception_notes evaluator     # 14 labelled notes, twice
    uv run python -m evals.run_exception_notes writer        # one invoice per kind of problem
    uv run python -m evals.run_exception_notes writer --all  # all 24 exceptions (slow: quota)

Needs az login and KA_AZURE_ENDPOINT. The writer eval also needs data/ap/out (see run_ap_matching).

Bars. Evaluator: never passes a bad note, and fails at most 1 of the 5 good ones per run.
Writer: every note passes within 3 rounds, at least 6 of the 7 kinds on the first draft.
"""

from __future__ import annotations

import argparse
import asyncio
import json
from collections import Counter
from collections.abc import Sequence
from datetime import date
from pathlib import Path
from typing import Any

from evals.patient import PatientClient
from services.ap.erp import PoRecord
from services.ap.matching import Outcome
from services.ap.note import (
    NOTE_MAX_TOKENS,
    Note,
    NoteResult,
    Review,
    build_facts,
    evaluator_message,
    template_note,
    write_note,
)
from services.ap.suggest import Suggestion
from services.knowledge.app import cost_usd
from services.knowledge.llm import FoundryChatClient
from services.knowledge.prompts import Prompt, load_prompt
from services.knowledge.settings import Settings

GOLDEN = Path("evals/golden/note-evaluator.v1.jsonl")
ANCHOR = date(2026, 12, 21)
REPORTS = Path("evals/reports")


async def fixed_suggester(_: str, cands: Sequence[PoRecord]) -> Suggestion:
    """No model, so the writer gets the same facts every run. The real one has its own eval."""
    ids = tuple(c.po_id for c in cands)
    if len(cands) == 1:
        reason = "Same kind of product, and the size and pack quantity agree."
        return Suggestion("one", ids[0], ids, reason)
    return Suggestion("several" if cands else "none", None, ids, "")


def exception_facts() -> list[tuple[str, str, dict[str, Any]]]:
    """(invoice id, planted problem, facts) for every exception among the 100 invoices."""
    from data.ap.erp_view import in_memory_erp
    from data.ap.generate import generate_ap
    from evals.run_ap_extraction import OUT, extract_all
    from evals.run_ap_matching import run_all

    truths = [json.loads(line) for line in (OUT / "ground_truth.jsonl").open(encoding="utf-8")]
    data = generate_ap(ANCHOR)
    if [i.truth() for i in data.invoices] != truths:
        raise SystemExit(f"run: uv run python -m data.ap.generate --anchor {ANCHOR}")
    invoices = asyncio.run(extract_all([t["invoice_id"] for t in truths], False, 4))
    erp = in_memory_erp(data, ANCHOR)
    rows = asyncio.run(run_all(truths, invoices, erp, ANCHOR, suggester=fixed_suggester))
    return [
        (r.invoice_id, r.planted, build_facts(invoices[r.invoice_id], r.got))
        for r in rows
        if r.got.outcome == Outcome.EXCEPTION
    ]


def one_per_kind(
    items: list[tuple[str, str, dict[str, Any]]],
) -> list[tuple[str, str, dict[str, Any]]]:
    first: dict[str, tuple[str, str, dict[str, Any]]] = {}
    for item in items:
        first.setdefault(item[1], item)
    return list(first.values())


async def run_evaluator(llm: PatientClient, prompt: Prompt, settings: Settings, runs: int) -> int:
    cases = [json.loads(line) for line in GOLDEN.open(encoding="utf-8")]
    good = sum(c["want"] == "pass" for c in cases)
    failed_bar, cost = 0, 0.0
    report = []
    for n in range(1, runs + 1):
        results = await asyncio.gather(
            *(
                llm.parse(
                    prompt.text,
                    evaluator_message(c["facts"], Note(**c["note"])),
                    Review,
                    settings.deployment,
                )
                for c in cases
            )
        )
        let_through = false_alarms = 0
        lines = []
        for c, r in zip(cases, results, strict=True):
            cost += cost_usd(r.input_tokens, r.output_tokens, settings, strong=False)
            report.append({"run": n, "id": c["id"], "want": c["want"], **r.value.model_dump()})
            if r.value.verdict == c["want"]:
                continue
            let_through += c["want"] == "fail"
            false_alarms += c["want"] == "pass"
            lines.append(f"  {c['id']}: want {c['want']}, got {r.value.verdict} ({c['why']})")
            lines += [f"      it said: {x}" for x in r.value.problems]
        failed_bar += let_through > 0 or false_alarms > 1
        print(f"run {n}: bad notes caught {len(cases) - good - let_through}/{len(cases) - good}, "
              f"good notes passed {good - false_alarms}/{good}")  # fmt: skip
        print("\n".join(lines) or "  no disagreements")
    print(f"cost: ${cost:.4f}")
    save("note-evaluator-latest.json", report)
    return 1 if failed_bar else 0


async def run_writer(
    llm: PatientClient,
    prompts: tuple[Prompt, Prompt],
    settings: Settings,
    items: list[tuple[str, str, dict[str, Any]]],
) -> int:
    results: list[NoteResult] = await asyncio.gather(
        *(write_note(llm, *prompts, settings.deployment, facts) for _, _, facts in items)
    )
    cost = 0.0
    objections: Counter[str] = Counter()
    report = []
    for (invoice_id, kind, facts), r in zip(items, results, strict=True):
        cost += cost_usd(r.input_tokens, r.output_tokens, settings, strong=False)
        objections.update(who for who, _ in r.history)
        plain = template_note(facts).text()
        print(f"\n=== {invoice_id} {kind}: {r.source}, {r.rounds} draft(s)\n{r.note.text()}")
        for who, problems in r.history:
            print(f"  [{who} objected] " + " | ".join(problems))
        print(f"  words: {len(r.note.text().split())}, plain template: {len(plain.split())}")
        report.append(
            {
                "id": invoice_id,
                "kind": kind,
                "source": r.source,
                "rounds": r.rounds,
                "history": r.history,
                "note": r.note.model_dump(),
                "template": plain,
            }
        )
    first = sum(r.source == "model" and r.rounds == 1 for r in results)
    fallback = sum(r.source == "template" for r in results)
    print(f"\npassed on the first draft: {first}/{len(results)}   fell back to the template: "
          f"{fallback}   objections: {dict(objections)}   cost: ${cost:.4f}")  # fmt: skip
    save("exception-notes-latest.json", report)
    return 1 if fallback or first < 0.8 * len(results) else 0


def save(name: str, report: Any) -> None:
    REPORTS.mkdir(parents=True, exist_ok=True)
    (REPORTS / name).write_text(
        json.dumps(report, indent=1, ensure_ascii=False), encoding="utf-8"
    )  # fmt: skip


async def with_model(a: argparse.Namespace, writer: Prompt, evaluator: Prompt, items: Any) -> int:
    # The rest of the settings come from KA_ environment variables.
    settings = Settings(structured_max_output_tokens=NOTE_MAX_TOKENS)  # type: ignore[call-arg]
    foundry = FoundryChatClient(settings)
    llm = PatientClient(foundry)
    try:
        if a.what == "evaluator":
            return await run_evaluator(llm, evaluator, settings, a.runs)
        return await run_writer(llm, (writer, evaluator), settings, items)
    finally:
        await foundry.close()


def main() -> int:
    p = argparse.ArgumentParser()
    p.add_argument("what", choices=["evaluator", "writer"])
    p.add_argument("--version", type=int, default=1, help="of the prompt being tested")
    p.add_argument("--evaluator-version", type=int, default=1, help="used by the writer eval")
    p.add_argument("--runs", type=int, default=2, help="evaluator only")
    p.add_argument("--all", action="store_true", help="writer only: every exception")
    p.add_argument("--only", help="writer only: every exception of one kind, e.g. missing_po_ref")
    a = p.parse_args()
    if a.what == "evaluator":
        a.evaluator_version = a.version
    writer = load_prompt("exception-writer.system", a.version if a.what == "writer" else 1)
    evaluator = load_prompt("exception-evaluator.system", a.evaluator_version)
    needed = [evaluator] if a.what == "evaluator" else [writer, evaluator]
    for prompt in needed:
        if "TODO" in prompt.text:
            p.error(f"{prompt.id} v{prompt.version} still has TODOs")
    items = []
    if a.what == "writer":
        items = exception_facts()
        if a.only:
            items = [i for i in items if i[1] == a.only]
        elif not a.all:
            items = one_per_kind(items)
    return asyncio.run(with_model(a, writer, evaluator, items))


if __name__ == "__main__":
    raise SystemExit(main())
