"""Late-delivery plans in Postgres: build a case from the ERP, save a draft, approve or dismiss.

  draft ── approve ──► approved     (a person; the messages may be edited first)
    └───── dismiss ──► dismissed

Nothing is sent. "Approved" means these are the messages and stock moves a person agreed to.
"""

from __future__ import annotations

from collections.abc import Mapping
from datetime import date, timedelta
from typing import Any, LiteralString

from psycopg.types.json import Jsonb

from services.ap.rules import add_working_days
from services.ap.store import row, rows
from services.disruption.desk import Case, Desk, Option, Order, day, message_problems
from services.pg import Conn

SITES = {"LDS": "Leeds", "DAV": "Daventry", "BRS": "Bristol"}
# Our assumptions, for Tom to confirm (as are the rules in desk.policy_plan).
EXPRESS_WORKING_DAYS = 5
UNPACK_WORKING_DAYS = 1  # from the delivery arriving to the customer having it
MAX_DAYS_LATE = 90
NOTE_DAYS = 180
NOTES_EACH = 3  # for one customer: every note costs tokens in every later prompt


class Refused(Exception):
    """It can't be done, and why. Safe to show to the person."""

    def __init__(self, why: str, status: int = 409) -> None:
        super().__init__(why)
        self.status = status


async def log(conn: Conn, case_id: int | None, actor: str, action: str, detail: str = "") -> None:
    await conn.execute(
        "INSERT INTO late.events (case_id, actor, action, detail) VALUES (%s, %s, %s, %s)",
        (case_id, actor, action, detail),
    )


# --- from the ERP -----------------------------------------------------------------------------

_DELIVERIES: LiteralString = """
    SELECT po.po_id, po.supplier_name, po.site_id, po.expected_date, min(l.description) AS product,
           count(DISTINCT o.order_id) AS orders, min(o.promised_date) AS first_promised,
           count(DISTINCT o.order_id) FILTER (WHERE o.segment = 'key_account') AS key_accounts,
           c.case_id, c.status AS plan_status
    FROM reporting.purchase_orders po
    JOIN reporting.order_lines l ON l.po_id = po.po_id
    JOIN reporting.orders o ON o.order_id = l.order_id
    LEFT JOIN late.cases c ON c.po_id = po.po_id AND c.status <> 'dismissed'
    WHERE po.received_date IS NULL AND o.status IN ('open', 'picking') AND o.promised_date > %s
    GROUP BY po.po_id, po.supplier_name, po.site_id, po.expected_date, c.case_id, c.status
    ORDER BY orders DESC, first_promised, po.po_id LIMIT 100"""


async def deliveries(conn: Conn, today: date) -> list[dict[str, Any]]:
    """Supplier deliveries that have not arrived and that customers are waiting for."""
    return await rows(conn, _DELIVERIES, today)


async def build_case(conn: Conn, po_id: str, new_date: date, today: date) -> tuple[Case, str, str]:
    """(the case, sku, the site with spare stock). The facts come from the ERP, not the caller."""
    if not today < new_date <= today + timedelta(days=MAX_DAYS_LATE):
        raise Refused(f"The new date must be in the next {MAX_DAYS_LATE} days.", 422)
    po = await row(conn, "SELECT * FROM reporting.purchase_orders WHERE po_id = %s", po_id)
    if po is None:
        raise Refused("There is no such delivery.", 404)
    if po["received_date"]:
        raise Refused(f"This delivery arrived on {day(po['received_date'])}.")
    wait_date = add_working_days(new_date, UNPACK_WORKING_DAYS)
    found = await rows(
        conn,
        """SELECT o.order_id, o.customer_name, o.segment, o.promised_date,
                  round(o.value_gbp)::int AS value_gbp, sum(l.qty)::int AS qty,
                  min(l.description) AS product
           FROM reporting.orders o JOIN reporting.order_lines l USING (order_id)
           WHERE l.po_id = %s AND o.status IN ('open', 'picking')
             AND o.promised_date > %s AND o.promised_date < %s
           GROUP BY 1, 2, 3, 4, 5 ORDER BY 1""",
        po_id, today, wait_date,
    )  # fmt: skip
    if not found:
        raise Refused("No order that is still due will be late because of this delivery.")
    # The ERP does not know what other approved plans have promised, so take that off.
    stock = await row(
        conn,
        """SELECT s.site_id, greatest(0, s.spare - coalesce((
                     SELECT sum(c.moved_qty) FROM late.cases c
                     WHERE c.status = 'approved' AND c.sku = s.sku AND c.from_site = s.site_id
                  ), 0))::int AS spare
           FROM reporting.stock s WHERE s.sku = %s AND s.site_id <> %s
           ORDER BY spare DESC, s.site_id LIMIT 1""",
        po["sku"], po["site_id"],
    )  # fmt: skip
    from_site = stock["site_id"] if stock else ""  # an imported company may have one site only
    case = Case(
        case_id=po_id,
        tests="",
        supplier=po["supplier_name"],
        supplier_email="",  # the coordinator gives us the date; no outsider's text gets this far
        product=found[0]["product"],
        site=SITES.get(po["site_id"], po["site_id"]),
        other_site=SITES.get(from_site, from_site) or "another site",
        spare_stock=stock["spare"] if stock else 0,
        express_date=add_working_days(today, EXPRESS_WORKING_DAYS),
        wait_date=wait_date,
        orders=[
            Order(
                order_id=o["order_id"],
                customer=o["customer_name"],
                key_account=o["segment"] == "key_account",
                qty=o["qty"],
                value_gbp=o["value_gbp"],
                promised=o["promised_date"],
            )
            for o in found
        ],
    )
    return case, po["sku"], from_site


def moved(case: Case, plan: Mapping[str, Option]) -> int:
    return sum(o.qty for o in case.orders if plan[o.order_id] == "transfer")


# --- words the model did not manage to write --------------------------------------------------


def template_brief(case: Case) -> str:
    orders = ", ".join(
        f"{o.order_id} (key account)" if o.key_account else o.order_id for o in case.orders
    )
    return (
        f"The {case.product} delivery from {case.supplier} for {case.site} is late. "
        f"Customers can have it on {day(case.wait_date)}. {case.other_site} has "
        f"{case.spare_stock} units to spare. Orders affected: {orders}."
    )


def template_message(order: Order, new: date) -> str:
    return (
        f"We are sorry: your order {order.order_id} will be late. It was due on "
        f"{day(order.promised)} and will now arrive on {day(new)}. "
        "Please reply if that date does not work for you."
    )


def fill_gaps(desk: Desk) -> dict[str, str]:
    """Anything the model left out, from a template. Returns who wrote what."""
    by = {"brief": "model"} | dict.fromkeys(desk.messages, "model")
    if not desk.brief:
        desk.brief, by["brief"] = template_brief(desk.case), "template"
    for o in desk.changed():
        if o.order_id not in desk.messages:
            new = desk.case.new_date(o, desk.plan[o.order_id])
            desk.messages[o.order_id] = template_message(o, new)
            by[o.order_id] = "template"
    return by


# --- the plan's life --------------------------------------------------------------------------


async def check_free(conn: Conn, po_id: str) -> dict[str, Any] | None:
    """The live draft for this delivery, if there is one. Refuses if a plan was approved."""
    live = await row(
        conn, "SELECT * FROM late.cases WHERE po_id = %s AND status <> 'dismissed'", po_id
    )
    if live and live["status"] == "approved":
        raise Refused(f"Plan {live['case_id']} for this delivery is already approved.")
    return live


async def save_draft(
    conn: Conn, desk: Desk, by: dict[str, str], new_date: date, sku: str, from_site: str, oid: str
) -> int:
    """Save it. An older draft for the same delivery is dismissed."""
    async with conn.transaction():
        await conn.execute(
            "SELECT pg_advisory_xact_lock(hashtextextended(%s, 1))", (desk.case.case_id,)
        )
        if old := await check_free(conn, desk.case.case_id):
            await conn.execute(
                """UPDATE late.cases SET status = 'dismissed', decided_by = %s, decided_at = now()
                   WHERE case_id = %s""",
                (oid, old["case_id"]),
            )
            await log(conn, old["case_id"], oid, "dismissed", "replaced by a newer draft")
        saved = await row(
            conn,
            """INSERT INTO late.cases (po_id, new_date, facts, plan, brief, messages, written_by,
                   sku, from_site, moved_qty, created_by)
               VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s) RETURNING case_id""",
            desk.case.case_id, new_date, Jsonb(desk.case.model_dump(mode="json")),
            Jsonb(desk.plan), desk.brief, Jsonb(desk.messages), Jsonb(by), sku, from_site,
            moved(desk.case, desk.plan), oid,
        )  # fmt: skip
        assert saved
        await log(conn, saved["case_id"], oid, "drafted")
    return int(saved["case_id"])


async def get(conn: Conn, case_id: int, lock: bool = False) -> dict[str, Any]:
    q: LiteralString = "SELECT * FROM late.cases WHERE case_id = %s"
    found = await row(conn, q + " FOR UPDATE" if lock else q, case_id)
    if found is None:
        raise Refused("There is no such plan.", 404)
    return found


async def approve(
    conn: Conn, case_id: int, oid: str, edited: Mapping[str, str], today: date
) -> None:
    """A person agrees to the stock moves and the messages, changed or not.

    Everything is checked again: the ERP may have moved on, another plan may have taken the
    stock, and a person can mistype a date just as a model can.
    """
    refusal: Refused | None = None
    async with conn.transaction():
        saved = await get(conn, case_id, lock=True)
        # One approval per product at a time, or two plans could promise the same stock.
        await conn.execute("SELECT pg_advisory_xact_lock(hashtextextended(%s, 2))", (saved["sku"],))
        try:
            messages = await _checked(conn, saved, edited, today)
        except Refused as err:
            refusal = err
            await log(conn, case_id, oid, "refused", str(err))
        else:
            by = saved["written_by"] | {
                i: "person" for i, text in messages.items() if text != saved["messages"][i]
            }
            await conn.execute(
                """UPDATE late.cases SET status = 'approved', messages = %s, written_by = %s,
                       decided_by = %s, decided_at = now() WHERE case_id = %s""",
                (Jsonb(messages), Jsonb(by), oid, case_id),
            )
            changed = sum(v == "person" for v in by.values())
            await log(conn, case_id, oid, "approved", f"{changed} message(s) edited")
    if refusal:  # raised after the transaction, so the refusal is saved, not rolled back
        raise refusal


async def _checked(
    conn: Conn, saved: dict[str, Any], edited: Mapping[str, str], today: date
) -> dict[str, str]:
    if saved["status"] != "draft":
        raise Refused(f"This plan is already {saved['status']}.")
    case = Case.model_validate(saved["facts"])
    now, _, _ = await build_case(conn, saved["po_id"], saved["new_date"], today)
    if now != case:
        raise Refused("Orders, stock or dates have changed since this draft. Make a new plan.")
    messages: dict[str, str] = dict(saved["messages"])
    if unknown := set(edited) - set(messages):
        raise Refused(f"No message is needed for {', '.join(sorted(unknown))}.", 422)
    messages |= {i: text.strip() for i, text in edited.items()}
    orders = {o.order_id: o for o in case.orders}
    for i, text in messages.items():
        new = case.new_date(orders[i], saved["plan"][i])
        if problems := message_problems(case, orders[i], new, text):
            raise Refused(f"Message for {i}: {' '.join(problems)}", 422)
    return messages


async def dismiss(conn: Conn, case_id: int, oid: str, reason: str) -> None:
    async with conn.transaction():
        saved = await get(conn, case_id, lock=True)
        if saved["status"] != "draft":
            raise Refused(f"This plan is already {saved['status']}.")
        await conn.execute(
            """UPDATE late.cases SET status = 'dismissed', decided_by = %s, decided_at = now()
               WHERE case_id = %s""",
            (oid, case_id),
        )
        await log(conn, case_id, oid, "dismissed", reason)


# --- customer notes (memory.py's rules, in Postgres) ------------------------------------------


async def propose_note(conn: Conn, customer: str, text: str, oid: str, today: date) -> int:
    known = await row(conn, "SELECT 1 AS x FROM reporting.customers WHERE name = %s", customer)
    if not known:
        raise Refused("There is no such customer.", 404)
    saved = await row(
        conn,
        """INSERT INTO late.notes (customer, text, proposed_by, expires)
           VALUES (%s, %s, %s, %s) RETURNING note_id""",
        customer, " ".join(text.split()), oid, today + timedelta(days=NOTE_DAYS),
    )  # fmt: skip
    assert saved
    return int(saved["note_id"])


async def approve_note(conn: Conn, note_id: int, oid: str) -> None:
    done = await row(
        conn,
        """UPDATE late.notes SET approved_by = %s WHERE note_id = %s AND approved_by IS NULL
           RETURNING customer""",
        oid, note_id,
    )  # fmt: skip
    if done is None:
        raise Refused("There is no such note waiting for approval.", 404)
    await log(conn, None, oid, "note approved", f"note {note_id}")


async def forget(conn: Conn, customer: str, oid: str) -> int:
    gone = await rows(
        conn, "DELETE FROM late.notes WHERE customer = %s RETURNING note_id", customer
    )
    await log(conn, None, oid, "notes deleted", f"{len(gone)} note(s)")  # never whose, or what
    return len(gone)


async def recall(conn: Conn, case: Case, today: date) -> dict[str, list[str]]:
    """Approved, in-date notes for each order's customer, newest first."""
    found = await rows(
        conn,
        """SELECT customer, text FROM late.notes WHERE customer = ANY(%s)
             AND approved_by IS NOT NULL AND expires >= %s ORDER BY note_id DESC""",
        [o.customer for o in case.orders], today,
    )  # fmt: skip
    out: dict[str, list[str]] = {}
    for o in case.orders:
        if mine := [n["text"] for n in found if n["customer"] == o.customer][:NOTES_EACH]:
            out[o.order_id] = mine
    return out
