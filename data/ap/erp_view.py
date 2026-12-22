"""The generated POs as the pipeline sees them, for tests and evals without a database."""

from __future__ import annotations

from collections.abc import Iterable
from datetime import date

from data.ap.generate import ApData, money
from data.erp.generate import SUPPLIERS, generate
from services.ap.erp import InMemoryErp, PoRecord


def po_records(data: ApData, anchor: date) -> Iterable[PoRecord]:
    products = {p[0]: p for p in generate(anchor).products}
    for po in data.purchase_orders:
        _, description, _, price = products[po.sku]
        yield PoRecord(
            po.po_id, po.supplier_id, po.site_id, description, po.qty, money(price),
            po.received_qty, po.raised_by,
        )  # fmt: skip


def in_memory_erp(data: ApData, anchor: date) -> InMemoryErp:
    return InMemoryErp(SUPPLIERS, po_records(data, anchor))
