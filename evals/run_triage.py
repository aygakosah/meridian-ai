"""Offline eval: run the golden triage emails through the real model and score each field.

Run from the repo root (after `az login`; ~22 model calls, well under 1p):
    uv run python -m evals.run_triage
    uv run python -m evals.run_triage --golden evals/golden/triage.v1.jsonl --prompt-version 1

Uses the same code path as POST /triage (services.knowledge.triage.triage_email).
Exit code 1 if any field is below its threshold in THRESHOLDS.
"""

import argparse
import asyncio
import json
import sys
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from services.knowledge.app import cost_usd
from services.knowledge.llm import FoundryChatClient, ModelOutputError, ModelUnavailableError
from services.knowledge.prompts import load_prompt
from services.knowledge.settings import Settings
from services.knowledge.triage import triage_email

FIELDS = ["category", "urgency", "order_id", "needs_human"]

# Minimum accuracy per field (0.0–1.0) before this eval fails. Learner's recommendation to
# Priya, 2026-12-05, from prompt v3 on 22 cases (one case = 4.5%).
THRESHOLDS: dict[str, float] = {
    "category": 0.95,
    "urgency": 0.87,
    "order_id": 1.0,  # also enforced in code (verify_order_id)
    "needs_human": 0.95,
}

CONCURRENCY = 1  # dev deployment has 10K TPM: parallel calls hit 429s (seen in the first run)


def grade(expected: dict[str, Any], actual: dict[str, Any]) -> dict[str, bool]:
    """Exact match per field. (order_id: null must stay null; a guessed ID is wrong.)"""
    return {field: expected[field] == actual.get(field) for field in FIELDS}


async def run_case(
    case: dict[str, Any], client: FoundryChatClient, settings: Settings, sem: asyncio.Semaphore
) -> dict[str, Any]:
    prompt = load_prompt(settings.triage_prompt_id, settings.triage_prompt_version)
    async with sem:
        try:
            result = await triage_email(client, prompt, case["email"])
        except (ModelUnavailableError, ModelOutputError) as err:
            # Counts as wrong on every field: an unusable answer is a failure, not a skip.
            return {
                "id": case["id"],
                "tags": case["tags"],
                "error": str(err),
                "scores": dict.fromkeys(FIELDS, False),
                "cost_usd": 0.0,
            }
    actual = result.value.model_dump()
    return {
        "id": case["id"],
        "tags": case["tags"],
        "expected": case["expected"],
        "actual": actual,
        "scores": grade(case["expected"], actual),
        "cost_usd": cost_usd(result.input_tokens, result.output_tokens, settings),
        "latency_ms": result.latency_ms,
    }


async def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--golden", default="evals/golden/triage.v1.jsonl")
    parser.add_argument("--out", default=None, help="report path (default: timestamped)")
    parser.add_argument("--prompt-version", type=int, default=None)
    args = parser.parse_args()

    settings = Settings()  # type: ignore[call-arg]  # KA_AZURE_ENDPOINT from env or .env
    if args.prompt_version is not None:
        settings.triage_prompt_version = args.prompt_version
    lines = Path(args.golden).read_text(encoding="utf-8").splitlines()
    cases = [json.loads(line) for line in lines if line.strip()]

    client = FoundryChatClient(settings)
    try:
        sem = asyncio.Semaphore(CONCURRENCY)
        results = await asyncio.gather(*(run_case(c, client, settings, sem) for c in cases))
    finally:
        await client.close()

    n = len(results)
    accuracy = {f: sum(r["scores"][f] for r in results) / n for f in FIELDS}
    total_cost = sum(r["cost_usd"] for r in results)

    print(f"\nprompt {settings.triage_prompt_id} v{settings.triage_prompt_version}, {n} cases")
    for field in FIELDS:
        bar = THRESHOLDS.get(field)
        status = "" if bar is None else ("PASS" if accuracy[field] >= bar else "FAIL")
        print(
            f"  {field:<12} {accuracy[field]:6.1%}  {'' if bar is None else f'>= {bar:.0%}'} "
            f"{status}"
        )
    print(f"  cost ${total_cost:.5f}")

    print("\nmisses:")
    for r in results:
        wrong = [f for f in FIELDS if not r["scores"][f]]
        if not wrong:
            continue
        if "error" in r:
            print(f"  {r['id']} {r['tags']}: ERROR {r['error']}")
            continue
        detail = ", ".join(f"{f}: want {r['expected'][f]!r} got {r['actual'][f]!r}" for f in wrong)
        print(f"  {r['id']} {r['tags']}: {detail}")

    stamp = datetime.now(UTC).strftime("%Y%m%dT%H%M%SZ")
    report = (
        Path(args.out)
        if args.out
        else Path("evals/reports") / f"triage-v{settings.triage_prompt_version}-{stamp}.json"
    )
    report.write_text(
        json.dumps({"accuracy": accuracy, "cost_usd": total_cost, "results": results}, indent=2),
        encoding="utf-8",
    )
    print(f"\nreport: {report}")

    failed = [f for f, bar in THRESHOLDS.items() if accuracy[f] < bar]
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(asyncio.run(main()))
