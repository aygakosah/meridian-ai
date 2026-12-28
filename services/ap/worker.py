"""Post approved invoices, check held ones again, move late approvals on, and look after the
dead-letter queue.

    uv run python -m services.ap.worker run             # one pass: escalate, re-check, send, post
    uv run python -m services.ap.worker dead-letters    # what failed, and why
    uv run python -m services.ap.worker replay INV-0005 # after fixing the cause

In Azure it is a job: it starts when a message arrives, and every working morning.

Needs az login (or a managed identity), AP_DB_HOST, AP_DB_USER, AP_SERVICEBUS and
AP_AZURE_ENDPOINT.
"""

from __future__ import annotations

import argparse
import asyncio
import sys
from collections import Counter
from datetime import date

from azure.identity.aio import DefaultAzureCredential

from services import telemetry
from services.ap.db import ApSettings, connect, open_llm
from services.ap.pipeline import Models, recheck_held
from services.ap.queue import Queue, ServiceBusQueue, send_waiting
from services.ap.store import Conn
from services.ap.workflow import escalate, post


async def one_pass(
    conn: Conn, queue: Queue, today: date, models: Models | None = None
) -> Counter[str]:
    total: Counter[str] = Counter(escalated=len(await escalate(conn, today)))
    if models:
        total += await recheck_held(conn, today, models)
    total["sent"] = await send_waiting(conn, queue)

    async def handle(invoice_id: str) -> None:
        total[await post(conn, invoice_id)] += 1

    while batch := await queue.process(handle):
        total += batch
        if not batch["done"] and not batch["dead_lettered"]:
            break  # nothing is getting through: stop, and let the next pass try again
    return +total


async def main() -> None:
    p = argparse.ArgumentParser()
    p.add_argument("what", choices=["run", "dead-letters", "replay"])
    p.add_argument("invoice_id", nargs="?")
    a = p.parse_args()
    if a.what == "replay" and not a.invoice_id:
        p.error("replay needs an invoice id")
    s = ApSettings()  # type: ignore[call-arg]  # from AP_ environment variables
    async with DefaultAzureCredential() as credential:
        queue = ServiceBusQueue(s.servicebus, s.queue, credential)
        try:
            if a.what == "dead-letters":
                for message, why in await queue.dead_letters():
                    print(message, why)
            elif a.what == "replay":
                print("put back on the queue:", await queue.replay(a.invoice_id))
            else:
                telemetry.setup("ap-worker")
                llm = open_llm(s)
                try:
                    async with connect(s, credential) as conn:
                        done = await one_pass(conn, queue, date.today(), Models(llm, s.deployment))
                    print(dict(done))
                finally:
                    await llm.close()
                    telemetry.flush()
        finally:
            await queue.close()


if __name__ == "__main__":
    if sys.platform == "win32":  # psycopg's async mode needs this event loop on Windows
        asyncio.set_event_loop_policy(asyncio.WindowsSelectorEventLoopPolicy())
    asyncio.run(main())
