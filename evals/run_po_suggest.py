"""PO suggestion eval: does the prompt recognise the same product in a supplier's wording?

    uv run python -m evals.run_po_suggest --runs 2        # az login, KA_AZURE_ENDPOINT
    uv run python -m evals.run_po_suggest --catalogue     # 24 more: every product, reworded,
                                                          # against that supplier's whole range

The two mistakes are not equal. A MISSED match costs a clerk a few minutes. A WRONG one puts a
plausible mistake in front of a busy clerk, one click from paying against the wrong PO. So wrong
matches are counted apart, and any of them fails the run.
"""

from __future__ import annotations

import argparse
import asyncio
import json
from decimal import Decimal
from pathlib import Path
from typing import Any

from data.ap.generate import SUPPLIER_WORDING
from data.erp.generate import PRODUCT_WORDS
from services.ap.erp import PoRecord
from services.ap.suggest import SameProduct, user_message
from services.knowledge.app import cost_usd
from services.knowledge.llm import FoundryChatClient, ModelUnavailableError, ParsedResult
from services.knowledge.prompts import Prompt, load_prompt
from services.knowledge.settings import Settings

GOLDEN = Path("evals/golden/po-suggest.v1.jsonl")


def candidates(case: dict[str, Any]) -> list[PoRecord]:
    return [
        PoRecord(po_id, "S00", "LDS", desc, 1, Decimal(1), 1, "")
        for po_id, desc in case["candidates"].items()
    ]


def grade(case: dict[str, Any], got: list[str]) -> str:
    """right | missed (left out a real match) | wrong (named a PO that isn't the product)"""
    acceptable = [set(case["want"]), *(set(x) for x in case.get("also_ok", []))]
    if set(got) in acceptable:
        return "right"
    return "wrong" if set(got) - set(case["want"]) else "missed"


def catalogue_cases() -> list[dict[str, Any]]:
    cases = []
    for descriptions in PRODUCT_WORDS.values():
        ids = {f"PO-{n}": d for n, d in enumerate(descriptions, 1)}
        for po_id, d in ids.items():
            line = SUPPLIER_WORDING[d]
            cases.append({"id": d, "tests": line, "line": line, "candidates": ids, "want": [po_id]})
    return cases


async def ask(
    llm: FoundryChatClient, prompt: Prompt, settings: Settings, case: dict[str, Any]
) -> ParsedResult[SameProduct]:
    for wait in (15, 30, 0):  # the dev deployment has a small per-minute quota
        try:
            return await llm.parse(
                system=prompt.text,
                user=user_message(case["line"], candidates(case)),
                schema=SameProduct,
                deployment=settings.deployment,
            )
        except ModelUnavailableError:
            if not wait:
                raise
            await asyncio.sleep(wait)
    raise AssertionError("unreachable")


async def main() -> int:
    p = argparse.ArgumentParser()
    p.add_argument("--version", type=int, default=1)
    p.add_argument("--runs", type=int, default=2)
    p.add_argument("--catalogue", action="store_true")
    p.add_argument("--out", type=Path, default=Path("evals/reports/po-suggest-latest.json"))
    a = p.parse_args()
    prompt = load_prompt("po-suggest.system", a.version)
    if "TODO" in prompt.text:
        p.error("the prompt still has TODOs: agents/prompts/po-suggest.system.v1.md")
    settings = Settings()  # type: ignore[call-arg]  # from KA_ environment variables
    llm = FoundryChatClient(settings)
    cases = [json.loads(line) for line in GOLDEN.open(encoding="utf-8")]
    if a.catalogue:
        cases = catalogue_cases()
    gate = asyncio.Semaphore(4)

    async def one(case: dict[str, Any]) -> ParsedResult[SameProduct]:
        async with gate:
            return await ask(llm, prompt, settings, case)

    runs, cost, wrong = [], 0.0, 0
    try:
        for n in range(1, a.runs + 1):
            results = await asyncio.gather(*(one(c) for c in cases))
            rows = []
            for c, r in zip(cases, results, strict=True):
                cost += cost_usd(r.input_tokens, r.output_tokens, settings, strong=False)
                verdict = grade(c, r.value.po_ids)
                rows.append({"id": c["id"], "verdict": verdict, "answer": r.value.model_dump()})
            tally = {v: sum(x["verdict"] == v for x in rows) for v in ("right", "missed", "wrong")}
            wrong += tally["wrong"]
            runs.append(rows)
            print(f"run {n}: {tally['right']}/{len(rows)} right, {tally['missed']} missed, "
                  f"{tally['wrong']} WRONG")  # fmt: skip
            for c, x in zip(cases, rows, strict=True):
                if x["verdict"] != "right":
                    ans = x["answer"]
                    print(f"  {c['id']} {x['verdict']} ({c['tests']}): want {c['want']}, "
                          f"got {ans['po_ids']}. {ans['reasoning']}")  # fmt: skip
    finally:
        await llm.close()
    print(f"cost: ${cost:.4f}")
    a.out.parent.mkdir(parents=True, exist_ok=True)
    a.out.write_text(json.dumps({"version": a.version, "runs": runs}, indent=1), encoding="utf-8")
    return 1 if wrong else 0


if __name__ == "__main__":
    raise SystemExit(asyncio.run(main()))
