"""Step 2: turn an invoice PDF into an ExtractedInvoice with Document Intelligence prebuilt-invoice.

No model decides anything here. The service reads the page; this module maps its fields onto our
types, converts money to Decimal and keeps each field's confidence so the eval can test whether
confidence predicts errors before we rely on it.
"""

from __future__ import annotations

import re
from collections.abc import Mapping
from datetime import date
from decimal import Decimal
from typing import Any

from azure.ai.documentintelligence.aio import DocumentIntelligenceClient
from azure.ai.documentintelligence.models import (
    AnalyzeDocumentRequest,
    AnalyzeResult,
    DocumentField,
)
from pydantic import BaseModel, Field

from services import telemetry

USD_PER_PAGE = 0.01  # prebuilt models, UK South list price, $10 per 1,000 pages
MODEL_ID = "prebuilt-invoice"
# Without it, 05/12/2026 is read as 12 May (US order) at 98% confidence: 5 of 100 invoices
# in the first eval run, 21 Dec. Every Meridian supplier is British.
LOCALE = "en-GB"
# The service charges per page. Without a cap, one 2,000-page upload would cost about £15.
PAGES = "1-5"
PO_PATTERN = re.compile(r"\bPO-\d{6}\b")
PENNY = Decimal("0.01")


class ExtractedLine(BaseModel):
    description: str | None = None
    qty: Decimal | None = None
    unit_price: Decimal | None = None
    line_total: Decimal | None = None
    po_ref: str | None = None
    confidence: dict[str, float] = Field(default_factory=dict)


class ExtractedInvoice(BaseModel):
    supplier_name: str | None = None
    invoice_number: str | None = None
    invoice_date: date | None = None
    due_date: date | None = None
    po_refs: list[str] = Field(default_factory=list)  # every PO number printed in the header
    net: Decimal | None = None
    vat: Decimal | None = None
    total: Decimal | None = None
    currency: str | None = None
    lines: list[ExtractedLine] = Field(default_factory=list)
    confidence: dict[str, float] = Field(default_factory=dict)


def _money(f: DocumentField | None) -> Decimal | None:
    if f is None or f.value_currency is None or f.value_currency.amount is None:
        return None
    # str() first: Decimal(0.1) is 0.1000000000000000055..., Decimal("0.1") is 0.1
    return Decimal(str(f.value_currency.amount)).quantize(PENNY)


def _text(f: DocumentField | None) -> str | None:
    if f is None:
        return None
    value = f.value_string if f.value_string is not None else f.content
    return value.strip() if value else None


def _conf(fields: Mapping[str, DocumentField], names: dict[str, str]) -> dict[str, float]:
    return {
        ours: round(fields[theirs].confidence or 0.0, 3)
        for ours, theirs in names.items()
        if theirs in fields
    }


def from_result(result: AnalyzeResult) -> ExtractedInvoice:
    """Map one analyse result onto ExtractedInvoice. Pure: tested against saved real results."""
    if not result.documents:
        return ExtractedInvoice()
    fields = result.documents[0].fields or {}
    header_pos = PO_PATTERN.findall(_text(fields.get("PurchaseOrder")) or "")

    lines: list[ExtractedLine] = []
    items = fields.get("Items")
    for item in (items.value_array or []) if items else []:
        f = item.value_object or {}
        qty = f.get("Quantity")
        po = PO_PATTERN.search(_text(f.get("PurchaseOrder")) or "")
        lines.append(
            ExtractedLine(
                description=_text(f.get("Description")),
                qty=Decimal(str(qty.value_number))
                if qty and qty.value_number is not None
                else None,
                unit_price=_money(f.get("UnitPrice")),
                line_total=_money(f.get("Amount")),
                po_ref=po.group(0) if po else None,
                confidence=_conf(
                    f,
                    {
                        "description": "Description",
                        "qty": "Quantity",
                        "unit_price": "UnitPrice",
                        "line_total": "Amount",
                        "po_ref": "PurchaseOrder",
                    },
                ),
            )
        )
    # "header" layout: one PO number printed once for a single-line invoice. Copying it onto the
    # line is a rule we can state and test, so it is code; anything less certain is left empty
    # for the matcher (step 4) rather than guessed here.
    if len(lines) == 1 and lines[0].po_ref is None and len(header_pos) == 1:
        lines[0].po_ref = header_pos[0]

    total = fields.get("InvoiceTotal")
    inv_date, due = fields.get("InvoiceDate"), fields.get("DueDate")
    return ExtractedInvoice(
        # The service sometimes runs the address into the name ("Holloway Paints\nHolloway
        # Works, ..."): a supplier name is one line, so keep the first.
        supplier_name=(_text(fields.get("VendorName")) or "").split("\n")[0] or None,
        invoice_number=_text(fields.get("InvoiceId")),
        invoice_date=inv_date.value_date if inv_date else None,
        due_date=due.value_date if due else None,
        po_refs=header_pos,
        net=_money(fields.get("SubTotal")),
        vat=_money(fields.get("TotalTax")),
        total=_money(total),
        currency=total.value_currency.currency_code if total and total.value_currency else None,
        lines=lines,
        confidence=_conf(
            fields,
            {
                "supplier_name": "VendorName",
                "invoice_number": "InvoiceId",
                "invoice_date": "InvoiceDate",
                "due_date": "DueDate",
                "net": "SubTotal",
                "vat": "TotalTax",
                "total": "InvoiceTotal",
            },
        ),
    )


async def analyse(client: DocumentIntelligenceClient, pdf: bytes) -> AnalyzeResult:
    with telemetry.step("read invoice") as span:
        poller = await client.begin_analyze_document(
            MODEL_ID, AnalyzeDocumentRequest(bytes_source=pdf), locale=LOCALE, pages=PAGES
        )
        result: AnalyzeResult = await poller.result()
        span.set_attribute("meridian.pages", len(result.pages))
        telemetry.add_cost(len(result.pages) * USD_PER_PAGE)
    return result


def result_from_json(data: Mapping[str, Any]) -> AnalyzeResult:
    """Rebuild a saved result (AnalyzeResult.as_dict()), so evals re-run without paying."""
    return AnalyzeResult(data)
