"""The approval API: see what is waiting for you, approve it or reject it.

Who you are comes only from the signed Entra token. The request says which invoice, never who is
asking, and no link approves anything by being opened (Ruth's rule: never an email reply).
"""

# No `from __future__ import annotations` here: FastAPI could not see the types made inside
# create_app if annotations were turned into strings.
from collections.abc import AsyncIterator, Callable
from contextlib import AbstractAsyncContextManager
from datetime import date
from decimal import Decimal
from typing import Annotated, Any

from fastapi import Depends, FastAPI, Header, HTTPException
from pydantic import BaseModel, Field

from services.ap.store import Conn
from services.ap.workflow import Refused, decide, waiting_for
from services.knowledge.auth import Authenticator, AuthError, User, bearer_token

SCOPE = "Invoices.Approve"


class Waiting(BaseModel):
    invoice_id: str
    invoice_number: str
    supplier_id: str
    net: Decimal
    due_date: date | None
    approval_due: date
    raised_by: list[str]


class Reject(BaseModel):
    reason: str = Field(min_length=1, max_length=500)


class Result(BaseModel):
    invoice_id: str
    status: str


def create_app(
    authenticator: Authenticator, open_conn: Callable[[], AbstractAsyncContextManager[Conn]]
) -> FastAPI:
    app = FastAPI(title="Meridian AP approvals")

    async def user(authorization: Annotated[str | None, Header()] = None) -> User:
        try:
            return await authenticator.authenticate(bearer_token(authorization))
        except AuthError as err:
            raise HTTPException(err.status, err.detail) from err

    async def conn() -> AsyncIterator[Conn]:
        async with open_conn() as c:
            yield c

    SignedIn = Annotated[User, Depends(user)]
    Db = Annotated[Conn, Depends(conn)]

    async def decision(c: Conn, invoice_id: str, who: User, ok: bool, reason: str = "") -> Result:
        try:
            status = await decide(c, invoice_id, who.oid, ok, reason)
        except Refused as err:
            raise HTTPException(403, str(err)) from err
        return Result(invoice_id=invoice_id, status=status)

    @app.get("/health")
    def health() -> dict[str, str]:
        return {"status": "ok"}

    @app.get("/approvals")
    async def approvals(who: SignedIn, c: Db) -> list[Waiting]:
        found: list[dict[str, Any]] = await waiting_for(c, who.oid)
        return [Waiting.model_validate(i) for i in found]

    @app.post("/approvals/{invoice_id}/approve")
    async def approve(invoice_id: str, who: SignedIn, c: Db) -> Result:
        return await decision(c, invoice_id, who, True)

    @app.post("/approvals/{invoice_id}/reject")
    async def reject(invoice_id: str, body: Reject, who: SignedIn, c: Db) -> Result:
        return await decision(c, invoice_id, who, False, body.reason)

    return app
