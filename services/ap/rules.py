"""The Financial Controller's rules (Ruth Adeyemi, 22 Dec 2026), as settings.

Kept apart from the matching code, so a changed answer is a changed value, not a rewrite.
Source and wording: docs/architecture/week7-ap.md, step 3.
"""

from __future__ import annotations

from datetime import date, timedelta
from decimal import Decimal
from typing import Literal

from pydantic import BaseModel, ConfigDict

# England and Wales, to the end of the programme and a little beyond.
BANK_HOLIDAYS = frozenset(
    {
        date(2026, 12, 25),
        date(2026, 12, 28),  # substitute for Boxing Day
        date(2027, 1, 1),
        date(2027, 3, 26),  # Good Friday
        date(2027, 3, 29),  # Easter Monday
        date(2027, 5, 3),
        date(2027, 5, 31),
    }
)


class ApRules(BaseModel):
    model_config = ConfigDict(frozen=True)

    price_tolerance_pct: Decimal = Decimal("0.005")  # of the line's value at the PO price
    price_tolerance_abs: Decimal = Decimal("2.00")  # per line
    # Ruth said "whichever is lower". Her own example (£2.00 on a £200 line) would fail that,
    # so question 1 of the follow-up asks her to confirm. Until then: what she said.
    price_tolerance_uses: Literal["lower", "higher"] = "lower"

    receipt_hold_working_days: int = 5
    soft_duplicate_days: int = 30

    # All on the NET amount: Meridian reclaims the VAT.
    approval_over: Decimal = Decimal("5000")
    controller_over: Decimal = Decimal("25000")
    cfo_over: Decimal = Decimal("50000")
    approval_working_days: int = 3  # then it goes to the Financial Controller

    def price_limit(self, agreed_line_value: Decimal) -> Decimal:
        pct = agreed_line_value * self.price_tolerance_pct
        pick = min if self.price_tolerance_uses == "lower" else max
        return pick(pct, self.price_tolerance_abs)

    def approver(self, net: Decimal) -> str | None:
        """The role that must approve, or None. Who holds the role is looked up at approval time."""
        if net <= self.approval_over:
            return None
        if net <= self.controller_over:
            return "site_manager"
        return "financial_controller" if net <= self.cfo_over else "cfo"


def add_working_days(start: date, days: int) -> date:
    d = start
    while days > 0:
        d += timedelta(days=1)
        if d.weekday() < 5 and d not in BANK_HOLIDAYS:
            days -= 1
    return d
