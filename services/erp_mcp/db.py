"""Read-only access to the ERP. Three layers of protection, so one mistake is not enough:

1. Login: Entra token as the password (no database password exists).
2. Session: read-only transactions and a statement timeout, set when the connection opens.
3. Role: SET ROLE erp_reader, so queries can only read the reporting views, even when the
   login (e.g. you, the admin, running locally) could do more.
"""

import time
from collections.abc import Mapping, Sequence
from typing import Any, Protocol

import psycopg
from azure.core.credentials_async import AsyncTokenCredential
from psycopg import sql
from psycopg.rows import dict_row

from services.erp_mcp.settings import ErpSettings

PG_SCOPE = "https://ossrdbms-aad.database.windows.net/.default"

Query = str | sql.SQL | sql.Composed


Statement = tuple[Query, Mapping[str, Any] | None]  # None: no placeholders at all


class Db(Protocol):
    async def fetch_many(self, statements: Sequence[Statement]) -> list[list[dict[str, Any]]]:
        """Run the statements in order on ONE connection; one result list per statement."""
        ...


class ErpDb:
    """One short-lived connection per tool call. Simple and fine at pilot volume; a pool comes
    later if latency says so. The Entra token is cached until 5 minutes before it expires."""

    def __init__(self, settings: ErpSettings, credential: AsyncTokenCredential) -> None:
        self._s = settings
        self._credential = credential
        self._token: str | None = None
        self._expires_on = 0.0

    async def _password(self) -> str:
        if self._token is None or time.time() > self._expires_on - 300:
            tok = await self._credential.get_token(PG_SCOPE)
            self._token, self._expires_on = tok.token, float(tok.expires_on)
        return self._token

    async def fetch_many(self, statements: Sequence[Statement]) -> list[list[dict[str, Any]]]:
        token = await self._password()
        options = (
            f"-c statement_timeout={self._s.statement_timeout_ms} "
            "-c default_transaction_read_only=on"
        )
        async with await psycopg.AsyncConnection.connect(
            host=self._s.db_host,
            dbname=self._s.db_name,
            user=self._s.db_user,
            password=token,
            sslmode="require",
            connect_timeout=10,
            options=options,
            row_factory=dict_row,
        ) as conn:
            await conn.execute(sql.SQL("SET ROLE {}").format(sql.Identifier(self._s.db_role)))
            results = []
            for query, params in statements:
                cur = await conn.execute(query, params)
                results.append(await cur.fetchall())
            return results
