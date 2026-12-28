"""The life of an invoice (Week 7 step 6): human approval that survives restarts, and posting
that cannot happen twice.

    intake ─► on_hold / exception ─► (checked again) ─┐
       │                                              ▼
       ├─► awaiting_approval ─ approve ─► ready_to_post ─ queue ─► posted
       │          └─ reject ─► rejected       ▲
       └──────────────────────────────────────┘ (matches, £5,000 net or less)

Nothing waits in memory. "Waiting for approval" is a row in Postgres, so a wait of days costs
nothing and a restart loses nothing. A model has no way to call anything in this file.
"""

from __future__ import annotations

from datetime import date
from typing import Any

from psycopg.types.json import Jsonb

from services.ap.erp import number_key
from services.ap.extract import ExtractedInvoice
from services.ap.matching import Decision, Outcome, Suggester, check_invoice
from services.ap.note import NoteResult
from services.ap.rules import ApRules, add_working_days
from services.ap.store import (
    Conn,
    PgErp,
    PgLedger,
    log,
    queue_for_posting,
    replace_billed,
    row,
    rows,
)

SYSTEM = "system"
STATUS = {
    Outcome.POST: "ready_to_post",
    Outcome.APPROVE: "awaiting_approval",
    Outcome.HOLD: "on_hold",
    Outcome.EXCEPTION: "exception",
}


class Refused(Exception):
    """This person may not do this, or it can no longer be done. Safe to show to them."""


class CannotPost(Exception):
    """Trying again will not help: the message goes straight to the dead-letter queue."""


async def intake(
    conn: Conn,
    invoice_id: str,
    inv: ExtractedInvoice,
    as_of: date,
    *,
    rules: ApRules | None = None,
    suggester: Suggester | None = None,
) -> Decision | None:
    """Check an invoice and save the result. Also used to check a held one again.

    None = nothing to do: it has already moved on, so a repeated call can't undo an approval.
    """
    rules = rules or ApRules()
    async with conn.transaction():
        # One invoice per supplier at a time. Without this, two copies arriving together would
        # each look for the other, find nothing, and both pass as the original.
        lock = (inv.supplier_name or "unknown").strip().lower()
        await conn.execute("SELECT pg_advisory_xact_lock(hashtextextended(%s, 0))", (lock,))
        q = "SELECT status, first_seen FROM ap.invoices WHERE invoice_id = %s FOR UPDATE"
        old = await row(conn, q, invoice_id)
        if old and old["status"] not in ("on_hold", "exception"):
            return None
        before = old["status"] if old else None
        first_seen = old["first_seen"] if old else as_of
        erp = PgErp(conn)
        d = await check_invoice(
            invoice_id, inv, erp, PgLedger(conn), as_of=as_of, first_seen=first_seen,
            rules=rules, suggester=suggester,
        )  # fmt: skip
        pos = [po for po_id, _ in d.billed if (po := await erp.po(po_id))]
        sites = sorted({po.site_id for po in pos})
        role = d.approver
        if role == "site_manager" and len(sites) != 1:
            role = "financial_controller"  # no single site manager can speak for two sites
        status = STATUS[d.outcome]
        values = {
            "id": invoice_id,
            "supplier": d.supplier_id,
            "number": inv.invoice_number,
            "key": number_key(inv.invoice_number) if inv.invoice_number else None,
            "net": inv.net,
            "dated": inv.invoice_date,
            "due": inv.due_date,
            "seen": first_seen,
            "status": status,
            "recheck": d.recheck_until,
            "sites": sites,
            "raised": sorted({po.raised_by for po in pos}),
            "role": role,
            "read": Jsonb(inv.model_dump(mode="json")),
            "by": add_working_days(as_of, rules.approval_working_days) if role else None,
        }
        await conn.execute(
            """INSERT INTO ap.invoices (invoice_id, supplier_id, invoice_number, number_key, net,
                   invoice_date, due_date, first_seen, status, recheck_until, site_ids, raised_by,
                   approver_role, approval_due, extracted)
               VALUES (%(id)s, %(supplier)s, %(number)s, %(key)s, %(net)s, %(dated)s, %(due)s,
                   %(seen)s, %(status)s, %(recheck)s, %(sites)s, %(raised)s, %(role)s, %(by)s,
                   %(read)s)
               ON CONFLICT (invoice_id) DO UPDATE SET
                   supplier_id = excluded.supplier_id, invoice_number = excluded.invoice_number,
                   number_key = excluded.number_key, net = excluded.net,
                   invoice_date = excluded.invoice_date, due_date = excluded.due_date,
                   status = excluded.status, recheck_until = excluded.recheck_until,
                   site_ids = excluded.site_ids, raised_by = excluded.raised_by,
                   approver_role = excluded.approver_role, approval_due = excluded.approval_due,
                   extracted = excluded.extracted,
                   note = NULL""",
            values,
        )
        await replace_billed(conn, invoice_id, d.billed)
        if status == "ready_to_post":
            await queue_for_posting(conn, invoice_id)
        codes = ", ".join(f.code.value for f in d.findings)
        await log(conn, invoice_id, SYSTEM, "checked", before, status, codes)
        return d


async def save_note(conn: Conn, invoice_id: str, result: NoteResult) -> bool:
    """Attach the clerk's note. Written after intake has been saved, so a slow model never holds
    the supplier's lock. False = the invoice moved on meanwhile, and the note no longer applies."""
    async with conn.transaction():
        saved = await row(
            conn,
            """UPDATE ap.invoices SET note = %s WHERE invoice_id = %s AND status = 'exception'
               RETURNING invoice_id""",
            Jsonb(result.note.model_dump()), invoice_id,
        )  # fmt: skip
        if saved:
            detail = f"written by the {result.source}, {result.rounds} draft(s)"
            await log(conn, invoice_id, SYSTEM, "note", detail=detail)
    return saved is not None


# --- approval ---------------------------------------------------------------------------------


async def why_not(conn: Conn, inv: dict[str, Any], oid: str) -> str | None:
    """The reason this person may not decide on this invoice, or None if they may."""
    if inv["status"] != "awaiting_approval":
        return f"This invoice is not waiting for approval (it is {inv['status']})."
    roles = await rows(conn, "SELECT * FROM ap.approvers WHERE oid = %s", oid)
    if any(r["erp_name"] in inv["raised_by"] for r in roles):
        return "You raised a purchase order on this invoice, so someone else must approve it."
    for r in roles:
        right_site = r["site_id"] == "*" or [r["site_id"]] == inv["site_ids"]
        if r["role"] == inv["approver_role"] and right_site:
            return None
    return f"This invoice needs the {inv['approver_role'].replace('_', ' ')}."


async def decide(conn: Conn, invoice_id: str, oid: str, approve: bool, reason: str = "") -> str:
    """One person's decision. `oid` must come from a validated token, never from the request.

    Refusals are recorded too: auditors ask about those as much as about approvals.
    """
    if not approve and not reason.strip():
        raise Refused("Say why you are rejecting it.")
    async with conn.transaction():
        # FOR UPDATE: if two people decide at the same moment, the second waits, then sees that
        # it has already been decided.
        inv = await row(
            conn, "SELECT * FROM ap.invoices WHERE invoice_id = %s FOR UPDATE", invoice_id
        )
        refusal = await why_not(conn, inv, oid) if inv else "There is no such invoice."
        if refusal:
            await log(conn, invoice_id, oid, "refused", detail=refusal)
        else:
            assert inv
            status = "ready_to_post" if approve else "rejected"
            await conn.execute(
                "UPDATE ap.invoices SET status = %s, approved_by = %s WHERE invoice_id = %s",
                (status, oid if approve else None, invoice_id),
            )
            if approve:
                await queue_for_posting(conn, invoice_id)
            action = "approved" if approve else "rejected"
            await log(conn, invoice_id, oid, action, inv["status"], status, reason)
    if refusal:  # raised after the transaction, so the refusal is saved, not rolled back
        raise Refused(refusal)
    return status


async def waiting_for(conn: Conn, oid: str) -> list[dict[str, Any]]:
    """What this person can decide now, oldest first."""
    q = "SELECT * FROM ap.invoices WHERE status = 'awaiting_approval' ORDER BY seq"
    found = await rows(conn, q)
    return [i for i in found if await why_not(conn, i, oid) is None]


async def escalate(conn: Conn, as_of: date) -> list[str]:
    """No decision in time: over to the Financial Controller. Time never approves anything.

    CFO invoices stay with the CFO: they are above the Controller's own limit.
    """
    async with conn.transaction():
        moved = await rows(
            conn,
            """UPDATE ap.invoices SET approver_role = 'financial_controller'
               WHERE status = 'awaiting_approval' AND approver_role = 'site_manager'
                 AND approval_due < %s RETURNING invoice_id""",
            as_of,
        )
        for m in moved:
            await log(conn, m["invoice_id"], SYSTEM, "escalated", detail="no decision in time")
    return [m["invoice_id"] for m in moved]


# --- posting ----------------------------------------------------------------------------------


async def post(conn: Conn, invoice_id: str) -> str:
    """Handle one "post this" message. Safe to run any number of times.

    The message carries only the invoice id. Whether it may be paid is read here, from the
    database, so a forged or stale message cannot pay anything.
    """
    async with conn.transaction():
        inv = await row(
            conn, "SELECT * FROM ap.invoices WHERE invoice_id = %s FOR UPDATE", invoice_id
        )
        if inv is None:
            raise CannotPost("no such invoice")
        if inv["status"] == "posted":
            return "already posted"
        if inv["status"] != "ready_to_post":
            raise CannotPost(f"status is {inv['status']}, not ready_to_post")
        new = await row(
            conn,
            """INSERT INTO ap.postings (supplier_id, number_key, invoice_id, net)
               VALUES (%s, %s, %s, %s) ON CONFLICT DO NOTHING RETURNING invoice_id""",
            inv["supplier_id"], inv["number_key"], invoice_id, inv["net"],
        )  # fmt: skip
        status = "posted" if new else "exception"
        detail = "" if new else "this supplier and invoice number were already paid"
        await conn.execute(
            "UPDATE ap.invoices SET status = %s WHERE invoice_id = %s", (status, invoice_id)
        )
        await log(conn, invoice_id, SYSTEM, "posting", inv["status"], status, detail)
        return status
