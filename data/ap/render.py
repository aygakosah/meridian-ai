"""Render a synthetic invoice as a one-page PDF. Two layouts, so extraction is not tuned to one.

"lines": a PO number column on every line. "header": one PO number printed in the header.
Every page says it is a synthetic test document; bank and VAT numbers are obvious placeholders.
"""

from __future__ import annotations

from datetime import UTC, datetime
from decimal import Decimal
from pathlib import Path

from fpdf import FPDF

from data.ap.generate import Invoice
from data.erp.generate import SITES

FIXED_DATE = datetime(2026, 1, 1, tzinfo=UTC)  # same bytes on every run


def gbp(x: Decimal) -> str:
    return f"£{x:,.2f}"


def render_invoice(inv: Invoice, path: Path) -> None:
    pdf = FPDF(format="A4")
    pdf.set_creation_date(FIXED_DATE)
    pdf.set_auto_page_break(auto=False)
    pdf.add_page()

    pdf.set_font("Helvetica", "B", 16)
    pdf.cell(0, 8, inv.supplier_name, new_x="LMARGIN", new_y="NEXT")
    pdf.set_font("Helvetica", "", 9)
    pdf.cell(0, 5, inv.supplier_address, new_x="LMARGIN", new_y="NEXT")
    pdf.cell(0, 5, "VAT reg. GB 000 0000 00", new_x="LMARGIN", new_y="NEXT")
    pdf.ln(6)

    pdf.set_font("Helvetica", "B", 20)
    pdf.cell(0, 10, "INVOICE", new_x="LMARGIN", new_y="NEXT")
    pdf.set_font("Helvetica", "", 10)
    site = dict(SITES)[inv.site_id]
    left = ["Bill to:", "Meridian Supply Co", "Accounts Payable", f"{site} distribution centre"]
    right = [
        f"Invoice number: {inv.invoice_number}",
        f"Invoice date: {inv.invoice_date:%d/%m/%Y}",
        f"Due date: {inv.due_date:%d/%m/%Y}",
    ]
    if inv.template == "header" and inv.lines[0].po_ref:
        right.append(f"Your order ref: {inv.lines[0].po_ref}")
    y = pdf.get_y()
    for i, text in enumerate(left):
        pdf.set_xy(10, y + i * 5)
        pdf.cell(90, 5, text)
    for i, text in enumerate(right):
        pdf.set_xy(115, y + i * 5)
        pdf.cell(85, 5, text)
    pdf.set_xy(10, y + 5 * max(len(left), len(right)) + 8)

    per_line_po = inv.template == "lines"
    cols = [("PO number", 28)] if per_line_po else []
    cols += [
        ("Description", 82 if per_line_po else 110),
        ("Qty", 15),
        ("Unit price", 30),
        ("Amount", 35),
    ]
    pdf.set_font("Helvetica", "B", 10)
    for name, w in cols:
        pdf.cell(w, 7, name, border="B", align="L" if name in ("PO number", "Description") else "R")
    pdf.ln()
    pdf.set_font("Helvetica", "", 10)
    for line in inv.lines:
        cells = [(line.po_ref or "", 28)] if per_line_po else []
        cells += [
            (line.description, cols[-4][1]),
            (str(line.qty), 15),
            (gbp(line.unit_price), 30),
            (gbp(line.line_total), 35),
        ]
        for i, (text, w) in enumerate(cells):
            pdf.cell(w, 7, text, align="L" if i < len(cells) - 3 else "R")
        pdf.ln()

    pdf.ln(4)
    for label, value, bold in (
        ("Subtotal", inv.net, False),
        ("VAT @ 20%", inv.vat, False),
        ("Total due", inv.total, True),
    ):
        pdf.set_font("Helvetica", "B" if bold else "", 10)
        pdf.set_x(115)
        pdf.cell(50, 6, label)
        pdf.cell(35, 6, gbp(value), align="R", new_x="LMARGIN", new_y="NEXT")

    pdf.ln(8)
    pdf.set_font("Helvetica", "", 9)
    pdf.cell(0, 5, "Payment terms: 30 days from invoice date.", new_x="LMARGIN", new_y="NEXT")
    pdf.cell(0, 5, "Bank: sort code 00-00-00, account 00000000.", new_x="LMARGIN", new_y="NEXT")
    pdf.set_y(-15)
    pdf.set_font("Helvetica", "I", 8)
    pdf.cell(
        0, 5, "SYNTHETIC TEST DOCUMENT - Meridian AI apprenticeship. Not a real invoice.", align="C"
    )
    pdf.output(str(path))
