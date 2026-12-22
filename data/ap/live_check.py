"""Step 6 end to end on Azure: real Postgres, real Service Bus. Dev only; it clears `ap` first.

    uv run python -m data.erp.load --anchor 2026-12-21
    uv run python -m data.ap.live_check

Needs az login, data/ap/out (extracted invoices), AP_DB_HOST, AP_DB_USER and AP_SERVICEBUS.
The approvers are made up. Each check prints PASS or FAIL; any FAIL exits 1.
"""

from __future__ import annotations

import asyncio
import json
import sys
import time
from collections import Counter
from datetime import date, timedelta
from typing import Any

from azure.identity.aio import AzureCliCredential

from data.erp.load import connect as admin
from evals.run_ap_extraction import OUT, extract_all
from services.ap.db import ApSettings, connect
from services.ap.extract import ExtractedInvoice
from services.ap.queue import MAX_DELIVERIES, ServiceBusQueue
from services.ap.store import Conn, rows
from services.ap.worker import one_pass
from services.ap.workflow import Refused, decide, escalate, intake

ANCHOR = date(2026, 12, 21)
APPROVERS = [
    ("test-leeds", "Test Leeds", "site_manager", "LDS"),
    ("test-daventry", "Test Daventry", "site_manager", "DAV"),
    ("test-bristol", "Test Bristol", "site_manager", "BRS"),
    ("test-controller", "Test Controller", "financial_controller", "*"),
    ("test-cfo", "Test CFO", "cfo", "*"),
]
failures = 0


def check(what: str, got: Any, want: Any) -> None:
    global failures
    failures += got != want
    print(
        f"{'PASS' if got == want else 'FAIL'}  {what}: {got}"
        + ("" if got == want else f", wanted {want}")
    )


def by_supplier(ids: list[str], invoices: dict[str, ExtractedInvoice]) -> list[list[str]]:
    """Batches that can run at the same time. Order matters within a supplier (which one is the
    duplicate?), not between suppliers."""
    suppliers: dict[str | None, list[str]] = {}
    for i in ids:
        suppliers.setdefault(invoices[i].supplier_name, []).append(i)
    return list(suppliers.values())


def clear() -> None:
    """Empty the dev AP tables and add the made-up approvers."""
    with admin() as conn:
        conn.execute(
            "TRUNCATE ap.invoices, ap.billed, ap.postings, ap.outbox, ap.events, ap.approvers"
        )
        conn.cursor().executemany("INSERT INTO ap.approvers VALUES (%s, %s, %s, %s)", APPROVERS)


async def one(conn: Conn, query: str) -> Any:
    [r] = await rows(conn, query)
    return next(iter(r.values()))


async def dead(queue: ServiceBusQueue) -> Counter[str]:
    return Counter(why for _, why in await queue.dead_letters())


async def live(
    s: ApSettings, credential: AzureCliCredential, conn: Conn, queue: ServiceBusQueue
) -> None:
    ids = [json.loads(x)["invoice_id"] for x in (OUT / "ground_truth.jsonl").open(encoding="utf-8")]
    invoices = await extract_all(ids, False, 4)
    start = time.perf_counter()

    async def take_in(mine: list[str]) -> None:
        async with connect(s, credential) as own:
            for i in mine:
                await intake(own, i, invoices[i], ANCHOR)

    await asyncio.gather(*(take_in(mine) for mine in by_supplier(ids, invoices)))
    print(f"      100 invoices checked and saved in {time.perf_counter() - start:.0f} s")

    start = time.perf_counter()
    got = await one_pass(conn, queue, ANCHOR)
    print(f"      sent and posted in {time.perf_counter() - start:.0f} s")
    check("posted straight through", got["posted"], 62)
    check("payments saved", await one(conn, "SELECT count(*) FROM ap.postings"), 62)

    paid = await one(conn, "SELECT min(invoice_id) FROM ap.postings")
    await queue.send([paid] * 3)
    got = await one_pass(conn, queue, ANCHOR)
    check("same message three more times", dict(got), {"done": 3, "already posted": 3})

    waiting = await rows(
        conn, "SELECT * FROM ap.invoices WHERE status = 'awaiting_approval' ORDER BY seq"
    )
    check("waiting for approval", len(waiting), 10)
    early = waiting[0]["invoice_id"]
    await queue.send([early])
    check(
        "message for an unapproved invoice",
        dict(await one_pass(conn, queue, ANCHOR)),
        {"dead_lettered": 1},
    )
    check(
        "its reason",
        await dead(queue),
        {"CannotPost: status is awaiting_approval, not ready_to_post": 1},
    )

    try:
        await decide(conn, early, "test-stranger", True)
        check("a stranger approves", "approved", "refused")
    except Refused:
        check("a stranger approves", "refused", "refused")

    await escalate(conn, ANCHOR + timedelta(days=30))
    for w in waiting:
        who = "test-cfo" if w["approver_role"] == "cfo" else "test-controller"
        await decide(conn, w["invoice_id"], who, True)
    check("posted after approval", (await one_pass(conn, queue, ANCHOR))["posted"], 10)

    check("dead letter replayed", await queue.replay(early), 1)
    check(
        "and it is harmless",
        dict(await one_pass(conn, queue, ANCHOR)),
        {"done": 1, "already posted": 1},
    )

    # A worker that always breaks: Service Bus itself must give up after MAX_DELIVERIES.
    tries = 0

    async def breaks(_: str) -> None:
        nonlocal tries
        tries += 1
        raise RuntimeError("made-up failure")

    await queue.send(["INV-BREAKS"])
    for _ in range(MAX_DELIVERIES + 2):
        if not await queue.process(breaks):
            break
    check("tries before giving up", tries, MAX_DELIVERIES)
    [why] = await dead(queue) or [""]
    check("dead-lettered by Service Bus", why.partition(":")[0], "MaxDeliveryCountExceeded")
    await queue.replay("INV-BREAKS")  # tidy up, so the next run starts with no dead letters
    await queue.process(ignore)
    check("payments at the end", await one(conn, "SELECT count(*) FROM ap.postings"), 72)


async def ignore(_: str) -> None: ...


async def main() -> int:
    clear()
    s = ApSettings()  # type: ignore[call-arg]  # from AP_ environment variables
    async with AzureCliCredential() as credential:
        queue = ServiceBusQueue(s.servicebus, s.queue, credential)
        try:
            left = await dead(queue)
            if left:
                print("dead letters from an earlier run; clear them first:", left)
                return 1
            while await queue.process(ignore):
                pass  # messages an earlier, interrupted run left on the queue
            async with connect(s, credential) as conn:
                await live(s, credential, conn, queue)
        finally:
            await queue.close()
    print("failures:", failures)
    return 1 if failures else 0


if __name__ == "__main__":
    if sys.platform == "win32":
        asyncio.set_event_loop_policy(asyncio.WindowsSelectorEventLoopPolicy())
    raise SystemExit(asyncio.run(main()))
