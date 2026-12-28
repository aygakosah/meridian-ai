"""The invoice API: upload a PDF, see where every invoice is, approve or reject.

Who you are comes only from the signed Entra token. The request says which invoice, never who is
asking, and no link approves anything by being opened (Ruth's rule: never an email reply).

Everyone assigned to this app may upload and look. Who may APPROVE is a table (ap.approvers),
checked for each invoice.
"""

# No `from __future__ import annotations` here: FastAPI could not see the types made inside
# create_app if annotations were turned into strings.
import asyncio
import hashlib
import logging
from collections.abc import AsyncIterator, Awaitable, Callable
from contextlib import AbstractAsyncContextManager, asynccontextmanager
from dataclasses import dataclass
from datetime import date, datetime
from decimal import Decimal
from typing import Annotated, Any

import psycopg
from azure.ai.documentintelligence.aio import DocumentIntelligenceClient
from azure.core.exceptions import AzureError, HttpResponseError
from azure.identity.aio import DefaultAzureCredential
from fastapi import Depends, FastAPI, Header, HTTPException, Request
from fastapi.responses import JSONResponse
from opentelemetry.instrumentation.fastapi import FastAPIInstrumentor
from pydantic import BaseModel, Field

from services import telemetry
from services.ap.db import ApSettings, connect, open_llm
from services.ap.extract import ExtractedInvoice, analyse, from_result
from services.ap.note import Note
from services.ap.pipeline import Models, check
from services.ap.queue import Queue, ServiceBusQueue, send_waiting
from services.ap.store import Conn, row, rows
from services.ap.workflow import Refused, decide, waiting_for, why_not
from services.knowledge.auth import (
    Authenticator,
    AuthError,
    EntraTokenValidator,
    User,
    bearer_token,
)
from services.limits import HourlyLimit

logger = logging.getLogger("ap.app")

MAX_BYTES = 4 * 1024 * 1024
Read = Callable[[bytes], Awaitable[ExtractedInvoice]]


class Waiting(BaseModel):
    invoice_id: str
    invoice_number: str
    supplier_id: str
    net: Decimal
    due_date: date | None
    approval_due: date
    raised_by: list[str]


class Listed(BaseModel):
    invoice_id: str
    invoice_number: str | None
    supplier_name: str | None
    net: Decimal | None
    status: str
    first_seen: date
    due_date: date | None


class Event(BaseModel):
    at: datetime
    who: str
    action: str
    from_status: str | None
    to_status: str | None
    detail: str


class Detail(Listed):
    approver_role: str | None
    approval_due: date | None
    recheck_until: date | None
    raised_by: list[str]
    extracted: ExtractedInvoice | None  # what was read, with a confidence for each field
    note: Note | None  # for the clerk, when a person must sort something out
    events: list[Event]
    can_decide: bool
    why_not: str | None


class Reject(BaseModel):
    reason: str = Field(min_length=1, max_length=500)


class Result(BaseModel):
    invoice_id: str
    status: str


@dataclass
class Parts:
    """What an upload needs. Without them the app can still list and approve."""

    read: Read
    models: Models
    queue: Queue


async def pdf_from(request: Request) -> bytes:
    body = bytearray()
    async for chunk in request.stream():  # stop early: never hold a huge upload in memory
        body += chunk
        if len(body) > MAX_BYTES:
            raise HTTPException(413, "The PDF is too large (4 MB at most)")
    if not body.startswith(b"%PDF-"):
        raise HTTPException(415, "Send one PDF file")
    return bytes(body)


async def detail_of(c: Conn, invoice_id: str, oid: str) -> Detail:
    inv = await row(c, "SELECT * FROM ap.invoices WHERE invoice_id = %s", invoice_id)
    if inv is None:
        raise HTTPException(404, "There is no such invoice")
    events = await rows(
        c,
        """SELECT at, action, from_status, to_status, detail,
                  coalesce((SELECT min(erp_name) FROM ap.approvers a WHERE a.oid = e.actor),
                           CASE actor WHEN 'system' THEN 'system' ELSE 'someone' END) AS who
           FROM ap.events e WHERE invoice_id = %s ORDER BY id""",
        invoice_id,
    )
    reason = await why_not(c, inv, oid)
    read = inv["extracted"] or {}
    return Detail.model_validate(
        inv
        | {
            "supplier_name": read.get("supplier_name"),
            "events": events,
            "can_decide": reason is None,
            "why_not": reason,
        }
    )


def create_app(
    authenticator: Authenticator | None = None,
    open_conn: Callable[[], AbstractAsyncContextManager[Conn]] | None = None,
    parts: Parts | None = None,
    uploads_per_hour: int = 20,
) -> FastAPI:
    """Tests pass fakes. Production passes nothing and reads AP_ environment variables."""

    @asynccontextmanager
    async def lifespan(app: FastAPI) -> AsyncIterator[None]:
        if open_conn is not None:
            yield
            return
        logging.basicConfig(level=logging.INFO, format="%(levelname)s %(name)s %(message)s")
        logging.getLogger("azure").setLevel(logging.WARNING)
        s = ApSettings()  # type: ignore[call-arg]  # from AP_ environment variables
        app.state.limit = HourlyLimit(s.uploads_per_hour)
        if s.auth_tenant_id and s.auth_client_id:
            app.state.authenticator = EntraTokenValidator(
                s.auth_tenant_id, s.auth_client_id, s.auth_scope
            )
        async with (
            DefaultAzureCredential() as credential,
            DocumentIntelligenceClient(s.azure_endpoint, credential) as reader,
        ):

            async def read(pdf: bytes) -> ExtractedInvoice:
                return from_result(await analyse(reader, pdf))

            llm = open_llm(s)
            queue = ServiceBusQueue(s.servicebus, s.queue, credential)
            app.state.open_conn = lambda: connect(s, credential)
            app.state.parts = Parts(read, Models(llm, s.deployment), queue)
            try:
                yield
            finally:
                await queue.close()
                await llm.close()

    app = FastAPI(title="Meridian invoices", lifespan=lifespan)
    app.state.authenticator, app.state.open_conn = authenticator, open_conn
    app.state.parts, app.state.limit = parts, HourlyLimit(uploads_per_hour)
    sending = asyncio.Lock()  # one Service Bus sender, one message batch at a time
    if telemetry.setup("ap-api"):
        FastAPIInstrumentor.instrument_app(app, excluded_urls="health")

    @app.exception_handler(psycopg.OperationalError)
    async def no_database(request: Request, err: psycopg.OperationalError) -> JSONResponse:
        logger.error("database unavailable: %s", type(err).__name__)
        return JSONResponse({"detail": "The invoice database is not available"}, 503)

    async def user(authorization: Annotated[str | None, Header()] = None) -> User:
        checker: Authenticator | None = app.state.authenticator
        if checker is None:
            raise HTTPException(503, "Sign-in is not configured")
        try:
            return await checker.authenticate(bearer_token(authorization))
        except AuthError as err:
            raise HTTPException(err.status, err.detail) from err

    SignedIn = Annotated[User, Depends(user)]

    # `who` comes first, so nobody opens a database connection without signing in.
    async def conn(who: SignedIn) -> AsyncIterator[Conn]:
        async with app.state.open_conn() as c:
            yield c

    Db = Annotated[Conn, Depends(conn)]

    async def send(c: Conn) -> None:
        """Put approved invoices on the queue now. If that fails nothing is lost: they stay in the
        outbox and the worker's next pass sends them."""
        p: Parts | None = app.state.parts
        if p is None:
            return
        try:
            async with sending:
                await send_waiting(c, p.queue)
        except Exception as err:
            logger.warning("left in the outbox: %s", type(err).__name__)

    async def decision(c: Conn, invoice_id: str, who: User, ok: bool, reason: str = "") -> Result:
        try:
            status = await decide(c, invoice_id, who.oid, ok, reason)
        except Refused as err:
            raise HTTPException(403, str(err)) from err
        await send(c)
        return Result(invoice_id=invoice_id, status=status)

    @app.get("/health")
    def health() -> dict[str, str]:
        return {"status": "ok"}

    @app.post("/invoices")
    async def upload(request: Request, who: SignedIn, c: Db) -> Detail:
        """Read, check and save one invoice. The body is the PDF itself."""
        p: Parts | None = app.state.parts
        if p is None:
            raise HTTPException(503, "Uploads are not configured")
        pdf = await pdf_from(request)
        # The id comes from the file, so sending the same file twice is the same invoice.
        invoice_id = f"INV-{hashlib.sha256(pdf).hexdigest()[:16]}"
        if await row(c, "SELECT 1 AS x FROM ap.invoices WHERE invoice_id = %s", invoice_id):
            return await detail_of(c, invoice_id, who.oid)
        if not app.state.limit.allow(who.oid):
            raise HTTPException(429, "You have reached the hourly upload limit")
        with telemetry.task("supplier_invoice") as t:
            try:
                inv = await p.read(pdf)
            except HttpResponseError as err:
                if err.status_code == 400:
                    raise HTTPException(422, "That PDF could not be read") from err
                raise HTTPException(503, "The invoice reader is busy, try again shortly") from err
            except AzureError as err:
                raise HTTPException(503, "The invoice reader is busy, try again shortly") from err
            d, _ = await check(c, invoice_id, inv, date.today(), p.models)
            t.outcome = d.outcome.value if d else "moved on"
        await send(c)
        return await detail_of(c, invoice_id, who.oid)

    @app.get("/invoices")
    async def invoices(who: SignedIn, c: Db, status: str | None = None) -> list[Listed]:
        found = await rows(
            c,
            """SELECT *, extracted->>'supplier_name' AS supplier_name FROM ap.invoices
               WHERE %s::text IS NULL OR status = %s ORDER BY seq DESC LIMIT 200""",
            status, status,
        )  # fmt: skip
        return [Listed.model_validate(i) for i in found]

    @app.get("/invoices/{invoice_id}")
    async def invoice(invoice_id: str, who: SignedIn, c: Db) -> Detail:
        return await detail_of(c, invoice_id, who.oid)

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


app = create_app()
