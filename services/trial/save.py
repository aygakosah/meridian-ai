"""Put checked orders into the trial database. All of it in one transaction, or none of it."""

from __future__ import annotations

from collections.abc import Iterable
from datetime import date
from decimal import Decimal
from typing import Any, LiteralString

from services.ap.store import rows
from services.erp_mcp.outside_text import clean
from services.pg import Conn
from services.trial.check import Line, Spare, same_name

_EMPTY: LiteralString = """TRUNCATE erp.sites, erp.customers, erp.carriers, erp.suppliers,
    erp.products, erp.purchase_orders, erp.orders, erp.order_lines, erp.shipments, erp.stock,
    late.cases, late.notes, late.events"""
LOCK: LiteralString = "SELECT pg_advisory_xact_lock(8)"  # one import at a time
UNKNOWN = "Not given"


class _Ids:
    """A short id for each different name. Capitals don't make a different customer or product."""

    def __init__(self, prefix: str) -> None:
        self.prefix, self.names = prefix, dict[str, tuple[str, str]]()

    def of(self, name: str) -> str:
        new = (f"{self.prefix}{len(self.names) + 1:05}", clean(name))
        return self.names.setdefault(same_name(name), new)[0]

    def rows(self) -> list[tuple[str, str]]:
        return list(self.names.values())


async def _copy(conn: Conn, target: LiteralString, data: Iterable[tuple[Any, ...]]) -> None:
    async with conn.cursor() as cur, cur.copy(f"COPY {target} FROM STDIN") as cp:
        for r in data:
            await cp.write_row(r)


async def _log(conn: Conn, oid: str, action: str, n: int, left_out: int = 0) -> None:
    await conn.execute(
        "INSERT INTO trial.imports (actor, action, rows, left_out) VALUES (%s, %s, %s, %s)",
        (oid, action, n, left_out),
    )


def delivery_ids(lines: list[Line]) -> dict[tuple[str, str, str], str]:
    """One supplier delivery can bring several products. Our screens plan one product at a time, so
    each gets its own number: 4711#1, 4711#2. A file can't contain "#", so none can clash."""
    parts: dict[str, dict[tuple[str, str, str], None]] = {}
    for x in lines:
        if x.delivery:
            parts.setdefault(x.delivery, {})[x.delivery, same_name(x.product), x.site] = None
    return {
        key: number if len(keys) == 1 else f"{number}#{i + 1}"
        for number, keys in parts.items()
        for i, key in enumerate(keys)
    }


async def replace_orders(conn: Conn, lines: list[Line], left_out: int, oid: str) -> None:
    """Everything imported before goes, plans and notes included: they were about other orders."""
    customers, products = _Ids("C"), _Ids("P")
    suppliers, carriers = _Ids("S"), _Ids("H")
    ids = delivery_ids(lines)
    keys: set[str] = set()
    sold_by: dict[str, str] = {}
    orders: dict[str, Line] = {}
    bought: dict[str, list[Line]] = {}
    out_lines: list[tuple[Any, ...]] = []
    count: dict[str, int] = {}
    for x in lines:
        customer, sku = customers.of(x.customer), products.of(x.product)
        if x.key_account:
            keys.add(customer)
        if x.supplier or sku not in sold_by:
            sold_by[sku] = suppliers.of(x.supplier or UNKNOWN)
        orders.setdefault(x.order, x)
        count[x.order] = count.get(x.order, 0) + 1
        po = ids[x.delivery, same_name(x.product), x.site] if x.delivery else None
        if po:
            bought.setdefault(po, []).append(x)
        out_lines.append((x.order, count[x.order], sku, x.qty, po, x.value))
    sent = [x for x in orders.values() if x.status in ("despatched", "delivered")]
    async with conn.transaction():
        await conn.execute(LOCK)
        await conn.execute(_EMPTY)
        await _copy(conn, "erp.sites", ((s, s) for s in dict.fromkeys(x.site for x in lines)))
        await _copy(
            conn, "erp.customers",
            ((i, n, "key_account" if i in keys else "trade", "", Decimal("0.95"))
             for i, n in customers.rows()),
        )  # fmt: skip
        shipments = [
            (
                f"SH-{n + 1}", x.order, carriers.of(x.carrier),
                x.despatched or x.delivered or x.promised, x.delivered,
            )
            for n, x in enumerate(sent)
        ]  # fmt: skip
        await _copy(conn, "erp.carriers", carriers.rows())
        await _copy(conn, "erp.suppliers", suppliers.rows())
        await _copy(
            conn, "erp.products", ((i, n, sold_by[i], Decimal(0)) for i, n in products.rows())
        )
        await _copy(
            conn, "erp.purchase_orders",
            ((po, suppliers.of(xs[0].supplier), xs[0].site, products.of(xs[0].product),
              sum(x.qty for x in xs), xs[0].supplier_due, xs[0].supplier_arrived,
              sum(x.qty for x in xs) if xs[0].supplier_arrived else None, "")
             for po, xs in bought.items()),
        )  # fmt: skip
        await _copy(
            conn, "erp.orders",
            ((x.order, customers.of(x.customer), x.site, x.ordered or x.promised, x.promised,
              x.status) for x in orders.values()),
        )  # fmt: skip
        await _copy(
            conn, "erp.order_lines (order_id, line_no, sku, qty, po_id, value_gbp)", out_lines
        )
        await _copy(conn, "erp.shipments", shipments)
        await _log(conn, oid, "orders", len(orders), left_out)


async def product_names(conn: Conn) -> dict[str, str]:
    """same_name() -> our id, for matching stock to the products on the orders."""
    found = await rows(conn, "SELECT sku, description FROM erp.products")
    return {same_name(p["description"]): p["sku"] for p in found}


async def replace_stock(conn: Conn, stock: list[Spare], left_out: int, oid: str) -> None:
    async with conn.transaction():
        await conn.execute(LOCK)
        skus = await product_names(conn)
        kept = [(s.site, skus[same_name(s.product)], s.units) for s in stock]
        await conn.execute("TRUNCATE erp.stock")
        for site in {s for s, _, _ in kept}:  # a depot can have stock and no orders
            await conn.execute(
                "INSERT INTO erp.sites VALUES (%s, %s) ON CONFLICT DO NOTHING", (site, site)
            )
        await _copy(conn, "erp.stock", kept)
        await _log(conn, oid, "stock", len(kept), left_out)


async def delete_all(conn: Conn, oid: str) -> None:
    async with conn.transaction():
        await conn.execute(LOCK)
        await conn.execute(_EMPTY)
        await _log(conn, oid, "deleted", 0)


async def loaded(conn: Conn, today: date) -> dict[str, Any]:
    """What is in there now."""
    [now] = await rows(
        conn,
        """SELECT (SELECT count(*) FROM erp.orders)::int AS orders,
                  (SELECT count(DISTINCT po.po_id) FROM erp.purchase_orders po
                     JOIN erp.order_lines l USING (po_id) JOIN erp.orders o USING (order_id)
                    WHERE po.received_date IS NULL AND o.status IN ('open', 'picking')
                      AND o.promised_date > %s)::int AS waiting,
                  (SELECT count(*) FROM erp.stock)::int AS stock,
                  (SELECT max(at) FROM trial.imports WHERE action = 'orders') AS loaded_at""",
        today,
    )
    return now if now["orders"] else now | {"loaded_at": None}
