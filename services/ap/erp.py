"""What matching needs to know: purchase orders, and which invoices we have already seen.

Protocols, so the pipeline runs on in-memory data in tests and evals. Step 6 adds the Postgres
versions, where "already seen" must survive a restart.
"""

from __future__ import annotations

from collections.abc import Iterable
from dataclasses import dataclass, field
from datetime import date
from decimal import Decimal
from typing import Protocol


@dataclass(frozen=True)
class PoRecord:
    po_id: str
    supplier_id: str
    site_id: str
    description: str
    qty: int
    unit_price: Decimal  # the agreed price
    received_qty: int | None  # None = nothing booked in yet
    raised_by: str


class Erp(Protocol):
    async def supplier_id(self, name: str) -> str | None: ...
    async def po(self, po_id: str) -> PoRecord | None: ...
    async def received_pos(self, supplier_id: str) -> list[PoRecord]: ...


class Ledger(Protocol):
    """Invoices already seen. `me` is the invoice being checked: a held invoice is checked again
    days later, and must not be reported as a duplicate of itself."""

    async def same_number(self, supplier_id: str, number: str, me: str) -> str | None: ...
    async def same_amount(
        self, supplier_id: str, net: Decimal, on: date, days: int, me: str
    ) -> str | None: ...
    async def billed(self, po_id: str, me: str) -> Decimal: ...


class InMemoryErp:
    def __init__(self, suppliers: Iterable[tuple[str, str]], pos: Iterable[PoRecord]) -> None:
        self._suppliers = {name.casefold(): sid for sid, name in suppliers}
        self._pos = {po.po_id: po for po in pos}

    async def supplier_id(self, name: str) -> str | None:
        return self._suppliers.get(name.strip().casefold())

    async def po(self, po_id: str) -> PoRecord | None:
        return self._pos.get(po_id)

    async def received_pos(self, supplier_id: str) -> list[PoRecord]:
        return [p for p in self._pos.values() if p.supplier_id == supplier_id and p.received_qty]


def _number_key(number: str) -> str:
    """'KSW/08028' and 'ksw 08028' are the same number typed differently."""
    return "".join(c for c in number.casefold() if c.isalnum())


@dataclass(frozen=True)
class _Entry:
    supplier_id: str
    number: str
    net: Decimal
    on: date
    billed: dict[str, Decimal]


@dataclass
class InMemoryLedger:
    _seen: dict[str, _Entry] = field(default_factory=dict)  # by our invoice id

    async def same_number(self, supplier_id: str, number: str, me: str) -> str | None:
        want = (supplier_id, _number_key(number))
        return next(
            (i for i, e in self._seen.items() if i != me and (e.supplier_id, e.number) == want),
            None,
        )

    async def same_amount(
        self, supplier_id: str, net: Decimal, on: date, days: int, me: str
    ) -> str | None:
        for i, e in self._seen.items():
            same = e.supplier_id == supplier_id and e.net == net and i != me
            if same and abs((on - e.on).days) <= days:
                return i
        return None

    async def billed(self, po_id: str, me: str) -> Decimal:
        qtys = (e.billed.get(po_id, Decimal(0)) for i, e in self._seen.items() if i != me)
        return sum(qtys, Decimal(0))

    def record(
        self,
        invoice_id: str,
        supplier_id: str,
        number: str,
        net: Decimal,
        on: date,
        billed: Iterable[tuple[str, Decimal]] = (),
    ) -> None:
        """Recording the same invoice again replaces it, so a re-check never counts twice."""
        self._seen[invoice_id] = _Entry(supplier_id, _number_key(number), net, on, dict(billed))
