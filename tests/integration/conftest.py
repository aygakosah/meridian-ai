"""Tests against a real, throwaway Postgres: locks and constraints can't be checked with a fake.

    docker run -d --rm --name ap-test-db -e POSTGRES_PASSWORD=test -p 55432:5432 postgres:16-alpine
    AP_TEST_DB=postgresql://postgres:test@localhost:55432/postgres uv run pytest tests/integration

Without AP_TEST_DB they are skipped on a laptop, but fail in CI: a skipped safety test looks green.
"""

import asyncio
import os
from collections.abc import AsyncIterator, Awaitable, Callable, Iterator
from contextlib import asynccontextmanager
from datetime import date
from typing import Any

import psycopg
import pytest

from data.erp.load import load
from data.trial.setup import prepare
from services.ap.store import Conn

ANCHOR = date(2026, 12, 21)
APPROVERS = [
    ("oid-leeds", "L. Shaw", "site_manager", "LDS"),
    ("oid-leeds-deputy", "J. Patel", "site_manager", "LDS"),  # also a buyer
    ("oid-bristol", "B. Cole", "site_manager", "BRS"),
    ("oid-ruth", "R. Adeyemi", "financial_controller", "*"),
    ("oid-cfo", "C. Finch", "cfo", "*"),
]


@pytest.fixture(scope="session")
def db_url() -> str:
    url = os.environ.get("AP_TEST_DB")
    if not url:
        if os.environ.get("CI"):
            pytest.fail("AP_TEST_DB is not set in CI")
        pytest.skip("needs AP_TEST_DB (see tests/integration/conftest.py)")
    if "localhost" not in url and "127.0.0.1" not in url:
        pytest.fail("these tests delete data: AP_TEST_DB must be on this machine")
    with psycopg.connect(url) as conn:
        load(conn, ANCHOR)
    return url


@pytest.fixture(scope="session")
def trial_url(db_url: str) -> str:
    url = db_url.rsplit("/", 1)[0] + "/trial"
    with psycopg.connect(db_url, autocommit=True) as conn:
        conn.execute("DROP DATABASE IF EXISTS trial")
        conn.execute("CREATE DATABASE trial")
    with psycopg.connect(url) as conn:
        prepare(conn)
    return url


@pytest.fixture
def clean(db_url: str) -> Iterator[str]:
    with psycopg.connect(db_url) as conn:
        conn.execute(
            "TRUNCATE ap.invoices, ap.billed, ap.postings, ap.outbox, ap.events, ap.approvers"
        )
        conn.cursor().executemany("INSERT INTO ap.approvers VALUES (%s, %s, %s, %s)", APPROVERS)
    yield db_url


Opener = Callable[[], Any]


@pytest.fixture
def opened(clean: str) -> Opener:
    """Opens connections the way the service does: as ap_service, not as the admin."""

    @asynccontextmanager
    async def open_conn() -> AsyncIterator[Conn]:
        async with await psycopg.AsyncConnection.connect(clean, autocommit=True) as conn:
            await conn.execute("SET ROLE ap_service")
            yield conn

    return open_conn


def run[T](work: Awaitable[T]) -> T:
    async def go() -> T:
        return await work

    # psycopg's async mode can't use the default Windows event loop.
    with asyncio.Runner(loop_factory=asyncio.SelectorEventLoop) as runner:
        return runner.run(go())
