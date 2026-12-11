"""Test the judge before trusting it: does it agree with hand-labelled answers?

Each case in evals/golden/judge-calibration.v1.jsonl is an answer with a known flaw (or none)
and the labels a careful human would give. A judge that misses "30 days [S1]" when S1 says
14 days would make every later faithfulness score meaningless.

    uv run python -m evals.run_judge_calibration --runs 2    # az login, KA_AZURE_ENDPOINT

Cost: 8 cases on gpt-4o, ~1K tokens each: about 2p per run.
"""

import argparse
import asyncio
import json
from pathlib import Path
from typing import Any

from evals.grounded_judge import faithful, faithfulness, judge_grounded
from services.knowledge.app import cost_usd
from services.knowledge.llm import FoundryChatClient
from services.knowledge.prompts import load_prompt
from services.knowledge.retrieval import Source
from services.knowledge.settings import Settings

JUDGE_PROMPT = ("grounded-judge", 1)


def to_sources(raw: list[dict[str, str]]) -> list[Source]:
    return [
        Source(
            sid=s["sid"],
            chunk_id=f"cal-{s['sid']}",
            doc_id="calibration",
            title=s["title"],
            section=s["section"],
            effective_date="2025-01-01",
            source_file="calibration.docx",
            content=s["content"],
        )
        for s in raw
    ]


async def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--golden", default="evals/golden/judge-calibration.v1.jsonl")
    parser.add_argument("--runs", type=int, default=1)
    parser.add_argument("--version", type=int, default=JUDGE_PROMPT[1])
    parser.add_argument("--out", default="evals/reports/judge-calibration-latest.json")
    args = parser.parse_args()

    settings = Settings()  # type: ignore[call-arg]
    lines = Path(args.golden).read_text(encoding="utf-8").splitlines()
    cases = [json.loads(line) for line in lines if line.strip()]
    prompt = load_prompt(JUDGE_PROMPT[0], args.version)
    llm = FoundryChatClient(settings)
    print(f"{len(cases)} labelled answers, judge {prompt.id} v{prompt.version} on gpt-4o")

    runs: list[list[dict[str, Any]]] = []
    cost = 0.0
    try:
        for n in range(1, args.runs + 1):
            rows = []
            for case in cases:
                result = await judge_grounded(
                    llm,
                    prompt,
                    settings.strong_deployment,
                    case["question"],
                    to_sources(case["sources"]),
                    case["answer"],
                )
                cost += cost_usd(result.input_tokens, result.output_tokens, settings, strong=True)
                v = result.value
                rows.append(
                    {
                        "id": case["id"],
                        "flaw": case["flaw"],
                        "faithful_ok": faithful(v) == case["faithful"],
                        "relevant_ok": v.relevant == case["relevant"],
                        "faithfulness": faithfulness(v),
                        "verdict": v.model_dump(),
                    }
                )
            runs.append(rows)
            f_ok = sum(r["faithful_ok"] for r in rows)
            r_ok = sum(r["relevant_ok"] for r in rows)
            print(
                f"  run {n}: faithful agrees {f_ok}/{len(rows)}, relevant agrees {r_ok}/{len(rows)}"
            )
            for r in rows:
                if not (r["faithful_ok"] and r["relevant_ok"]):
                    what = [k for k in ("faithful_ok", "relevant_ok") if not r[k]]
                    print(f"    {r['id']} ({r['flaw']}): disagrees on {what}")
    finally:
        await llm.close()
    print(f"  judge cost: ${cost:.4f}")
    out = Path(args.out)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps({"prompt_version": prompt.version, "runs": runs}, indent=2), "utf-8")
    print(f"\n  report: {out}")
    return 0


if __name__ == "__main__":
    raise SystemExit(asyncio.run(main()))
