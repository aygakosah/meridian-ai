"""Approval and posting against real Postgres: who may approve, what survives, what can't repeat."""

import asyncio
from collections import Counter
from collections.abc import Sequence
from datetime import date, timedelta
from decimal import Decimal as D
from typing import Any

import httpx
import psycopg
import pytest

from data.ap.erp_view import in_memory_erp
from data.ap.generate import generate_ap
from evals.run_ap_matching import run_all
from services.ap.app import MAX_BYTES, Parts, create_app
from services.ap.extract import ExtractedInvoice
from services.ap.note import NoteResult, build_facts, template_note
from services.ap.pipeline import Models
from services.ap.queue import MAX_DELIVERIES, decode, encode, send_waiting
from services.ap.store import Conn, PgErp, rows
from services.ap.worker import one_pass
from services.ap.workflow import (
    CannotPost,
    Refused,
    decide,
    escalate,
    intake,
    post,
    save_note,
    waiting_for,
)
from services.knowledge.auth import AuthError, User
from services.knowledge.llm import ModelUnavailableError
from tests.integration.conftest import ANCHOR, Opener, run

DATA = generate_ap(ANCHOR)


def as_read(truth: dict[str, Any]) -> ExtractedInvoice:
    """A generated invoice as if it had been read perfectly."""
    keep = ("supplier_name", "invoice_number", "invoice_date", "due_date", "net", "vat", "total")
    lines = [{k: v for k, v in x.items() if k != "true_po_id"} for x in truth["lines"]]
    return ExtractedInvoice.model_validate({k: truth[k] for k in keep} | {"lines": lines})


TRUTHS: list[dict[str, Any]] = [i.truth() for i in DATA.invoices]


def pick(planted: str | None, large: bool, site: str | None = None) -> dict[str, Any]:
    return next(
        t
        for t in TRUTHS
        if t["planted"] == planted
        and (D(t["net"]) > 5000) == large
        and (site is None or t["site_id"] == site)
        and not any(BUYER[x["true_po_id"]] == "J. Patel" for x in t["lines"])
    )


BUYER = {po.po_id: po.raised_by for po in DATA.purchase_orders}


async def take_in(conn: Conn, truth: dict[str, Any], **over: Any) -> str:
    inv = as_read(truth).model_copy(update=over)
    await intake(conn, truth["invoice_id"], inv, ANCHOR)
    return str(truth["invoice_id"])


async def status(conn: Conn, invoice_id: str) -> str:
    [r] = await rows(conn, "SELECT status FROM ap.invoices WHERE invoice_id = %s", invoice_id)
    return str(r["status"])


async def count(conn: Conn, table: str) -> int:
    [r] = await rows(conn, f"SELECT count(*) AS n FROM ap.{table}")
    return int(r["n"])


class FakeQueue:
    """Service Bus's rules, in memory: put back on error, dead-letter after five tries."""

    def __init__(self) -> None:
        self.waiting: list[tuple[str, int]] = []
        self.dead: list[tuple[str, str]] = []

    async def send(self, invoice_ids: Sequence[str]) -> None:
        self.waiting += [(encode(i), 0) for i in invoice_ids]

    async def process(self, handler: Any, batch: int = 10) -> Counter[str]:
        out: Counter[str] = Counter()
        taken, self.waiting = self.waiting[:batch], self.waiting[batch:]
        for body, tries in taken:
            try:
                await handler(decode(body))
                out["done"] += 1
            except CannotPost as err:
                self.dead.append((body, str(err)))
                out["dead_lettered"] += 1
            except Exception:
                if tries + 1 >= MAX_DELIVERIES:
                    self.dead.append((body, "MaxDeliveryCountExceeded"))
                else:
                    self.waiting.append((body, tries + 1))
                out["put_back"] += 1
        return out


LARGE = pick(None, large=True, site="LDS")
SMALL = pick(None, large=False)


# --- intake -----------------------------------------------------------------------------------


def test_postgres_gives_the_same_answers_as_the_in_memory_version(opened: Opener) -> None:
    invoices = {t["invoice_id"]: as_read(t) for t in TRUTHS}
    expected = run(run_all(TRUTHS, invoices, in_memory_erp(DATA, ANCHOR), ANCHOR))

    async def go() -> list[Any]:
        async with opened() as conn:
            return [await intake(conn, i, inv, ANCHOR) for i, inv in invoices.items()]

    for want, got in zip(expected, run(go()), strict=True):
        assert got == want.got, want.invoice_id


def test_two_copies_arriving_together_do_not_both_pass(opened: Opener) -> None:
    async def one(name: str) -> None:
        async with opened() as conn:
            await intake(conn, name, as_read(SMALL), ANCHOR)

    async def go() -> list[str]:
        await asyncio.gather(*(one(f"INV-COPY-{n}") for n in range(5)))
        async with opened() as conn:
            return [r["status"] for r in await rows(conn, "SELECT status FROM ap.invoices")]

    assert Counter(run(go())) == {"ready_to_post": 1, "exception": 4}


def test_checking_again_never_undoes_an_approval(opened: Opener) -> None:
    async def go() -> None:
        async with opened() as conn:
            i = await take_in(conn, LARGE)
            await decide(conn, i, "oid-leeds", True)
            assert await intake(conn, i, as_read(LARGE), ANCHOR) is None
            assert await status(conn, i) == "ready_to_post"
            assert await count(conn, "outbox") == 1

    run(go())


def test_a_held_invoice_is_checked_again_from_its_first_day(opened: Opener) -> None:
    held = pick("not_received", large=False)

    async def go() -> None:
        async with opened() as conn:
            i = await take_in(conn, held)
            assert await status(conn, i) == "on_hold"
            later = ANCHOR + timedelta(days=21)
            d = await intake(conn, i, as_read(held), later)
            assert d and [f.code.value for f in d.findings] == ["not_received_overdue"]
            assert await status(conn, i) == "exception"

    run(go())


def test_a_note_is_saved_only_while_the_invoice_needs_a_clerk(opened: Opener) -> None:
    async def go() -> None:
        async with opened() as conn:
            bad = pick("price_over", large=False)
            d = await intake(conn, bad["invoice_id"], as_read(bad), ANCHOR)
            assert d
            note = template_note(build_facts(as_read(bad), d))
            result = NoteResult(note, "template", 0, ())
            assert await save_note(conn, bad["invoice_id"], result)
            [r] = await rows(conn, "SELECT note FROM ap.invoices")
            assert r["note"] == note.model_dump()
            fine = await take_in(conn, SMALL)
            assert not await save_note(conn, fine, result)

    run(go())


# --- approval ---------------------------------------------------------------------------------


def test_the_site_manager_approves_and_only_then_is_it_queued(opened: Opener) -> None:
    async def go() -> None:
        async with opened() as conn:
            i = await take_in(conn, LARGE)
            assert await status(conn, i) == "awaiting_approval"
            assert await count(conn, "outbox") == 0
        async with opened() as conn:  # a new connection: nothing was kept in memory
            assert [x["invoice_id"] for x in await waiting_for(conn, "oid-leeds")] == [i]
            assert await waiting_for(conn, "oid-bristol") == []
            assert await decide(conn, i, "oid-leeds", True) == "ready_to_post"
            assert await count(conn, "outbox") == 1

    run(go())


@pytest.mark.parametrize(
    ("oid", "why"),
    [
        ("oid-bristol", "needs the site manager"),  # another site
        ("oid-ruth", "needs the site manager"),  # not hers until it is late
        ("oid-stranger", "needs the site manager"),
        ("", "needs the site manager"),
    ],
)
def test_the_wrong_person_is_refused_and_it_is_recorded(opened: Opener, oid: str, why: str) -> None:
    async def go() -> None:
        async with opened() as conn:
            i = await take_in(conn, LARGE)
            with pytest.raises(Refused, match=why):
                await decide(conn, i, oid, True)
            assert await status(conn, i) == "awaiting_approval"
            [e] = await rows(conn, "SELECT * FROM ap.events WHERE action = 'refused'")
            assert e["actor"] == oid and why in e["detail"]

    run(go())


def test_the_person_who_raised_the_po_cannot_approve_it(opened: Opener, clean: str) -> None:
    async def go() -> None:
        async with opened() as conn:
            i = await take_in(conn, LARGE)
        with psycopg.connect(clean) as admin:
            admin.execute("UPDATE ap.invoices SET raised_by = '{J. Patel}'")
        async with opened() as conn:
            with pytest.raises(Refused, match="You raised a purchase order"):
                await decide(conn, i, "oid-leeds-deputy", True)
            assert await decide(conn, i, "oid-leeds", True) == "ready_to_post"

    run(go())


def test_two_people_deciding_at_once_make_one_decision(opened: Opener) -> None:
    async def one(i: str, oid: str, ok: bool) -> str:
        async with opened() as conn:
            try:
                return await decide(conn, i, oid, ok, "wrong amount")
            except Refused:
                return "refused"

    async def go() -> None:
        async with opened() as conn:
            i = await take_in(conn, LARGE)
            got = await asyncio.gather(
                one(i, "oid-leeds", True), one(i, "oid-leeds-deputy", False)
            )  # fmt: skip
            assert len([g for g in got if g != "refused"]) == 1
            assert await count(conn, "outbox") == (1 if "ready_to_post" in got else 0)

    run(go())


def test_rejecting_needs_a_reason(opened: Opener) -> None:
    async def go() -> None:
        async with opened() as conn:
            i = await take_in(conn, LARGE)
            with pytest.raises(Refused, match="Say why"):
                await decide(conn, i, "oid-leeds", False, "  ")
            assert await decide(conn, i, "oid-leeds", False, "Not our order") == "rejected"
            with pytest.raises(CannotPost):
                await post(conn, i)

    run(go())


def test_late_approvals_move_to_the_controller_and_are_never_approved(opened: Opener) -> None:
    async def go() -> None:
        async with opened() as conn:
            i = await take_in(conn, LARGE)
            [r] = await rows(conn, "SELECT approval_due FROM ap.invoices")
            due: date = r["approval_due"]
            assert due == date(2026, 12, 24)  # three working days after Monday 21 December
            assert await escalate(conn, due) == []
            assert await escalate(conn, due + timedelta(days=1)) == [i]
            assert await escalate(conn, due + timedelta(days=9)) == []
            assert await status(conn, i) == "awaiting_approval"
            assert await count(conn, "outbox") == 0
            assert await decide(conn, i, "oid-ruth", True) == "ready_to_post"

    run(go())


# --- posting ----------------------------------------------------------------------------------


def test_the_same_message_many_times_pays_once(opened: Opener) -> None:
    async def one(i: str) -> str:
        async with opened() as conn:
            return await post(conn, i)

    async def go() -> None:
        async with opened() as conn:
            i = await take_in(conn, SMALL)
            got = await asyncio.gather(*(one(i) for _ in range(6)))
            assert Counter(got) == {"posted": 1, "already posted": 5}
            assert await count(conn, "postings") == 1

    run(go())


def test_a_message_cannot_pay_what_was_not_approved(opened: Opener) -> None:
    async def go() -> None:
        async with opened() as conn:
            i = await take_in(conn, LARGE)
            for bad in (i, "INV-NONE"):
                with pytest.raises(CannotPost):
                    await post(conn, bad)
            assert await count(conn, "postings") == 0

    run(go())


def test_a_second_invoice_with_a_paid_number_goes_to_a_clerk(opened: Opener) -> None:
    """Matching should have caught it. If it ever does not, the posting key does."""

    async def go() -> None:
        async with opened() as conn:
            i = await take_in(conn, SMALL)
            await post(conn, i)
            await conn.execute(
                """INSERT INTO ap.invoices (invoice_id, supplier_id, number_key, net, first_seen,
                       status)
                   SELECT 'INV-X', supplier_id, number_key, net, first_seen, 'ready_to_post'
                   FROM ap.invoices"""
            )
            assert await post(conn, "INV-X") == "exception"
            assert await count(conn, "postings") == 1

    run(go())


@pytest.mark.parametrize(
    ("statement", "error"),
    [
        ("UPDATE ap.invoices SET status = 'ready_to_post'", psycopg.errors.CheckViolation),
        ("UPDATE ap.invoices SET status = 'posted'", psycopg.errors.CheckViolation),
        ("DELETE FROM ap.events", psycopg.errors.InsufficientPrivilege),
        ("UPDATE ap.events SET actor = 'x'", psycopg.errors.InsufficientPrivilege),
        ("DELETE FROM ap.postings", psycopg.errors.InsufficientPrivilege),
        (
            "INSERT INTO ap.approvers VALUES ('me', 'Me', 'cfo', '*')",
            psycopg.errors.InsufficientPrivilege,
        ),
        ("UPDATE erp.purchase_orders SET received_qty = 99", psycopg.errors.InsufficientPrivilege),
    ],
)
def test_the_database_refuses_even_if_our_code_is_wrong(
    opened: Opener, statement: Any, error: type[Exception]
) -> None:
    async def go() -> None:
        async with opened() as conn:
            await take_in(conn, LARGE)
            with pytest.raises(error):
                await conn.execute(statement)

    run(go())


# --- the queue --------------------------------------------------------------------------------


def test_a_crash_after_sending_repeats_the_message_but_not_the_payment(opened: Opener) -> None:
    queue = FakeQueue()

    class CrashesAfterSending(FakeQueue):
        async def send(self, invoice_ids: Sequence[str]) -> None:
            await queue.send(invoice_ids)
            raise ConnectionError

    async def go() -> None:
        async with opened() as conn:
            await take_in(conn, SMALL)
            with pytest.raises(ConnectionError):
                await send_waiting(conn, CrashesAfterSending())
            got = await one_pass(conn, queue, ANCHOR)
            assert got == {"sent": 1, "done": 2, "posted": 1, "already posted": 1}
            assert await count(conn, "postings") == 1

    run(go())


def test_what_can_never_work_goes_to_the_dead_letters_at_once(opened: Opener) -> None:
    queue = FakeQueue()
    queue.waiting = [("not json", 0), ('{"invoice_id": 7}', 0), (encode("INV-NONE"), 0)]

    async def go() -> None:
        async with opened() as conn:
            assert await one_pass(conn, queue, ANCHOR) == {"dead_lettered": 3}

    run(go())
    assert [why for _, why in queue.dead] == [
        "unreadable message", "unreadable message", "no such invoice",
    ]  # fmt: skip


# --- the approval API -------------------------------------------------------------------------


class FakeSignIn:
    async def authenticate(self, token: str) -> User:
        if not token.startswith("oid-"):
            raise AuthError(401, "Invalid token")
        return User(oid=token, token=token)


def test_the_api_takes_the_person_from_the_token_only(opened: Opener) -> None:
    async def go() -> None:
        async with opened() as conn:
            i = await take_in(conn, LARGE)
        transport = httpx.ASGITransport(create_app(FakeSignIn(), opened))
        async with httpx.AsyncClient(transport=transport, base_url="http://ap") as api:

            def me(oid: str) -> dict[str, str]:
                return {"Authorization": f"Bearer {oid}"}

            url = f"/approvals/{i}/approve"
            assert (await api.post(url)).status_code == 401
            assert (await api.post(url, headers=me("forged"))).status_code == 401
            assert (await api.get(url, headers=me("oid-leeds"))).status_code == 405  # not a link
            r = await api.post(f"{url}?oid=oid-leeds", headers=me("oid-bristol"))
            assert r.status_code == 403
            listed = (await api.get("/approvals", headers=me("oid-leeds"))).json()
            assert [x["invoice_id"] for x in listed] == [i]
            r = await api.post(url, headers=me("oid-leeds"))
            assert (r.status_code, r.json()["status"]) == (200, "ready_to_post")
            assert (await api.post(url, headers=me("oid-leeds"))).status_code == 403  # done already
            bad = await api.post(f"/approvals/{i}/reject", json={}, headers=me("oid-leeds"))
            assert bad.status_code == 422

    run(go())


class NoModel:
    """The model is down: checks still work, and notes fall back to the template."""

    async def complete(self, system: str, user: str, deployment: str | None = None) -> Any:
        raise ModelUnavailableError("down")

    async def parse(self, system: str, user: str, schema: Any, deployment: Any = None) -> Any:
        raise ModelUnavailableError("down")


MODELS = Models(NoModel(), "none")
PDF = b"%PDF-1.7 pretend"


def reads(truth: dict[str, Any], calls: list[bytes]) -> Any:
    async def read(pdf: bytes) -> ExtractedInvoice:
        calls.append(pdf)
        return as_read(truth)

    return read


async def ask(opened: Opener, parts: Parts | None, work: Any, **kw: Any) -> None:
    transport = httpx.ASGITransport(create_app(FakeSignIn(), opened, parts, **kw))
    head = {"Authorization": "Bearer oid-leeds"}
    async with httpx.AsyncClient(transport=transport, base_url="http://ap", headers=head) as api:
        await work(api)


def test_an_uploaded_invoice_is_read_once_checked_and_sent_for_payment(opened: Opener) -> None:
    queue, calls = FakeQueue(), list[bytes]()

    async def work(api: httpx.AsyncClient) -> None:
        first = (await api.post("/invoices", content=PDF)).json()
        assert first["status"] == "ready_to_post"
        assert [m for m, _ in queue.waiting] == [encode(first["invoice_id"])]
        again = (await api.post("/invoices", content=PDF)).json()
        assert again["invoice_id"] == first["invoice_id"]
        assert len(calls) == 1 and len(queue.waiting) == 1  # not read, or paid for, twice
        async with opened() as conn:
            assert (await one_pass(conn, queue, ANCHOR))["posted"] == 1
        got = (await api.get(f"/invoices/{first['invoice_id']}")).json()
        assert got["status"] == "posted" and got["extracted"]["invoice_number"]
        assert {e["who"] for e in got["events"]} == {"system"}
        assert [i["invoice_id"] for i in (await api.get("/invoices?status=posted")).json()] == [
            first["invoice_id"]
        ]
        assert (await api.get("/invoices?status=on_hold")).json() == []
        assert (await api.get("/invoices/INV-NONE")).status_code == 404

    run(ask(opened, Parts(reads(pick(None, False), calls), MODELS, queue), work))


def test_an_invoice_with_a_problem_gets_a_note_even_when_the_model_is_down(opened: Opener) -> None:
    truth = pick(None, False)
    wrong = truth | {"net": str(D(truth["net"]) + 100)}  # no longer adds up

    async def work(api: httpx.AsyncClient) -> None:
        got = (await api.post("/invoices", content=PDF)).json()
        assert got["status"] == "exception" and got["note"]["what_to_do"]
        assert not got["can_decide"]

    run(ask(opened, Parts(reads(wrong, []), MODELS, FakeQueue()), work))


def test_uploads_are_refused_before_they_cost_anything(opened: Opener) -> None:
    calls: list[bytes] = []

    async def work(api: httpx.AsyncClient) -> None:
        assert (await api.post("/invoices", content=b"hello")).status_code == 415
        assert (await api.post("/invoices", content=b"%PDF-" + b"x" * MAX_BYTES)).status_code == 413
        nobody = {"Authorization": "Bearer forged"}
        assert (await api.post("/invoices", content=PDF, headers=nobody)).status_code == 401
        assert (await api.get("/invoices", headers=nobody)).status_code == 401
        assert calls == []
        assert (await api.post("/invoices", content=PDF)).status_code == 200
        assert (await api.post("/invoices", content=PDF + b"2")).status_code == 429
        assert len(calls) == 1

    parts = Parts(reads(pick(None, False), calls), MODELS, FakeQueue())
    run(ask(opened, parts, work, uploads_per_hour=1))


def test_an_approval_survives_a_queue_that_is_down(opened: Opener) -> None:
    class Down(FakeQueue):
        async def send(self, invoice_ids: Sequence[str]) -> None:
            raise ConnectionError

    async def work(api: httpx.AsyncClient) -> None:
        async with opened() as conn:
            i = await take_in(conn, LARGE)
        got = (await api.get(f"/invoices/{i}")).json()
        assert got["can_decide"]
        assert (await api.post(f"/approvals/{i}/approve")).status_code == 200
        async with opened() as conn:
            assert (await one_pass(conn, FakeQueue(), ANCHOR))["posted"] == 1  # from the outbox

    run(ask(opened, Parts(reads(LARGE, []), MODELS, Down()), work))


def test_a_held_invoice_is_checked_again_by_the_worker(opened: Opener, clean: str) -> None:
    truth = pick("not_received", False)
    pos = [x["true_po_id"] for x in truth["lines"]]

    async def go() -> None:
        async with opened() as conn:
            i = await take_in(conn, truth)
            assert await status(conn, i) == "on_hold"
            assert "released" not in await one_pass(conn, FakeQueue(), ANCHOR, MODELS)
            assert await status(conn, i) == "on_hold"
            with psycopg.connect(clean) as admin:  # the delivery is booked in
                old = admin.execute(
                    "SELECT po_id, received_qty FROM erp.purchase_orders WHERE po_id = ANY(%s)",
                    (pos,),
                ).fetchall()
                admin.execute(
                    "UPDATE erp.purchase_orders SET received_qty = qty WHERE po_id = ANY(%s)",
                    (pos,),
                )
            try:
                done = await one_pass(conn, FakeQueue(), ANCHOR, MODELS)
            finally:
                with psycopg.connect(clean) as admin:
                    admin.cursor().executemany(
                        "UPDATE erp.purchase_orders SET received_qty = %s WHERE po_id = %s",
                        [(q, p) for p, q in old],
                    )
            assert done["released"] == 1 and done["posted"] == 1

    run(go())


# --- all of it --------------------------------------------------------------------------------


def test_a_hundred_invoices_from_arrival_to_payment(opened: Opener) -> None:
    queue = FakeQueue()

    async def go() -> None:
        async with opened() as conn:
            for t in TRUTHS:
                await take_in(conn, t)
            assert (await one_pass(conn, queue, ANCHOR))["posted"] == 62
            waiting = await rows(
                conn, "SELECT * FROM ap.invoices WHERE status = 'awaiting_approval'"
            )
            assert len(waiting) == 10
            for w in waiting:
                oid = {"financial_controller": "oid-ruth", "cfo": "oid-cfo"}.get(w["approver_role"])
                if oid is None:
                    await escalate(conn, ANCHOR + timedelta(days=30))
                    oid = "oid-ruth"
                await decide(conn, w["invoice_id"], oid, True)
            assert (await one_pass(conn, queue, ANCHOR))["posted"] == 10
            assert await one_pass(conn, queue, ANCHOR) == {}
            assert await count(conn, "postings") == 72
            erp = PgErp(conn)
            for r in await rows(
                conn,
                """SELECT po_id, sum(qty) AS qty FROM ap.billed JOIN ap.postings USING (invoice_id)
                   GROUP BY po_id""",
            ):
                po = await erp.po(r["po_id"])
                assert po and po.received_qty is not None and r["qty"] <= po.received_qty

    run(go())
    assert queue.dead == []
