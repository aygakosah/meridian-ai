"""The late-delivery API: what is late, a drafted plan for it, and a person's decision.

Code shares out the stock by Tom's rules; one agent writes the words (ADR-005). Nothing is sent
to anyone: an approved plan is a record of what a coordinator agreed to.
"""

# No `from __future__ import annotations` here: see services/ap/app.py.
import logging
from collections.abc import AsyncIterator, Awaitable, Callable
from contextlib import AbstractAsyncContextManager, asynccontextmanager
from datetime import date, datetime
from typing import Annotated, Any, Literal

import psycopg
from agent_framework.openai import OpenAIChatCompletionClient
from azure.identity.aio import DefaultAzureCredential, get_bearer_token_provider
from fastapi import Depends, FastAPI, Header, HTTPException, Request
from fastapi.responses import JSONResponse
from opentelemetry.instrumentation.fastapi import FastAPIInstrumentor
from pydantic import BaseModel, Field
from pydantic_settings import BaseSettings, SettingsConfigDict

from services import telemetry
from services.ap.store import rows
from services.disruption import store
from services.disruption.desk import Case, Desk, Option, policy_plan
from services.disruption.store import Refused
from services.disruption.teams import limits, run_team
from services.knowledge.auth import Authenticator, EntraTokenValidator, User
from services.limits import HourlyLimit
from services.pg import Conn, connect_as
from services.trial.api import trial_routes
from services.web import allow_web, sign_in

logger = logging.getLogger("late.app")
MODEL_SCOPE = "https://cognitiveservices.azure.com/.default"
Write = Callable[[Desk, dict[str, list[str]]], Awaitable[str]]  # returns what went wrong, or ""

Workspace = Literal["demo", "trial"]


class LateSettings(BaseSettings):
    """From LATE_ environment variables."""

    model_config = SettingsConfigDict(env_prefix="LATE_")

    db_host: str
    db_user: str
    db_name: str = "erp"
    trial_db_name: str = "trial"  # a company's own imported orders (services/trial)
    azure_endpoint: str
    deployment: str = "gpt-4.1-mini"
    auth_tenant_id: str = ""
    auth_client_id: str = ""
    auth_scope: str = "Deliveries.Manage"
    plans_per_hour: int = 20  # for one person


class Delivery(BaseModel):
    po_id: str
    supplier_name: str
    product: str
    site_id: str
    expected_date: date
    orders: int
    key_accounts: int
    first_promised: date
    case_id: int | None
    plan_status: str | None


class NewPlan(BaseModel):
    po_id: str = Field(pattern=r"^[A-Za-z0-9][\w/.#-]{0,39}$")
    new_date: date


class PlannedOrder(BaseModel):
    order_id: str
    customer: str
    key_account: bool
    qty: int
    value_gbp: int
    promised: date
    option: Option
    new_date: date
    message: str | None  # None: it still arrives on time, so there is nothing to say
    written_by: str | None  # model, template or person


class Event(BaseModel):
    at: datetime
    who: str
    action: str
    detail: str


class Plan(BaseModel):
    case_id: int
    po_id: str
    status: str
    supplier: str
    product: str
    site: str
    spare_site: str
    spare_stock: int
    moved_qty: int
    delivery_date: date
    created_at: datetime
    brief: str
    brief_by: str
    orders: list[PlannedOrder]
    events: list[Event]


class Approve(BaseModel):
    messages: dict[str, Annotated[str, Field(min_length=1, max_length=1000)]] = {}


class Dismiss(BaseModel):
    reason: str = Field(min_length=1, max_length=500)


class NewNote(BaseModel):
    customer: str = Field(min_length=1, max_length=200)
    text: str = Field(min_length=1, max_length=200, pattern=r"\S")


class Note(BaseModel):
    note_id: int
    customer: str
    text: str
    expires: date
    approved: bool


async def plan_out(conn: Conn, case_id: int, oid: str) -> Plan:
    c = await store.get(conn, case_id)
    case = Case.model_validate(c["facts"])
    events = await rows(
        conn,
        """SELECT at, action, detail, CASE actor WHEN %s THEN 'you' ELSE 'someone' END AS who
           FROM late.events WHERE case_id = %s ORDER BY id""",
        oid, case_id,
    )  # fmt: skip
    return Plan(
        case_id=case_id, po_id=c["po_id"], status=c["status"], supplier=case.supplier,
        product=case.product, site=case.site, spare_site=case.other_site,
        spare_stock=case.spare_stock, moved_qty=c["moved_qty"], delivery_date=c["new_date"],
        created_at=c["created_at"], brief=c["brief"], brief_by=c["written_by"]["brief"],
        orders=[
            PlannedOrder(
                **o.model_dump(), option=c["plan"][o.order_id],
                new_date=case.new_date(o, c["plan"][o.order_id]),
                message=c["messages"].get(o.order_id), written_by=c["written_by"].get(o.order_id),
            )
            for o in case.orders
        ],
        events=[Event.model_validate(e) for e in events],
    )  # fmt: skip


def write_with_agent(s: LateSettings, credential: DefaultAzureCredential) -> Write:
    async def write(desk: Desk, notes: dict[str, list[str]]) -> str:
        client = OpenAIChatCompletionClient(
            model=s.deployment,
            base_url=s.azure_endpoint.rstrip("/") + "/openai/v1/",
            api_key=get_bearer_token_provider(credential, MODEL_SCOPE),
            function_invocation_configuration=limits(),
        )
        return (await run_team("code_first", desk, client, notes)).error

    return write


def create_app(
    authenticator: Authenticator | None = None,
    open_conn: Callable[[], AbstractAsyncContextManager[Conn]] | None = None,
    write: Write | None = None,
    plans_per_hour: int = 20,
    today: Callable[[], date] = date.today,
    open_trial: Callable[[str], AbstractAsyncContextManager[Conn]] | None = None,
) -> FastAPI:
    """Tests pass fakes. Production passes nothing and reads LATE_ environment variables."""

    @asynccontextmanager
    async def lifespan(app: FastAPI) -> AsyncIterator[None]:
        if open_conn is not None:
            yield
            return
        logging.basicConfig(level=logging.INFO, format="%(levelname)s %(name)s %(message)s")
        logging.getLogger("azure").setLevel(logging.WARNING)
        s = LateSettings()  # type: ignore[call-arg]  # from LATE_ environment variables
        app.state.limit = HourlyLimit(s.plans_per_hour)
        if s.auth_tenant_id and s.auth_client_id:
            app.state.authenticator = EntraTokenValidator(
                s.auth_tenant_id, s.auth_client_id, s.auth_scope
            )
        async with DefaultAzureCredential() as credential:
            app.state.open_conn = lambda: connect_as(
                "late_service", s.db_host, s.db_name, s.db_user, credential
            )
            app.state.open_trial = lambda role: connect_as(
                role, s.db_host, s.trial_db_name, s.db_user, credential
            )
            app.state.write = write_with_agent(s, credential)
            yield

    app = FastAPI(title="Meridian late deliveries", lifespan=lifespan)
    app.state.authenticator, app.state.open_conn = authenticator, open_conn
    app.state.write, app.state.limit = write, HourlyLimit(plans_per_hour)
    app.state.open_trial = open_trial
    allow_web(app)
    if telemetry.setup("late-deliveries"):
        FastAPIInstrumentor.instrument_app(app, excluded_urls="health")

    @app.exception_handler(psycopg.OperationalError)
    async def no_database(request: Request, err: psycopg.OperationalError) -> JSONResponse:
        logger.error("database unavailable: %s", type(err).__name__)
        return JSONResponse({"detail": "The ERP database is not available"}, 503)

    @app.exception_handler(Refused)
    async def refused(request: Request, err: Refused) -> JSONResponse:
        return JSONResponse({"detail": str(err)}, err.status)

    SignedIn = Annotated[User, Depends(sign_in(app))]

    # `who` comes first, so nobody opens a database connection without signing in.
    async def conn(
        who: SignedIn, x_workspace: Annotated[Workspace, Header()] = "demo"
    ) -> AsyncIterator[Conn]:
        """The Meridian data, or the company's own. They are separate databases, and a request
        only ever has a connection to one."""
        opened = (
            app.state.open_trial("late_service")
            if x_workspace == "trial"
            else app.state.open_conn()
        )
        async with opened as c:
            yield c

    Db = Annotated[Conn, Depends(conn)]

    @app.get("/health")
    def health() -> dict[str, str]:
        return {"status": "ok"}

    @app.get("/deliveries")
    async def deliveries(who: SignedIn, c: Db) -> list[Delivery]:
        """Not here yet, and customers are waiting."""
        return [Delivery.model_validate(d) for d in await store.deliveries(c, today())]

    @app.post("/plans")
    async def make_plan(body: NewPlan, who: SignedIn, c: Db) -> Plan:
        """Share out the spare stock and draft the words. Takes about ten seconds."""
        await store.check_free(c, body.po_id)
        case, sku, from_site = await store.build_case(c, body.po_id, body.new_date, today())
        if not app.state.limit.allow(who.oid):
            raise HTTPException(429, "You have reached the hourly limit for new plans")
        desk = Desk(case)
        error: str = await app.state.write(desk, await store.recall(c, case, today()))
        if error:
            logger.warning("the agent did not finish: %s", error.split(":")[0])
        desk.plan = policy_plan(case)  # whatever the agent did, code decides who gets the stock
        by = store.fill_gaps(desk)
        case_id = await store.save_draft(c, desk, by, body.new_date, sku, from_site, who.oid)
        return await plan_out(c, case_id, who.oid)

    @app.get("/plans/{case_id}")
    async def plan(case_id: int, who: SignedIn, c: Db) -> Plan:
        return await plan_out(c, case_id, who.oid)

    @app.post("/plans/{case_id}/approve")
    async def approve(case_id: int, body: Approve, who: SignedIn, c: Db) -> Plan:
        await store.approve(c, case_id, who.oid, body.messages, today())
        return await plan_out(c, case_id, who.oid)

    @app.post("/plans/{case_id}/dismiss")
    async def dismiss(case_id: int, body: Dismiss, who: SignedIn, c: Db) -> Plan:
        await store.dismiss(c, case_id, who.oid, body.reason)
        return await plan_out(c, case_id, who.oid)

    @app.get("/notes")
    async def notes(who: SignedIn, c: Db) -> list[Note]:
        found: list[dict[str, Any]] = await rows(
            c,
            """SELECT *, approved_by IS NOT NULL AS approved FROM late.notes
               WHERE expires >= %s ORDER BY note_id DESC LIMIT 200""",
            today(),
        )
        return [Note.model_validate(n) for n in found]

    @app.post("/notes")
    async def propose(body: NewNote, who: SignedIn, c: Db) -> dict[str, int]:
        """Suggest a note about a customer. It does nothing until someone approves it."""
        return {"note_id": await store.propose_note(c, body.customer, body.text, who.oid, today())}

    @app.post("/notes/{note_id}/approve")
    async def approve_note(note_id: int, who: SignedIn, c: Db) -> dict[str, bool]:
        await store.approve_note(c, note_id, who.oid)
        return {"approved": True}

    @app.delete("/notes")
    async def forget(customer: str, who: SignedIn, c: Db) -> dict[str, int]:
        return {"deleted": await store.forget(c, customer, who.oid)}

    app.include_router(trial_routes(app, sign_in(app), today))
    return app


app = create_app()
