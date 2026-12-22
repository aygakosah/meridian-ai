"""Extraction eval: every field Document Intelligence read, against the ground truth.

    uv run python -m data.ap.generate --anchor 2026-12-21     # first: the invoices
    uv run python -m evals.run_ap_extraction                  # reads cached results if present

Results are cached in data/ap/out/di/, so re-running the eval costs nothing; pass --refresh to
call the service again (about 76p for 100 one-page invoices at £7.63 per 1,000 pages).
Also answers one design question: does a low confidence score actually predict a wrong field?
"""

from __future__ import annotations

import argparse
import asyncio
import hashlib
import json
from datetime import date
from decimal import Decimal
from pathlib import Path
from typing import Any

from azure.ai.documentintelligence.aio import DocumentIntelligenceClient
from azure.identity.aio import AzureCliCredential

from services.ap.extract import ExtractedInvoice, analyse, from_result, result_from_json

OUT = Path("data/ap/out")
ENDPOINT = "https://ais-meridian-dev-6600.cognitiveservices.azure.com"
PRICE_PER_PAGE_GBP = 7.6251 / 1000
HEADER_FIELDS = [
    "supplier_name",
    "invoice_number",
    "invoice_date",
    "due_date",
    "net",
    "vat",
    "total",
]
LINE_FIELDS = ["description", "qty", "unit_price", "line_total", "po_ref"]


def _same(field: str, want: Any, got: Any) -> bool:
    if want is None or got is None:
        return want is None and got is None
    if field in ("net", "vat", "total", "unit_price", "line_total", "qty"):
        return Decimal(str(want)) == Decimal(str(got))
    if field in ("invoice_date", "due_date"):
        return bool(date.fromisoformat(str(want)) == got)
    return bool(str(want).strip().casefold() == str(got).strip().casefold())


def compare(truth: dict[str, Any], got: ExtractedInvoice) -> list[tuple[str, bool, float | None]]:
    """One (field, correct, confidence) per field; line fields are named line.<field>."""
    rows = [(f, _same(f, truth[f], getattr(got, f)), got.confidence.get(f)) for f in HEADER_FIELDS]
    rows.append(("line_count", len(truth["lines"]) == len(got.lines), None))
    for want, line in zip(truth["lines"], got.lines, strict=False):
        for f in LINE_FIELDS:
            rows.append((f"line.{f}", _same(f, want[f], getattr(line, f)), line.confidence.get(f)))
    return rows


async def extract_all(
    ids: list[str], refresh: bool, concurrency: int
) -> dict[str, ExtractedInvoice]:
    cache = OUT / "di"
    cache.mkdir(parents=True, exist_ok=True)
    gate = asyncio.Semaphore(concurrency)
    calls = 0

    async def one(client: DocumentIntelligenceClient, inv_id: str) -> tuple[str, ExtractedInvoice]:
        nonlocal calls
        pdf = (OUT / "invoices" / f"{inv_id}.pdf").read_bytes()
        # Named by content: regenerate an invoice and its old result can't be reused by mistake.
        path = cache / f"{inv_id}-{hashlib.sha256(pdf).hexdigest()[:12]}.json"
        if path.exists() and not refresh:
            return inv_id, from_result(
                result_from_json(json.loads(path.read_text(encoding="utf-8")))
            )
        async with gate:
            result = await analyse(client, pdf)
        calls += 1
        path.write_text(json.dumps(result.as_dict()), encoding="utf-8")
        return inv_id, from_result(result)

    async with AzureCliCredential() as cred, DocumentIntelligenceClient(ENDPOINT, cred) as client:
        pairs = await asyncio.gather(*(one(client, i) for i in ids))
    print(
        f"service calls: {calls} (~£{calls * PRICE_PER_PAGE_GBP:.2f}); cached: {len(ids) - calls}"
    )
    return dict(pairs)


def summarise(results: list[tuple[str, list[tuple[str, bool, float | None]]]]) -> dict[str, Any]:
    by_field: dict[str, list[tuple[bool, float | None]]] = {}
    for _, rows in results:
        for f, ok, conf in rows:
            by_field.setdefault(f, []).append((ok, conf))
    fields = {
        f: {
            "accuracy": round(sum(ok for ok, _ in v) / len(v), 3),
            "wrong": sum(not ok for ok, _ in v),
            "n": len(v),
        }
        for f, v in by_field.items()
    }
    perfect = sum(all(ok for _, ok, _ in rows) for _, rows in results)
    # Would flagging low-confidence fields catch the errors? Count both sides of the trade.
    scored = [(ok, c) for v in by_field.values() for ok, c in v if c is not None]
    flags = {}
    for threshold in (0.5, 0.7, 0.8, 0.9):
        caught = sum(1 for ok, c in scored if not ok and c < threshold)
        errors = sum(1 for ok, _ in scored if not ok)
        false_alarms = sum(1 for ok, c in scored if ok and c < threshold)
        flags[str(threshold)] = {
            "errors_caught": f"{caught}/{errors}",
            "right_fields_flagged": false_alarms,
        }
    return {
        "invoices": len(results),
        "all_fields_right": perfect,
        "fields": fields,
        "confidence_flagging": flags,
        "wrong_examples": [
            {"invoice": inv, "field": f, "confidence": c}
            for inv, rows in results
            for f, ok, c in rows
            if not ok
        ][:30],
    }


def main() -> None:
    p = argparse.ArgumentParser()
    p.add_argument("--refresh", action="store_true", help="call the service even if cached")
    p.add_argument("--concurrency", type=int, default=4)
    p.add_argument("--limit", type=int, default=0)
    p.add_argument("--out", type=Path, default=Path("evals/reports/ap-extraction-latest.json"))
    a = p.parse_args()
    truth = [json.loads(line) for line in (OUT / "ground_truth.jsonl").open(encoding="utf-8")]
    if a.limit:
        truth = truth[: a.limit]
    got = asyncio.run(extract_all([t["invoice_id"] for t in truth], a.refresh, a.concurrency))
    results = [(t["invoice_id"], compare(t, got[t["invoice_id"]])) for t in truth]
    report = summarise(results)
    a.out.parent.mkdir(parents=True, exist_ok=True)
    a.out.write_text(json.dumps(report, indent=2), encoding="utf-8")
    print(f"\n{report['all_fields_right']}/{report['invoices']} invoices with every field right\n")
    print(f"{'field':<18} {'accuracy':>8} {'wrong':>6}")
    for f, s in report["fields"].items():
        print(f"{f:<18} {s['accuracy']:>8.1%} {s['wrong']:>6}")
    print("\nflag fields below confidence t:  errors caught | right fields flagged")
    for t, s in report["confidence_flagging"].items():
        print(f"  t={t:<4} {s['errors_caught']:>8} | {s['right_fields_flagged']}")
    print(f"\nreport: {a.out}")


if __name__ == "__main__":
    main()
