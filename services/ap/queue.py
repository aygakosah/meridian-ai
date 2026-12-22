"""The queue between "approved" and "paid", and the two ends of it.

At-least-once delivery: Service Bus promises a message arrives, not that it arrives once. So a
repeat must be harmless (workflow.post), and nothing here tries to prevent repeats.

  handler returns           done: the message is deleted
  handler raises CannotPost trying again won't help: straight to the dead-letter queue (DLQ)
  anything else goes wrong  put back; after 5 tries Service Bus moves it to the DLQ itself
"""

from __future__ import annotations

import json
import logging
from collections import Counter
from collections.abc import Awaitable, Callable, Sequence
from typing import Protocol

from azure.core.credentials_async import AsyncTokenCredential
from azure.servicebus import ServiceBusMessage, ServiceBusSubQueue
from azure.servicebus.aio import ServiceBusClient

from services.ap.store import Conn, rows
from services.ap.workflow import CannotPost

logger = logging.getLogger("ap.queue")
MAX_DELIVERIES = 5  # must match max_delivery_count in infra/envs/dev/ap.tf
Handler = Callable[[str], Awaitable[object]]


class Queue(Protocol):
    async def send(self, invoice_ids: Sequence[str]) -> None: ...
    async def process(self, handler: Handler, batch: int = 10) -> Counter[str]: ...


def encode(invoice_id: str) -> str:
    """Only the id. An amount in here could be stale or forged; the worker reads the database."""
    return json.dumps({"invoice_id": invoice_id})


def decode(body: str) -> str:
    try:
        invoice_id = json.loads(body)["invoice_id"]
    except (ValueError, KeyError, TypeError) as err:
        raise CannotPost("unreadable message") from err
    if not isinstance(invoice_id, str):
        raise CannotPost("unreadable message")
    return invoice_id


async def send_waiting(conn: Conn, queue: Queue) -> int:
    """Send what the outbox holds. A crash after sending and before the commit sends it again,
    which is harmless; the other order would lose it, which is not."""
    async with conn.transaction():
        # SKIP LOCKED: two senders running at once take different rows instead of waiting.
        waiting = await rows(
            conn,
            """SELECT id, invoice_id FROM ap.outbox WHERE sent_at IS NULL
               ORDER BY id LIMIT 100 FOR UPDATE SKIP LOCKED""",
        )
        if waiting:
            await queue.send([m["invoice_id"] for m in waiting])
            sent = [m["id"] for m in waiting]
            await conn.execute("UPDATE ap.outbox SET sent_at = now() WHERE id = ANY(%s)", (sent,))
    return len(waiting)


class ServiceBusQueue:
    """Keeps one sender and one receiver open: opening them takes far longer than using them."""

    def __init__(self, namespace: str, queue: str, credential: AsyncTokenCredential) -> None:
        self._client = ServiceBusClient(namespace, credential)
        self._queue = queue
        self._sender = self._client.get_queue_sender(queue)
        self._receiver = self._client.get_queue_receiver(queue)

    async def close(self) -> None:
        await self._sender.close()
        await self._receiver.close()
        await self._client.close()

    async def send(self, invoice_ids: Sequence[str]) -> None:
        # Up to 100 tiny messages (send_waiting's limit) fit easily in one 256 KB request, and
        # Service Bus takes all of them or none.
        await self._sender.send_messages([ServiceBusMessage(encode(i)) for i in invoice_ids])

    async def process(self, handler: Handler, batch: int = 10) -> Counter[str]:
        """Take up to one batch. Call again until it returns nothing."""
        out: Counter[str] = Counter()
        receiver = self._receiver
        for m in await receiver.receive_messages(max_message_count=batch, max_wait_time=5):
            try:
                await handler(decode(str(m)))
            except CannotPost as err:
                await receiver.dead_letter_message(
                    m, reason="CannotPost", error_description=str(err)
                )
                out["dead_lettered"] += 1
            except Exception:
                logger.exception("posting failed, try %s", (m.delivery_count or 0) + 1)
                await receiver.abandon_message(m)
                out["put_back"] += 1
            else:
                await receiver.complete_message(m)
                out["done"] += 1
        return out

    async def dead_letters(self) -> list[tuple[str, str]]:
        """(message, why) for each, without removing them."""
        async with self._client.get_queue_receiver(
            self._queue, sub_queue=ServiceBusSubQueue.DEAD_LETTER
        ) as receiver:
            found = await receiver.peek_messages(max_message_count=100)
        return [(str(m), f"{m.dead_letter_reason}: {m.dead_letter_error_description}")
                for m in found]  # fmt: skip

    async def replay(self, invoice_id: str) -> int:
        """Put one invoice's dead letters back on the queue, after someone fixed the cause."""
        n = 0
        async with (
            self._client.get_queue_receiver(
                self._queue, sub_queue=ServiceBusSubQueue.DEAD_LETTER
            ) as receiver,
        ):
            for m in await receiver.receive_messages(max_message_count=100, max_wait_time=5):
                if str(m) == encode(invoice_id):
                    # Send first, then remove: a crash between the two leaves an extra message,
                    # never a missing one.
                    await self.send([invoice_id])
                    await receiver.complete_message(m)
                    n += 1
                else:
                    await receiver.abandon_message(m)
        return n
