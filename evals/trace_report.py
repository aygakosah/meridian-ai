"""Cost, time and outcome per task, from a local trace file (Week 9).

    $env:MERIDIAN_TRACE_FILE = "evals/reports/trace.jsonl"     # then run anything
    uv run python -m evals.trace_report evals/reports/trace.jsonl

The Azure workbook (infra/envs/dev/observability.tf) shows the same figures from live traffic.
"""

from __future__ import annotations

import argparse
import json
from collections import Counter, defaultdict
from pathlib import Path
from statistics import mean, median
from typing import Any


def p95(values: list[float]) -> float:
    ordered = sorted(values)
    return ordered[min(len(ordered) - 1, round(0.95 * (len(ordered) - 1)))]


def report(rows: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """One line for each task name and variant."""
    groups: dict[tuple[str, str], list[dict[str, Any]]] = defaultdict(list)
    for r in rows:
        a = r["attributes"]
        if "meridian.task" in a:
            groups[a["meridian.task"], str(a.get("meridian.variant", ""))].append(r)
    out = []
    for (name, variant), tasks in sorted(groups.items()):
        a = [t["attributes"] for t in tasks]
        out.append(
            {
                "task": f"{name} ({variant})" if variant else name,
                "count": len(tasks),
                "usd": mean(x["meridian.cost_usd"] for x in a),
                "calls": mean(x["meridian.model_calls"] for x in a),
                "tokens": mean(x["meridian.tokens_in"] + x["meridian.tokens_out"] for x in a),
                "median_s": median(t["ms"] for t in tasks) / 1000,
                "p95_s": p95([t["ms"] for t in tasks]) / 1000,
                "unpriced": sum(x["meridian.unpriced_calls"] for x in a),
                "outcomes": dict(Counter(x["meridian.outcome"] for x in a)),
            }
        )
    return out


def main() -> None:
    p = argparse.ArgumentParser()
    p.add_argument("file", type=Path)
    lines = report([json.loads(x) for x in p.parse_args().file.open(encoding="utf-8")])
    print(f"{'task':<28}{'n':>4}{'$/task':>9}{'calls':>7}{'tokens':>8}{'med s':>7}{'p95 s':>7}")
    for x in lines:
        print(
            f"{x['task']:<28}{x['count']:>4}{x['usd']:>9.4f}{x['calls']:>7.1f}{x['tokens']:>8.0f}"
            f"{x['median_s']:>7.1f}{x['p95_s']:>7.1f}  {x['outcomes']}"
            + (f"  UNPRICED CALLS: {x['unpriced']}" if x["unpriced"] else "")
        )


if __name__ == "__main__":
    main()
