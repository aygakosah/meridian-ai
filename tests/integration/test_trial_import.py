"""Importing a company's orders against a real Postgres: loaded whole, and never near Meridian's."""

import asyncio
from collections.abc import Awaitable, Callable
from contextlib import asynccontextmanager
from datetime import date, timedelta
from typing import Any

import httpx
import psycopg
import pytest
from psycopg import errors

from data.trial.setup import prepare
from services.disruption.app import create_app
from tests.integration.conftest import run
from tests.integration.test_late_deliveries import FakeSignIn, model_down

TODAY = date(2026, 12, 28)
OWN = {"X-Workspace": "trial"}
FILE = """Order,Customer,Product,Qty,Value,Promised,Site,Key account,PO,Supplier,ETA
1001,Bosch Services,Bosch drill,10,900,04/01/2027,Hull,yes,77/A,Bosch,30/12/2026
1002,Hill & Co,Bosch drill,20,1800.50,05/01/2027,Hull,no,77/A,Bosch,30/12/2026
1003,Vale Homes,Bosch drill,5,450,05/01/2027,Hull,no,77/A,Bosch,30/12/2026
1004,Vale Homes,Tape,five,45,05/01/2027,Hull,no,,,
1005,Hill & Co,Tape,5,45,05/01/2027,York,no,,,
"""
STOCK = "Product,Site,Spare\nBOSCH DRILL,Leeds,12\n"


@pytest.fixture(scope="session")
def trial_url(db_url: str) -> str:
    url = db_url.rsplit("/", 1)[0] + "/trial"
    with psycopg.connect(db_url, autocommit=True) as conn:
        conn.execute("DROP DATABASE IF EXISTS trial")
        conn.execute("CREATE DATABASE trial")
    with psycopg.connect(url) as conn:
        prepare(conn)
    return url


Work = Callable[[httpx.AsyncClient], Awaitable[None]]


@pytest.fixture
def api(db_url: str, trial_url: str) -> Callable[[Work], None]:
    @asynccontextmanager
    async def opened(url: str, role: str) -> Any:
        async with await psycopg.AsyncConnection.connect(url, autocommit=True) as conn:
            await conn.execute(f"SET ROLE {role}")
            yield conn

    def go(work: Work) -> None:
        async def inner() -> None:
            app = create_app(
                FakeSignIn(), lambda: opened(db_url, "late_service"), model_down,
                today=lambda: TODAY, open_trial=lambda role: opened(trial_url, role),
            )  # fmt: skip
            async with httpx.AsyncClient(
                transport=httpx.ASGITransport(app), base_url="http://late",
                headers={"Authorization": "Bearer oid-sam"},
            ) as client:  # fmt: skip
                assert (await client.delete("/trial")).status_code == 200
                await work(client)

        run(inner())

    return go


def test_from_a_spreadsheet_to_an_approved_plan(api: Callable[[Work], None]) -> None:
    async def work(c: httpx.AsyncClient) -> None:
        seen = (await c.post("/trial/orders/check", content=FILE)).json()
        assert (seen["ready"], seen["left_out"], seen["waiting"]) == (4, 1, 1)
        assert seen["problems"] == [
            {"row": 5, "column": "Qty", "value": "five",
             "what": "Not a number we can read, such as 1,250.00."}
        ]  # fmt: skip
        assert (await c.get("/trial")).json()["orders"] == 0  # checking saves nothing

        assert (await c.post("/trial/orders", content=FILE)).json()["orders"] == 4
        assert (await c.post("/trial/stock", content=STOCK)).json()["stock"] == 1
        [d] = (await c.get("/deliveries", headers=OWN)).json()
        assert (d["po_id"], d["supplier_name"], d["orders"], d["key_accounts"], d["site_id"]) == (
            "77/A", "Bosch", 3, 1, "Hull",
        )  # fmt: skip

        reply = await c.post(
            "/plans", json={"po_id": "77/A", "new_date": "2027-01-20"}, headers=OWN
        )
        plan = reply.json()
        assert (plan["site"], plan["spare_site"], plan["spare_stock"]) == ("Hull", "Leeds", 12)
        # The key account gets the stock. 1800.50 rounds to an even number of pounds in Postgres.
        assert {o["order_id"]: o["option"] for o in plan["orders"]} == {
            "1001": "transfer", "1002": "wait", "1003": "wait",
        }  # fmt: skip
        # The product is a "Bosch drill" from supplier "Bosch". Naming the product is not a leak.
        said = {
            i: f"Order {i} for your Bosch drill will now arrive on 21 January."
            for i in ("1002", "1003")
        }
        leak = said | {"1002": said["1002"] + " Bosch let us down."}
        path = f"/plans/{plan['case_id']}/approve"
        refused = await c.post(path, json={"messages": leak}, headers=OWN)
        assert refused.status_code == 422 and "private" in refused.json()["detail"]
        done = await c.post(path, json={"messages": said}, headers=OWN)
        assert done.status_code == 200, done.text

    api(work)


def test_the_two_sets_of_data_never_mix(api: Callable[[Work], None], trial_url: str) -> None:
    async def work(c: httpx.AsyncClient) -> None:
        before = (await c.get("/deliveries")).json()
        await c.post("/trial/orders", content=FILE)
        assert (await c.get("/deliveries")).json() == before and len(before) > 1
        assert len((await c.get("/deliveries", headers=OWN)).json()) == 1
        assert (await c.get("/deliveries", headers={"X-Workspace": "erp"})).status_code == 422
        # A new file replaces everything, plans included.
        await c.post("/plans", json={"po_id": "77/A", "new_date": "2027-01-20"}, headers=OWN)
        await c.post("/trial/orders", content=FILE.replace("77/A", "88"))
        [d] = (await c.get("/deliveries", headers=OWN)).json()
        assert (d["po_id"], d["case_id"]) == ("88", None)
        assert (await c.delete("/trial")).json() == {
            "orders": 0, "waiting": 0, "stock": 0, "loaded_at": None,
        }  # fmt: skip
        assert (await c.get("/deliveries", headers=OWN)).json() == []

    api(work)


def test_the_importer_can_do_nothing_in_the_meridian_database(db_url: str, trial_url: str) -> None:
    for query in ("SELECT 1 FROM erp.orders", "TRUNCATE late.cases", "TRUNCATE erp.stock CASCADE"):
        with psycopg.connect(db_url) as conn, pytest.raises(errors.InsufficientPrivilege):
            conn.execute("SET ROLE trial_importer")
            conn.execute(query)
    with psycopg.connect(trial_url) as conn, pytest.raises(errors.InsufficientPrivilege):
        conn.execute("SET ROLE trial_importer")
        conn.execute("DELETE FROM trial.imports")


def test_setup_refuses_any_other_database(db_url: str) -> None:
    with psycopg.connect(db_url) as conn, pytest.raises(SystemExit, match="refusing"):
        prepare(conn)


def test_a_large_file_loads_well_inside_the_time_limit(api: Callable[[Work], None]) -> None:
    due = (TODAY + timedelta(days=9)).strftime("%d/%m/%Y")
    head = FILE.splitlines()[0]
    rows = [
        f"{n // 2},Customer {n % 900},Product {n % 1500},3,30,{due},Site {n // 2 % 9},no,,,"
        for n in range(20_000)
    ]
    big = "\n".join([head.replace("Customer", "Customer", 1), *rows])
    # Two rows per order: give both the same customer.
    big = "\n".join(
        ",".join([p[0], f"Customer {int(p[0]) % 900}", *p[2:]]) if i else line
        for i, line in enumerate(big.split("\n"))
        for p in [line.split(",")]
    )

    async def work(c: httpx.AsyncClient) -> None:
        started = asyncio.get_running_loop().time()
        reply = await c.post("/trial/orders", content=big, timeout=60)
        assert reply.json()["orders"] == 10_000, reply.text
        assert asyncio.get_running_loop().time() - started < 10

    api(work)
