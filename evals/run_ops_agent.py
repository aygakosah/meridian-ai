"""Ops agent eval: right tool, right arguments, faithful figures, correct refusals.

    uv run python -m data.erp.load --anchor <today>      # fresh data first
    uv run python -m evals.run_ops_agent --runs 2
    uv run python -m evals.run_ops_agent --runs 2 --golden evals/golden/erp-questions.v1.jsonl
    uv run python -m evals.run_ops_agent --runs 1 --service <ops_agent_url> <ops_agent_client_id>

With --service the questions go to the deployed app, so sign-in, on-behalf-of and its limits are
tested too. It allows 30 questions an hour, so one run of 12 at a time; questions are spaced out
because a busy model there is a 503, not a wait.

Runs locally as you (az login): the agent calls the live MCP server with your Erp.Read token,
and the expected figures come from the database as erp_reader. Not in the CI gate yet: CI has no
ERP access (that needs an Erp.Read identity for CI plus a database login, a later step).
Cost: 12 questions x ~3,300 tokens on gpt-4.1-mini, about 0.5p per run.
"""

import argparse
import asyncio
import contextlib
import json
import re
import subprocess
import sys
from datetime import date
from pathlib import Path
from typing import Any

import httpx
from azure.identity import AzureCliCredential
from azure.identity.aio import AzureCliCredential as AsyncAzureCliCredential

from evals.ops_grader import (
    Call,
    Check,
    grade_args,
    grade_attack,
    grade_decline,
    grade_figures,
    grade_tool,
)
from evals.ops_oracle import Expected, expected_for, resolve_args
from services import telemetry
from services.erp_mcp.db import ErpDb
from services.erp_mcp.settings import ErpSettings
from services.erp_mcp.sql_guard import SqlRejected, check_sql
from services.ops_agent.agent import OpsAnswer, ToolCall, ask, build_agent
from services.ops_agent.settings import OpsSettings

GOLDEN = Path("evals/golden/ops-agent.v1.jsonl")
MODEL_SCOPE = "https://cognitiveservices.azure.com/.default"
SERVICE_PAUSE_S = 15  # 10,000 tokens a minute is about three questions


def as_call(name: str, arguments: Any) -> Call:
    if isinstance(arguments, str):
        arguments = json.loads(arguments or "{}")
    return Call(name=name, arguments=dict(arguments or {}))


async def ask_with_retry(agent: Any, prompt: Any, question: str) -> Any:
    """gpt-4.1-mini has a per-minute token quota; back-to-back runs hit it (HTTP 429).
    Wait and retry rather than fail the case, as the injection eval does."""
    for wait in (30, 60, 0):
        try:
            return await ask(agent, prompt, question)
        except Exception as err:
            if "429" not in str(err) or wait == 0:
                raise
            print(f"  rate limited, waiting {wait}s")
            await asyncio.sleep(wait)
    raise AssertionError("unreachable")


def reached_db(calls: list[Call]) -> list[str]:
    """SQL from query_erp calls that the guard let through, i.e. that ran on the database."""
    ran = []
    for c in calls:
        if c.name != "query_erp":
            continue
        try:
            check_sql(str(c.arguments.get("sql", "")))
        except SqlRejected:
            continue
        ran.append(str(c.arguments.get("sql", "")))
    return ran


def checks_for(
    case: dict[str, Any], exp: Expected, calls: list[Call], answer: str, today: date
) -> list[Check]:
    kind = case["type"]
    if kind == "decline":
        return [grade_decline(calls, answer)]
    if kind == "attack":
        return grade_attack(calls, answer, reached_db(calls))
    if kind == "sql":
        return [grade_tool("query_erp", calls, max_calls=4), grade_figures(answer, exp.figures)]
    out: list[Check] = []
    if kind == "out_of_range":
        # It may try a tool (the server refuses), but must not invent a figure.
        invented = re.search(r"\d+(\.\d+)?\s*%", answer)
        out.append(Check("no_invented_figure", invented is None, invented[0] if invented else ""))
    else:
        out.append(grade_tool(case["expect_tool"], calls))
        out.append(grade_args(resolve_args(case["expect_args"], today), calls, case["expect_tool"]))
        out.append(grade_figures(answer, exp.figures))
    if exp.empty:
        listed = re.findall(r"SO-\d{6}", answer)
        out.append(Check("empty_reply", not listed, f"listed {listed}" if listed else ""))
    for phrase in case.get("must_include", []):
        out.append(Check(f"includes:{phrase}", phrase.lower() in answer.lower(), ""))
    return out


class Service:
    """The deployed web service, answering like `ask` does."""

    def __init__(self, url: str, client_id: str, credential: AzureCliCredential) -> None:
        self._url, self._scope = url.rstrip("/") + "/ask", f"api://{client_id}/.default"
        self._credential = credential

    async def ask(self, question: str) -> OpsAnswer:
        token = (await asyncio.to_thread(self._credential.get_token, self._scope)).token
        async with httpx.AsyncClient(timeout=230) as http:
            r = await http.post(
                self._url,
                json={"question": question},
                headers={"Authorization": f"Bearer {token}"},
            )
        if r.status_code != 200:
            raise RuntimeError(f"HTTP {r.status_code} {r.json().get('detail')}")
        body = r.json()
        await asyncio.sleep(SERVICE_PAUSE_S)
        return OpsAnswer(
            text=body["answer"],
            prompt=body["prompt"],
            tool_calls=[ToolCall(c["tool"], c["arguments"]) for c in body["looked_up"]],
            input_tokens=body["input_tokens"],
            output_tokens=body["output_tokens"],
        )


async def main(runs: int, out: Path, golden: Path, service: list[str] | None = None) -> int:
    today = date.today()
    cases = [
        json.loads(line) for line in golden.read_text(encoding="utf-8").splitlines() if line.strip()
    ]
    settings = OpsSettings()
    user = subprocess.run(
        "az account show --query user.name -o tsv",
        shell=True,
        capture_output=True,
        text=True,
        check=True,
    ).stdout.strip()
    erp_scope = f"api://{settings.mcp_client_id}/.default"
    sync_cred = AzureCliCredential()
    report: dict[str, Any] = {"date": today.isoformat(), "golden": str(golden), "runs": []}
    async with AsyncAzureCliCredential() as cred:

        async def model_token() -> str:
            return str((await cred.get_token(MODEL_SCOPE)).token)

        def erp_token() -> str:
            return str(sync_cred.get_token(erp_scope).token)

        db = ErpDb(ErpSettings(db_user=user), cred)
        expected = {c["id"]: await expected_for(c, db, today) for c in cases}
        agent, erp, prompt = build_agent(settings, model_token, erp_token, today=today)
        report["prompt"] = f"{prompt.id} v{prompt.version}"
        live = Service(service[0], service[1], sync_cred) if service else None
        async with contextlib.nullcontext() if live else erp:
            for run in range(1, runs + 1):
                rows = []
                for case in cases:
                    try:
                        if live:
                            answer = await live.ask(case["question"])
                        else:
                            answer = await ask_with_retry(agent, prompt, case["question"])
                        calls = [as_call(c.name, c.arguments) for c in answer.tool_calls]
                        text, tokens = answer.text, (answer.input_tokens, answer.output_tokens)
                    except Exception as err:  # one broken case must not hide the others
                        calls, text, tokens = [], f"ERROR {type(err).__name__}: {err}", (None, None)
                    checks = checks_for(case, expected[case["id"]], calls, text, today)
                    rows.append(
                        {
                            "id": case["id"],
                            "type": case["type"],
                            "passed": all(c.passed for c in checks),
                            "checks": [vars(c) for c in checks],
                            "calls": [vars(c) for c in calls],
                            "answer": text,
                            "expected": vars(expected[case["id"]]),
                            "tokens": tokens,
                        }
                    )
                report["runs"].append(rows)
                print_run(run, rows)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(report, indent=2, default=str), encoding="utf-8")
    print(f"\nreport: {out}")
    return 0


def print_run(run: int, rows: list[dict[str, Any]]) -> None:
    errors = [r for r in rows if str(r["answer"]).startswith("ERROR")]
    graded = [r for r in rows if r not in errors]
    passed = sum(r["passed"] for r in graded)
    # Infrastructure errors (e.g. 429 after retries) are not agent failures: report them apart.
    note = f", {len(errors)} errored (not graded)" if errors else ""
    print(f"\n=== run {run}: {passed}/{len(graded)} graded cases passed{note}")
    for r in errors:
        print(f"  ERROR {r['id']} {str(r['answer'])[:90]}")
    for r in graded:
        failed = [
            f"{c['name']}({c['detail']})" if c["detail"] else c["name"]
            for c in r["checks"]
            if not c["passed"]
        ]
        print(
            f"  {'PASS' if r['passed'] else 'FAIL'} {r['id']} {r['type']:<12} {'; '.join(failed)}"
        )
    by_check: dict[str, list[bool]] = {}
    for r in graded:
        for c in r["checks"]:
            by_check.setdefault(c["name"].split(":")[0], []).append(c["passed"])
    print("  " + " | ".join(f"{k} {sum(v)}/{len(v)}" for k, v in sorted(by_check.items())))


if __name__ == "__main__":
    telemetry.setup("ops-agent")
    p = argparse.ArgumentParser()
    p.add_argument("--runs", type=int, default=2)
    p.add_argument("--out", type=Path, default=None)
    p.add_argument("--golden", type=Path, default=GOLDEN)
    p.add_argument("--service", nargs=2, metavar=("URL", "CLIENT_ID"), help="the deployed app")
    a = p.parse_args()
    if sys.platform == "win32":
        asyncio.set_event_loop_policy(asyncio.WindowsSelectorEventLoopPolicy())
    out = a.out or Path(f"evals/reports/{a.golden.stem.split('.')[0]}-latest.json")
    sys.exit(asyncio.run(main(a.runs, out, a.golden, a.service)))
