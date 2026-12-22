"""AP data in Postgres: the same lookups matching uses in memory, now shared and permanent.

One connection does one piece of work in one transaction: either all of it is saved or none.
"""

from __future__ import annotations

from collections.abc import Iterable
from datetime import date, timedelta
from decimal import Decimal
from typing import Any

import psycopg
from psycopg.rows import dict_row

from services.ap.erp import PoRecord, number_key

Conn = psycopg.AsyncConnection[Any]


async def rows(conn: Conn, query: Any, *params: Any) -> list[dict[str, Any]]:
    async with conn.cursor(row_factory=dict_row) as cur:
        await cur.execute(query, params)
        return await cur.fetchall()


async def row(conn: Conn, query: Any, *params: Any) -> dict[str, Any] | None:
    found = await rows(conn, query, *params)
    return found[0] if found else None


_PO = """SELECT po.po_id, po.supplier_id, po.site_id, p.description, po.qty, p.unit_price,
                po.received_qty, po.raised_by
         FROM erp.purchase_orders po JOIN erp.products p USING (sku)"""


class PgErp:
    def __init__(self, conn: Conn) -> None:
        self._c = conn

    async def supplier_id(self, name: str) -> str | None:
        q = "SELECT supplier_id FROM erp.suppliers WHERE lower(name) = lower(%s)"
        found = await row(self._c, q, name.strip())
        return found["supplier_id"] if found else None

    async def po(self, po_id: str) -> PoRecord | None:
        found = await row(self._c, _PO + " WHERE po.po_id = %s", po_id)
        return PoRecord(**found) if found else None

    async def received_pos(self, supplier_id: str) -> list[PoRecord]:
        q = _PO + " WHERE po.supplier_id = %s AND po.received_qty > 0 ORDER BY po.po_id"
        return [PoRecord(**r) for r in await rows(self._c, q, supplier_id)]


class PgLedger:
    def __init__(self, conn: Conn) -> None:
        self._c = conn

    async def same_number(self, supplier_id: str, number: str, me: str) -> str | None:
        q = """SELECT invoice_id FROM ap.invoices
               WHERE supplier_id = %s AND number_key = %s AND invoice_id <> %s
               ORDER BY seq LIMIT 1"""
        found = await row(self._c, q, supplier_id, number_key(number), me)
        return found["invoice_id"] if found else None

    async def same_amount(
        self, supplier_id: str, net: Decimal, on: date, days: int, me: str
    ) -> str | None:
        q = """SELECT invoice_id FROM ap.invoices
               WHERE supplier_id = %s AND net = %s AND invoice_id <> %s
                 AND invoice_date BETWEEN %s AND %s
               ORDER BY seq LIMIT 1"""
        gap = timedelta(days=days)
        found = await row(self._c, q, supplier_id, net, me, on - gap, on + gap)
        return found["invoice_id"] if found else None

    async def billed(self, po_id: str, me: str) -> Decimal:
        # A rejected invoice will not be paid, so it gives its quantity back.
        q = """SELECT coalesce(sum(b.qty), 0) AS qty
               FROM ap.billed b JOIN ap.invoices i USING (invoice_id)
               WHERE b.po_id = %s AND b.invoice_id <> %s AND i.status <> 'rejected'"""
        found = await row(self._c, q, po_id, me)
        assert found
        return Decimal(found["qty"])


async def log(
    conn: Conn,
    invoice_id: str,
    actor: str,
    action: str,
    before: str | None = None,
    after: str | None = None,
    detail: str = "",
) -> None:
    await conn.execute(
        """INSERT INTO ap.events (invoice_id, actor, action, from_status, to_status, detail)
           VALUES (%s, %s, %s, %s, %s, %s)""",
        (invoice_id, actor, action, before, after, detail),
    )


async def queue_for_posting(conn: Conn, invoice_id: str) -> None:
    await conn.execute("INSERT INTO ap.outbox (invoice_id) VALUES (%s)", (invoice_id,))


async def replace_billed(
    conn: Conn, invoice_id: str, billed: Iterable[tuple[str, Decimal]]
) -> None:
    await conn.execute("DELETE FROM ap.billed WHERE invoice_id = %s", (invoice_id,))
    for po_id, qty in billed:
        await conn.execute("INSERT INTO ap.billed VALUES (%s, %s, %s)", (invoice_id, po_id, qty))
