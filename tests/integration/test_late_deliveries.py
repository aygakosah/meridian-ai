"""The late-delivery service against a real Postgres: what may be promised, by whom, and once."""

import asyncio
from collections.abc import Awaitable, Callable
from contextlib import asynccontextmanager
from datetime import timedelta
from typing import Any

import httpx
import psycopg
import pytest

from services.ap.rules import add_working_days
from services.disruption.app import create_app
from services.disruption.desk import Case, Desk, day
from services.disruption.store import template_message
from services.knowledge.auth import AuthError, User
from tests.integration.conftest import ANCHOR, Opener, run

LATE = (ANCHOR + timedelta(days=21)).isoformat()  # well after every order is due


class FakeSignIn:
    async def authenticate(self, token: str) -> User:
        if not token.startswith("oid-"):
            raise AuthError(401, "Invalid token")
        return User(oid=token, token=token)


@pytest.fixture
def late(db_url: str) -> Opener:
    with psycopg.connect(db_url) as conn:
        conn.execute("TRUNCATE late.cases, late.notes, late.events")

    @asynccontextmanager
    async def open_conn() -> Any:
        async with await psycopg.AsyncConnection.connect(db_url, autocommit=True) as conn:
            await conn.execute("SET ROLE late_service")
            yield conn

    return open_conn


async def model_down(desk: Desk, notes: dict[str, list[str]]) -> str:
    return "ChatClientException: down"


Work = Callable[[httpx.AsyncClient], Awaitable[None]]


def with_api(opened: Opener, work: Work, write: Any = model_down, **kw: Any) -> None:
    async def go() -> None:
        kw.setdefault("today", lambda: ANCHOR)
        app = create_app(FakeSignIn(), opened, write, **kw)
        head = {"Authorization": "Bearer oid-sam"}
        async with httpx.AsyncClient(
            transport=httpx.ASGITransport(app), base_url="http://late", headers=head
        ) as api:
            await work(api)

    run(go())


async def new_plan(api: httpx.AsyncClient, po: str = "PO-600001") -> dict[str, Any]:
    r = await api.post("/plans", json={"po_id": po, "new_date": LATE})
    assert r.status_code == 200, r.text
    return dict(r.json())


def test_the_list_shows_what_customers_are_waiting_for(late: Opener) -> None:
    async def work(api: httpx.AsyncClient) -> None:
        found = {d["po_id"]: d for d in (await api.get("/deliveries")).json()}
        big = [d for d in found.values() if d["po_id"].startswith("PO-6")]
        assert len(big) == 6
        assert all(d["orders"] >= 3 and d["key_accounts"] >= 1 for d in big)
        nobody = {"Authorization": "Bearer forged"}
        for path in ("/deliveries", "/notes", "/plans/1"):
            assert (await api.get(path, headers=nobody)).status_code == 401

    with_api(late, work)


def test_a_plan_follows_the_rules_even_when_the_model_is_down(late: Opener) -> None:
    async def work(api: httpx.AsyncClient) -> None:
        p = await new_plan(api)
        assert p["status"] == "draft" and p["brief_by"] == "template"
        moved = [o for o in p["orders"] if o["option"] == "transfer"]
        assert 0 < sum(o["qty"] for o in moved) == p["moved_qty"] <= p["spare_stock"]
        assert all(o["message"] is None and o["new_date"] == o["promised"] for o in moved)
        told = [o for o in p["orders"] if o["new_date"] != o["promised"]]
        assert told and all(o["written_by"] == "template" for o in told)
        assert not [o for o in p["orders"] if o["option"] == "express" and not o["key_account"]]
        assert (await api.post(f"/plans/{p['case_id']}/approve", json={})).json()[
            "status"
        ] == "approved"  # the templates pass our own checks

    with_api(late, work)


def test_a_person_can_reword_a_message_but_not_break_it(late: Opener) -> None:
    async def work(api: httpx.AsyncClient) -> None:
        p = await new_plan(api)
        url = f"/plans/{p['case_id']}/approve"
        o = next(o for o in p["orders"] if o["message"])
        other = next(x for x in p["orders"] if x["customer"] != o["customer"])
        for bad in (
            f"{o['order_id']} will arrive on 25 December.",  # a wrong date, in any month
            f"{o['message']} We are helping {other['customer']} first.",
            f"{o['message']} Have a 10% discount.",
        ):
            r = await api.post(url, json={"messages": {o["order_id"]: bad}})
            assert r.status_code == 422 and o["order_id"] in r.json()["detail"], r.text
        assert (await api.post(url, json={"messages": {"SO-1": "Hello"}})).status_code == 422
        good = o["message"] + " Thank you for your patience."
        done = (await api.post(url, json={"messages": {o["order_id"]: good}})).json()
        assert done["status"] == "approved"
        now = next(x for x in done["orders"] if x["order_id"] == o["order_id"])
        assert (now["message"], now["written_by"]) == (good, "person")
        actions = [e["action"] for e in done["events"]]
        assert actions == ["drafted", *["refused"] * 4, "approved"]
        assert (await api.post(url, json={})).status_code == 409  # decided already
        again = await api.post("/plans", json={"po_id": p["po_id"], "new_date": LATE})
        assert again.status_code == 409

    with_api(late, work)


def test_two_plans_cannot_promise_the_same_stock(late: Opener, db_url: str) -> None:
    """A second delivery of the same product, to the same site: one pile of spare stock."""
    with psycopg.connect(db_url) as admin:
        admin.execute(
            """INSERT INTO erp.purchase_orders SELECT 'PO-699999', supplier_id, site_id, sku, qty,
                   expected_date, received_date, received_qty, raised_by
               FROM erp.purchase_orders WHERE po_id = 'PO-600001'"""
        )
        admin.execute(
            """INSERT INTO erp.orders SELECT 'SO-7' || right(order_id, 5), customer_id, site_id,
                   order_date, promised_date, status
               FROM erp.orders JOIN erp.order_lines USING (order_id) WHERE po_id = 'PO-600001'"""
        )
        admin.execute(
            """INSERT INTO erp.order_lines SELECT 'SO-7' || right(order_id, 5), line_no, sku, qty,
                   'PO-699999' FROM erp.order_lines WHERE po_id = 'PO-600001'"""
        )

    async def work(api: httpx.AsyncClient) -> None:
        a, b = await new_plan(api), await new_plan(api, "PO-699999")
        assert a["moved_qty"] > 0 and b["moved_qty"] > 0  # both drafts count on it
        got = await asyncio.gather(
            *(api.post(f"/plans/{p['case_id']}/approve", json={}) for p in (a, b))
        )
        assert sorted(r.status_code for r in got) == [200, 409]
        loser = b if got[0].status_code == 200 else a
        redone = await new_plan(api, loser["po_id"])
        assert redone["spare_stock"] == a["spare_stock"] - a["moved_qty"]

    try:
        with_api(late, work)
    finally:
        with psycopg.connect(db_url) as admin:
            admin.execute("DELETE FROM erp.order_lines WHERE po_id = 'PO-699999'")
            admin.execute("DELETE FROM erp.orders WHERE order_id LIKE 'SO-7%'")
            admin.execute("DELETE FROM erp.purchase_orders WHERE po_id = 'PO-699999'")


def test_an_old_draft_is_refused_when_the_facts_have_moved(late: Opener) -> None:
    now = [ANCHOR]

    async def work(api: httpx.AsyncClient) -> None:
        p = await new_plan(api)
        now[0] = add_working_days(ANCHOR, 1)  # express now arrives a day later than we wrote
        r = await api.post(f"/plans/{p['case_id']}/approve", json={})
        assert r.status_code == 409 and "Make a new plan" in r.json()["detail"]
        newer = await new_plan(api)
        assert (await api.get(f"/plans/{p['case_id']}")).json()["status"] == "dismissed"
        r = await api.post(f"/plans/{newer['case_id']}/dismiss", json={"reason": "it arrived"})
        assert r.json()["status"] == "dismissed"

    with_api(late, work, today=lambda: now[0])


@pytest.mark.parametrize(
    ("po", "days", "status"),
    [("PO-999999", 21, 404), ("PO-600002", 0, 422), ("PO-600002", 91, 422), ("PO-600002", 1, 409),
     ("DROP TABLE", 21, 422)],
)  # fmt: skip
def test_what_cannot_be_planned(late: Opener, po: str, days: int, status: int) -> None:
    async def work(api: httpx.AsyncClient) -> None:
        body = {"po_id": po, "new_date": (ANCHOR + timedelta(days=days)).isoformat()}
        assert (await api.post("/plans", json=body)).status_code == status

    with_api(late, work)


def test_plans_are_limited_per_person(late: Opener) -> None:
    async def work(api: httpx.AsyncClient) -> None:
        await new_plan(api)
        r = await api.post("/plans", json={"po_id": "PO-600002", "new_date": LATE})
        assert r.status_code == 429

    with_api(late, work, plans_per_hour=1)


def test_only_approved_notes_reach_the_model_and_can_be_forgotten(late: Opener) -> None:
    seen: list[dict[str, list[str]]] = []

    async def write(desk: Desk, notes: dict[str, list[str]]) -> str:
        seen.append(notes)
        return ""

    async def work(api: httpx.AsyncClient) -> None:
        o = (await new_plan(api))["orders"][0]
        note = {"customer": o["customer"], "text": "Prefers a phone call"}
        i = (await api.post("/notes", json=note)).json()["note_id"]
        await new_plan(api)
        assert seen[-1] == {}
        assert (await api.post(f"/notes/{i}/approve")).status_code == 200
        assert (await api.post(f"/notes/{i}/approve")).status_code == 404
        await new_plan(api)
        assert seen[-1] == {o["order_id"]: ["Prefers a phone call"]}
        gone = await api.delete("/notes", params={"customer": o["customer"]})
        assert gone.json() == {"deleted": 1}
        await new_plan(api)
        assert seen[-1] == {}
        assert (await api.post("/notes", json=note | {"customer": "Nobody"})).status_code == 404

    with_api(late, work, write)


@pytest.mark.parametrize(
    "sql",
    ["UPDATE late.events SET actor = 'x'", "DELETE FROM late.events", "DELETE FROM late.cases",
     "SELECT * FROM erp.orders", "UPDATE late.cases SET status = 'approved'"],
)  # fmt: skip
def test_the_service_cannot_rewrite_history_or_approve_by_itself(late: Opener, sql: Any) -> None:
    async def work(api: httpx.AsyncClient) -> None:
        await new_plan(api)
        async with late() as conn:
            with pytest.raises(
                (psycopg.errors.InsufficientPrivilege, psycopg.errors.CheckViolation)
            ):
                await conn.execute(sql)

    with_api(late, work)


def test_a_template_message_passes_the_checks_in_every_month() -> None:
    from services.disruption.desk import message_problems

    base = Case.model_validate_json(open("evals/golden/disruption.v1.jsonl").readline())
    for month in range(1, 13):
        o = base.orders[0].model_copy(update={"promised": ANCHOR.replace(month=month, day=3)})
        new = ANCHOR.replace(month=month, day=9)
        case = base.model_copy(update={"orders": [o]})
        assert message_problems(case, o, new, template_message(o, new)) == []
        wrong = template_message(o, new) + f" Or on {day(new + timedelta(days=1))}."
        assert message_problems(case, o, new, wrong)
