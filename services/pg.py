"""Sign in to Postgres with an Entra token. No passwords."""

from __future__ import annotations

from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from typing import Any

import psycopg
from azure.core.credentials_async import AsyncTokenCredential
from psycopg import sql

Conn = psycopg.AsyncConnection[Any]
PG_SCOPE = "https://ossrdbms-aad.database.windows.net/.default"


@asynccontextmanager
async def connect_as(
    role: str, host: str, dbname: str, user: str, credential: AsyncTokenCredential
) -> AsyncIterator[Conn]:
    """A connection that has only what `role` may do, whoever signed in."""
    token = (await credential.get_token(PG_SCOPE)).token
    async with await psycopg.AsyncConnection.connect(
        host=host, dbname=dbname, user=user, password=token, sslmode="require",
        connect_timeout=10, options="-c statement_timeout=10000", autocommit=True,
    ) as conn:  # fmt: skip
        # autocommit: each `async with conn.transaction()` is then a whole transaction by itself.
        await conn.execute(sql.SQL("SET ROLE {}").format(sql.Identifier(role)))
        yield conn
