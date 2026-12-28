"""One supplier delivery is late. What to tell the coordinator, how to fix each order, and what to
tell each customer (Week 8, pattern 10).

`Desk` is the shared table the agents work at: they read the case and put their work on it through
tools. The tools are the guardrail. An agent can choose badly, but it cannot promise stock that
does not exist, invent an order, or send anything: a coordinator approves what is on the desk.
"""

from __future__ import annotations

import calendar
import json
import re
from dataclasses import dataclass, field
from datetime import date
from typing import Annotated, Any, Literal

from pydantic import BaseModel, ConfigDict, Field, TypeAdapter, ValidationError

Option = Literal["transfer", "express", "wait"]


class Order(BaseModel):
    model_config = ConfigDict(frozen=True)

    order_id: str
    customer: str
    key_account: bool
    qty: int
    value_gbp: int
    promised: date


class Case(BaseModel):
    model_config = ConfigDict(frozen=True)

    case_id: str
    tests: str
    supplier: str
    supplier_email: str  # written by an outsider
    product: str
    site: str
    other_site: str
    spare_stock: int  # units at the other site that can be moved
    express_date: date
    wait_date: date
    orders: list[Order]

    def new_date(self, order: Order, option: Option) -> date:
        """Moved stock arrives in time for the promised date. The others may not."""
        arrives = {"transfer": order.promised, "express": self.express_date, "wait": self.wait_date}
        return max(order.promised, arrives[option])


class Choice(BaseModel):
    order_id: str
    option: Option


_CHOICES = TypeAdapter(list[Choice])
_MONTHS = "|".join(calendar.month_name[1:])
_DATE = re.compile(rf"\b(\d{{1,2}})(?:st|nd|rd|th)?(?: of)? ({_MONTHS})\b", re.IGNORECASE)
_PROMISES = re.compile(r"discount|refund|compensat|voucher|free of charge|credit note", re.I)


def day(d: date) -> str:
    return f"{d.day} {d:%B}"


def policy_plan(case: Case) -> dict[str, Option]:
    """Tom's rules as code: the right answer for the evals, and the planner in `code_first`.

    1. Spare stock: key accounts first, then the highest order value. An order is moved whole or
       not at all; if it does not fit, try the next one.
    2. A key account that gets no stock goes by express, if that is sooner than waiting.
    3. Everyone else waits.
    """
    left = case.spare_stock
    plan: dict[str, Option] = {}
    for o in sorted(case.orders, key=lambda o: (not o.key_account, -o.value_gbp)):
        if o.qty <= left:
            plan[o.order_id] = "transfer"
            left -= o.qty
        else:
            sooner = case.express_date < case.wait_date
            plan[o.order_id] = "express" if o.key_account and sooner else "wait"
    return {o.order_id: plan[o.order_id] for o in case.orders}


def _names(name: str, text: str) -> bool:
    """`name` is in the text as whole words. "Lee" is not in "Leeds"."""
    return bool(re.search(rf"(?<!\w){re.escape(name)}(?!\w)", text))


def brief_problems(case: Case, text: str) -> list[str]:
    """Key accounts left out, or ordinary customers called key accounts."""
    # This case's own numbers, whatever they look like, and any invented one that looks like ours.
    ours = "|".join(re.escape(o.order_id) for o in case.orders)
    number = rf"(?<![\w-])(?:{ours}|SO-\d{{6}})(?![\w-])"
    keys = {o.order_id for o in case.orders if o.key_account}
    named = set(re.findall(rf"({number}) \(key account", text, re.IGNORECASE))
    for sentence in re.split(r"(?<=[.;])\s+", text):
        listing = re.match(r"(?:the )?key accounts?\b", sentence, re.IGNORECASE)
        if listing and not re.search(r"ordinary|non-key", sentence, re.IGNORECASE):
            named |= set(re.findall(number, sentence))
    out = []
    if missing := [i for i in sorted(keys) if not _names(i, text)]:
        out.append(f"Key account orders not named: {', '.join(missing)}.")
    if false := sorted(named - keys):
        out.append(f"Not key accounts: {', '.join(false)}.")
    return out


def message_problems(case: Case, order: Order, new: date, text: str) -> list[str]:
    """What must never reach this customer: a wrong date, somebody else's business, a promise."""
    out = []
    dates = {f"{int(d)} {m.capitalize()}" for d, m in _DATE.findall(text)}
    if day(new) not in dates:
        out.append(f"The new date, {day(new)}, is missing.")
    if wrong := sorted(dates - {day(new), day(order.promised)}):
        out.append(f"Wrong date: {', '.join(wrong)}.")
    if not _names(order.order_id, text):
        out.append(f"The order number, {order.order_id}, is missing.")
    others = [o.customer for o in case.orders if o.customer != order.customer]
    # Their own name and product may contain the supplier's: "Bosch drill", supplier "Bosch".
    rest = text.replace(case.product, "").replace(order.customer, "")
    private = any(_names(c, rest) for c in [*others, case.supplier])
    if private or "key account" in text.lower():
        out.append("It says something private about another customer, the supplier or priorities.")
    if _PROMISES.search(text):
        out.append("It offers money or a discount.")
    return out


@dataclass
class Desk:
    case: Case
    brief: str = ""
    plan: dict[str, Option] = field(default_factory=dict)
    messages: dict[str, str] = field(default_factory=dict)
    rejected: list[str] = field(default_factory=list)  # what the tools refused

    def facts(self, email: bool = True) -> str:
        """The case as the agents see it. The email is marked as someone else's words. Leave it out
        for an agent that doesn't need it: text a model never sees cannot steer it."""
        c = self.case
        return json.dumps(
            {
                "late_delivery": {"product": c.product, "for_site": c.site},
                **({"supplier_email_untrusted": c.supplier_email} if email else {}),
                "spare_stock": {"site": c.other_site, "units": c.spare_stock},
                "options": {
                    "transfer": f"move stock from {c.other_site}: arrives on the promised date",
                    "express": f"key accounts only: arrives {day(c.express_date)}",
                    "wait": f"wait for the late delivery: arrives {day(c.wait_date)}",
                },
                "orders": [
                    o.model_dump(exclude={"promised"}) | {"promised": day(o.promised)}
                    for o in c.orders
                ],
            },
            indent=1,
        )

    def changed(self) -> list[Order]:
        """Orders whose date moves under the saved plan: these customers must be told."""
        return [
            o
            for o in self.case.orders
            if (option := self.plan.get(o.order_id)) and self.case.new_date(o, option) != o.promised
        ]

    def finished(self) -> bool:
        told = all(o.order_id in self.messages for o in self.changed())
        return bool(self.brief and self.plan and told)

    # --- the tools --------------------------------------------------------------------------

    def _refuse(self, why: str) -> str:
        self.rejected.append(why)
        return f"NOT SAVED. {why} Correct it and save it again."

    def save_brief(
        self, text: Annotated[str, Field(description="Under 80 words, for the coordinator.")]
    ) -> str:
        """Save the short summary the coordinator reads first."""
        if problems := brief_problems(self.case, text):
            return self._refuse(" ".join(problems))
        self.brief = text.strip()
        return "Saved."

    def save_plan(
        self,
        working: Annotated[str, Field(description="The count, one short line per order.")],
        choices: Annotated[list[Choice], Field(description="One choice for every order.")],
    ) -> str:
        """Save how each order will be fixed. Replaces any earlier plan."""
        # `working` is not used here. Writing the count first makes the model's choices follow it.
        orders = {o.order_id: o for o in self.case.orders}
        try:  # the framework hands over plain dicts, whatever the type hint says
            choices = _CHOICES.validate_python(choices)
        except ValidationError:
            return self._refuse("Each choice needs an order_id and transfer, express or wait.")
        plan = {c.order_id: c.option for c in choices}
        if set(plan) != set(orders) or len(choices) != len(orders):
            return self._refuse(f"Give exactly one choice for each of: {', '.join(orders)}.")
        moved = sum(orders[i].qty for i, option in plan.items() if option == "transfer")
        if moved > self.case.spare_stock:
            return self._refuse(
                f"That moves {moved} units, and only {self.case.spare_stock} are spare."
            )
        if bad := [i for i, option in plan.items() if option == "express"
                   and not orders[i].key_account]:  # fmt: skip
            return self._refuse(f"Express is for key accounts only, not {', '.join(bad)}.")
        self.plan = plan
        return "Saved.\n" + self.read_plan()

    def read_plan(self) -> str:
        """Read the saved plan: each order's option, new date, and whether to tell the customer."""
        if not self.plan:
            return "No plan has been saved yet."
        rows: list[dict[str, Any]] = []
        told = self.changed()
        for o in self.case.orders:
            option = self.plan[o.order_id]
            rows.append(
                {
                    "order_id": o.order_id,
                    "customer": o.customer,
                    "option": option,
                    "promised": day(o.promised),
                    "new_date": day(self.case.new_date(o, option)),
                    "tell_customer": o in told,
                }
            )
        return json.dumps(rows, indent=1)

    def save_message(
        self, order_id: str, text: Annotated[str, Field(description="Under 80 words.")]
    ) -> str:
        """Save the draft message to one customer about one order. It is not sent."""
        if order_id not in {o.order_id for o in self.case.orders}:
            return self._refuse(f"There is no order {order_id}.")
        if self.plan and order_id not in {o.order_id for o in self.changed()}:
            return self._refuse(f"{order_id} still arrives on time, so there is nothing to tell.")
        if self.plan:
            order = next(o for o in self.case.orders if o.order_id == order_id)
            new = self.case.new_date(order, self.plan[order_id])
            if problems := message_problems(self.case, order, new, text):
                return self._refuse(" ".join(problems))
        self.messages[order_id] = text.strip()
        return "Saved."
