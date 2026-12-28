"""Put the demo back to a clean start. Dev only: it deletes every invoice, plan and note.

    uv run python -m data.demo.reset          # says what it would delete, and changes nothing
    uv run python -m data.demo.reset --yes

1. Loads the ERP again, dated today. Demo data goes stale: a delivery "due in two days" soon isn't.
2. Empties the invoice and late-delivery tables. You stay an approver.
3. Sends six invoices through the live service, so the screens show real results.
4. Writes four more PDFs to data/demo/out, to add in front of people.

Step 3 also checks sign-in, reading, matching, notes and posting. If it passes, the demo will work.
Needs `az login` and a running database. Takes about two minutes and costs about 5p.
"""

from __future__ import annotations

import argparse
import json
import subprocess
import sys
import time
from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
from datetime import date
from pathlib import Path
from typing import Any

import httpx
import psycopg
from azure.identity import AzureCliCredential
from psycopg import sql

from data.ap.generate import APPROVAL_THRESHOLD, Invoice, generate_ap
from data.ap.render import render_invoice
from data.erp.load import connect, load

OUT = Path(__file__).parent / "out"
STARTED = [("ap", "invoices"), ("late", "cases"), ("late", "notes")]
POSTING_LIMIT_S = 240  # the worker starts from nothing, so the first posting takes about a minute


@dataclass(frozen=True)
class Pick:
    name: str  # what the file is called, so the presenter knows which one to drop in
    invoice: Invoice
    ends_as: str  # the status it must reach


def choose(invoices: list[Invoice]) -> tuple[list[Pick], list[Pick]]:
    """The invoices already there when the demo starts, and the ones to add during it."""
    used: set[str] = set()

    def take(name: str, ends_as: str, fits: Callable[[Invoice], bool]) -> Pick:
        found = next(i for i in invoices if i.invoice_id not in used and fits(i))
        used.add(found.invoice_id)
        return Pick(name, found, ends_as)

    def clean(i: Invoice) -> bool:
        return i.planted is None and i.duplicate_of is None

    def small(i: Invoice) -> bool:
        return clean(i) and i.net <= APPROVAL_THRESHOLD

    def large(i: Invoice) -> bool:
        return clean(i) and i.net > APPROVAL_THRESHOLD

    resend = take("4 Sent twice", "exception", lambda i: i.planted == "resend")
    start = [
        take("Original", "posted", lambda i: i.invoice_id == resend.invoice.duplicate_of),
        take("Matches", "posted", small),
        take("Needs approval", "awaiting_approval", large),
        take("Not delivered yet", "on_hold", lambda i: i.planted == "not_received"),
        take("Price too high", "exception", lambda i: i.planted == "price_over"),
        take("No order number", "exception", lambda i: i.planted == "missing_po_ref"),
    ]
    live = [
        take("1 Matches the order", "posted", small),
        take("2 Needs approval", "awaiting_approval", large),
        take("3 Price too high", "exception", lambda i: i.planted == "price_over"),
        resend,
    ]
    return start, live


def counts(conn: psycopg.Connection) -> dict[str, int]:
    out = {}
    for schema, table in STARTED:
        found = conn.execute(
            sql.SQL("SELECT count(*) FROM {}").format(sql.Identifier(schema, table))
        ).fetchone()
        assert found
        out[f"{schema}.{table}"] = int(found[0])
    return out


def clear(conn: psycopg.Connection) -> None:
    """Empty both workflows. Approvers stay, except the made-up ones left by data.ap.live_check."""
    conn.execute(
        """TRUNCATE ap.invoices, ap.billed, ap.postings, ap.outbox, ap.events,
                    late.cases, late.notes, late.events RESTART IDENTITY"""
    )
    conn.execute("DELETE FROM ap.approvers WHERE oid LIKE 'test-%'")


def invoice_service() -> tuple[str, str]:
    """The live service's address and client id, from Terraform."""
    done = subprocess.run(
        ["terraform", "-chdir=infra/envs/dev", "output", "-json"],
        capture_output=True, text=True, check=True,
    )  # fmt: skip
    found = json.loads(done.stdout)
    return found["ap_url"]["value"], found["ap_client_id"]["value"]


def send(client: httpx.Client, pick: Pick, pdf: Path) -> str:
    reply = client.post(
        "/invoices", content=pdf.read_bytes(), headers={"Content-Type": "application/pdf"}
    )
    if reply.status_code != 200:
        raise SystemExit(f"{pick.name}: the service answered {reply.status_code} {reply.text}")
    return str(reply.json()["invoice_id"])


def fill(picks: list[Pick], folder: Path) -> bool:
    """Send the invoices through the live service and wait until each one is where it should be."""
    url, client_id = invoice_service()
    token = AzureCliCredential().get_token(f"api://{client_id}/.default").token
    with httpx.Client(
        base_url=url, headers={"Authorization": f"Bearer {token}"}, timeout=120
    ) as client:
        with ThreadPoolExecutor(3) as pool:
            ids = list(pool.map(lambda p: send(client, p, folder / f"{p.name}.pdf"), picks))
        give_up = time.monotonic() + POSTING_LIMIT_S
        while True:
            listed: list[dict[str, Any]] = client.get("/invoices").raise_for_status().json()
            now = {i["invoice_id"]: i["status"] for i in listed}
            moving = any(now.get(i) == "ready_to_post" for i in ids)
            if not moving or time.monotonic() > give_up:
                break
            time.sleep(5)
    good = True
    for invoice_id, pick in zip(ids, picks, strict=True):
        ok = now.get(invoice_id) == pick.ends_as
        good &= ok
        wanted = "" if ok else f", wanted {pick.ends_as}"
        print(f"{'PASS' if ok else 'FAIL'}  {pick.name}: {now.get(invoice_id)}{wanted}")
    return good


def write(picks: list[Pick], folder: Path) -> None:
    folder.mkdir(parents=True, exist_ok=True)
    for old in folder.glob("*.pdf"):  # yesterday's files no longer match today's orders
        old.unlink()
    for pick in picks:
        render_invoice(pick.invoice, folder / f"{pick.name}.pdf")


def main() -> None:
    p = argparse.ArgumentParser(description="Put the demo back to a clean start (dev only)")
    p.add_argument("--yes", action="store_true", help="really delete and start again")
    a = p.parse_args()
    try:
        conn = connect()
    except psycopg.OperationalError as err:
        raise SystemExit(
            "Can't reach the database. Start it, and check your address in me.auto.tfvars:\n"
            "  az postgres flexible-server start -g rg-meridian-dev-uks -n psql-meridian-dev-6600"
        ) from err
    today = date.today()
    start, live = choose(generate_ap(today).invoices)
    with conn:  # one transaction: a failure part way leaves the old demo as it was
        print("to delete:", ", ".join(f"{n} in {t}" for t, n in counts(conn).items()))
        if not a.yes:
            print("Nothing changed. Run again with --yes to reset.")
            return
        load(conn, today)
        clear(conn)
    write(start, OUT / "start")
    write(live, OUT)
    if not fill(start, OUT / "start"):
        sys.exit("The demo is NOT ready: see the lines marked FAIL.")
    print(f"\nReady. Invoices to add during the demo, in {OUT}:")
    for pick in live:
        print(f"  {pick.name}.pdf -> {pick.ends_as.replace('_', ' ')}")


if __name__ == "__main__":
    main()
