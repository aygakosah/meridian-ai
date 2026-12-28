"""Read a CSV as companies really export it, and work out which column is which.

Every system names its columns differently. We guess from common names, show the guess, and let the
person change it. A model could guess more, but a wrong guess here would be wrong for every order.
"""

from __future__ import annotations

import csv
import io
import re
from dataclasses import dataclass

MAX_BYTES = 2 * 1024 * 1024
MAX_ROWS = 20_000
MAX_COLUMNS = 80


class BadFile(Exception):
    """The file can't be used at all, and why. Safe to show to the person."""


@dataclass(frozen=True)
class Field:
    key: str
    label: str
    required: bool
    names: str  # what other systems call it, separated by |


ORDERS = [
    Field("order", "Order number", True, "order|order no|order id|order ref|order reference|so|"
          "so number|so no|sales order|sales order number|sales order no"),
    Field("customer", "Customer", True, "customer|customer name|cust name|account name|client|"
          "sold to|sold to name|company"),
    Field("product", "Product", True, "product|product name|product description|description|item|"
          "item name|item description|line description"),
    Field("qty", "Quantity", True, "quantity|qty|units|qty ordered|quantity ordered|order qty|"
          "ordered qty|order quantity"),
    Field("value", "Line value (£)", True, "value|line value|net value|line total|net amount|"
          "amount|net|line net|sales value|value gbp|line value gbp"),
    Field("promised", "Promised date", True, "promised date|promised|promise date|due date|"
          "delivery date|required date|requested date|date required|delivery due"),
    Field("site", "Site it ships from", True, "site|warehouse|depot|branch|location|ship from|"
          "despatch site|dispatch site|plant|fulfilment centre"),
    Field("status", "Order status", False, "status|order status|state"),
    Field("ordered", "Order date", False, "order date|ordered|ordered on|date ordered|created|"
          "date entered|entry date"),
    Field("key_account", "Key account (yes or no)", False, "key account|key customer|priority|"
          "priority customer|customer type|segment|tier"),
    Field("despatched", "Despatched date", False, "despatched|despatch date|dispatch date|"
          "dispatched|despatched on|shipped|ship date|shipped date|shipped on"),
    Field("delivered", "Delivered date", False, "delivered|delivered date|delivered on|"
          "actual delivery date|actual delivery|pod date"),
    Field("carrier", "Carrier", False, "carrier|carrier name|haulier|courier|transport"),
    Field("delivery", "Supplier delivery it waits for", False, "po|po number|po no|purchase order|"
          "purchase order number|supplier delivery|supplier order|supplier po|inbound po"),
    Field("supplier", "Supplier", False, "supplier|supplier name|vendor|vendor name"),
    Field("supplier_due", "Supplier delivery due", False, "supplier due|supplier due date|po due|"
          "po due date|expected date|expected|eta|expected delivery|po expected date|inbound date"),
    Field("supplier_arrived", "Supplier delivery arrived", False, "supplier arrived|received|"
          "received date|date received|goods in date|booked in|po received date|po received"),
]  # fmt: skip

STOCK = [
    Field("product", "Product", True, ORDERS[2].names),
    Field("site", "Site", True, ORDERS[6].names),
    Field("spare", "Spare units", True, "spare|spare units|spare stock|free stock|available|"
          "available qty|available stock|qty available|unallocated|free qty|stock"),
]  # fmt: skip


@dataclass(frozen=True)
class Sheet:
    headers: list[str]
    rows: list[list[str]]  # as long as `headers`, spaces trimmed
    first_row: int = 2  # its number in the spreadsheet

    def example(self, column: int) -> str:
        """A value from this column, so a person can see whether the guess is right."""
        return next((r[column] for r in self.rows if r[column]), "")[:60]


def _text(data: bytes) -> str:
    if data.startswith(b"PK"):
        raise BadFile("That is an Excel file. In Excel, choose Save As, then CSV UTF-8.")
    if data.startswith((b"\xff\xfe", b"\xfe\xff")):
        return data.decode("utf-16", errors="replace")
    try:
        text = data.decode("utf-8-sig")
    except UnicodeDecodeError:
        text = data.decode("cp1252", errors="replace")  # Excel's plain "CSV" on Windows
    if "\x00" in text:
        raise BadFile("That is not a CSV file.")
    return text


def read(data: bytes) -> Sheet:
    if len(data) > MAX_BYTES:
        raise BadFile("The file is larger than 2 MB. Send fewer weeks of orders.")
    text = _text(data)
    first = next((line for line in text.splitlines() if line.strip(" ,;\t|")), "")
    if not first:
        raise BadFile("The file is empty.")
    separator = max(",;\t|", key=first.count)
    try:
        lines = [
            [" ".join(cell.split()) for cell in row]
            for row in csv.reader(io.StringIO(text), delimiter=separator)
        ]
    except csv.Error as err:
        raise BadFile("The file could not be read as a CSV.") from err
    blank = next(i for i, line in enumerate(lines) if any(line))
    top, *rows = lines[blank:]
    if len(top) > MAX_COLUMNS:
        raise BadFile(f"The file has more than {MAX_COLUMNS} columns.")
    if not any(any(r) for r in rows):
        raise BadFile("The file has a heading row and nothing under it.")
    if len(rows) > MAX_ROWS:
        raise BadFile(f"The file has more than {MAX_ROWS:,} rows. Send fewer weeks of orders.")
    headers: list[str] = []
    for i, name in enumerate(top):
        name = name[:60] or f"Column {i + 1}"
        headers.append(name if name not in headers else f"{name} ({i + 1})")
    n = len(headers)
    return Sheet(headers, [(r + [""] * n)[:n] for r in rows], blank + 2)


def _plain(name: str) -> str:
    return " ".join(re.sub(r"[^a-z0-9]+", " ", name.lower()).split())


def guess(fields: list[Field], headers: list[str]) -> dict[str, str | None]:
    """field key -> the file's column. Our order of names is the order of preference."""
    left: dict[str, str] = {}
    for h in headers:
        left.setdefault(_plain(h), h)
    out: dict[str, str | None] = {}
    for f in fields:
        names = [_plain(f.label), *f.names.split("|")]
        hit = next((n for n in names if n in left), None)
        out[f.key] = left.pop(hit) if hit else None
    return out
