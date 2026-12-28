"""Import a company's own orders: check the file, show what was understood, then load it.

The file is sent twice (check, then load) and never stored. Everything here works on the `trial`
database as `trial_importer`, a role that can do nothing in the Meridian one.
"""

# No `from __future__ import annotations` here: see services/ap/app.py.

from collections.abc import AsyncIterator, Callable
from datetime import date, datetime
from typing import Annotated, Any, Literal

from fastapi import APIRouter, Depends, FastAPI, HTTPException, Request
from pydantic import BaseModel, TypeAdapter, ValidationError

from services.knowledge.auth import User
from services.limits import HourlyLimit
from services.pg import Conn
from services.trial import save
from services.trial.check import Line, Spare, check_orders, check_stock, positions, waiting
from services.trial.columns import MAX_BYTES, ORDERS, STOCK, BadFile, Sheet, guess, read

Kind = Literal["orders", "stock"]
FIELDS = {"orders": ORDERS, "stock": STOCK}
SHOWN = 100  # problems sent to the page
CHECKS_PER_HOUR = 60
Chosen = TypeAdapter(dict[str, str | None])


class Column(BaseModel):
    key: str
    label: str
    required: bool
    chosen: str | None  # the file's column we will use


class Header(BaseModel):
    name: str
    example: str


class ProblemOut(BaseModel):
    row: int
    column: str
    value: str
    what: str


class CheckOut(BaseModel):
    columns: list[Column]
    headers: list[Header]
    missing: list[str]  # needed, and no column chosen: nothing below was checked
    ready: int  # orders, or stock rows, that can be loaded
    left_out: int
    waiting: int  # supplier deliveries the Late deliveries screen will list
    problems: list[ProblemOut]
    problems_total: int


class Loaded(BaseModel):
    orders: int
    waiting: int
    stock: int
    loaded_at: datetime | None


async def _csv(request: Request) -> bytes:
    body = bytearray()
    async for chunk in request.stream():  # stop early: never hold a huge upload in memory
        body += chunk
        if len(body) > MAX_BYTES:
            raise HTTPException(413, "The file is larger than 2 MB. Send fewer weeks of orders.")
    return bytes(body)


def _columns(kind: Kind, sheet: Sheet, columns: str | None) -> dict[str, str | None]:
    """The person's choice of columns, or our guess."""
    guessed = guess(FIELDS[kind], sheet.headers)
    if columns is None:
        return guessed
    try:
        chosen = Chosen.validate_json(columns)
    except ValidationError as err:
        raise HTTPException(422, "The choice of columns could not be read") from err
    return {k: chosen.get(k) if chosen.get(k) in sheet.headers else None for k in guessed}


def trial_routes(app: FastAPI, sign_in: Callable[..., Any], today: Callable[[], date]) -> APIRouter:
    api = APIRouter(prefix="/trial", tags=["your own orders"])
    limit = HourlyLimit(CHECKS_PER_HOUR)
    SignedIn = Annotated[User, Depends(sign_in)]

    async def conn(who: SignedIn) -> AsyncIterator[Conn]:
        async with app.state.open_trial("trial_importer") as c:
            yield c

    Db = Annotated[Conn, Depends(conn)]

    async def examine(
        kind: Kind, request: Request, who: User, c: Conn, columns: str | None
    ) -> tuple[CheckOut, list[Line], list[Spare]]:
        if not limit.allow(who.oid):
            raise HTTPException(429, "You have reached the hourly limit for imports")
        try:
            sheet = read(await _csv(request))
        except BadFile as err:
            raise HTTPException(422, str(err)) from err
        fields, chosen = FIELDS[kind], _columns(kind, sheet, columns)
        at = positions(sheet, chosen)
        out = CheckOut(
            columns=[
                Column(key=f.key, label=f.label, required=f.required, chosen=chosen[f.key])
                for f in fields
            ],
            headers=[Header(name=h, example=sheet.example(i)) for i, h in enumerate(sheet.headers)],
            missing=[f.label for f in fields if f.required and f.key not in at],
            ready=0, left_out=0, waiting=0, problems=[], problems_total=0,
        )  # fmt: skip
        if out.missing:
            return out, [], []
        lines: list[Line] = []
        spare: list[Spare] = []
        if kind == "orders":
            checked = check_orders(sheet, at, fields, today())
            lines, problems = checked.lines, checked.problems
            out.ready, out.left_out = len({x.order for x in lines}), checked.left_out
            out.waiting = waiting(lines, today())
        else:
            spare, problems = check_stock(sheet, at, fields, set(await save.product_names(c)))
            out.ready, out.left_out = len(spare), len({p.row for p in problems})
        out.problems = [ProblemOut(**vars(p)) for p in problems[:SHOWN]]
        out.problems_total = len(problems)
        return out, lines, spare

    async def now(c: Conn) -> Loaded:
        return Loaded.model_validate(await save.loaded(c, today()))

    @api.get("")
    async def loaded(who: SignedIn, c: Db) -> Loaded:
        return await now(c)

    @api.post("/{kind}/check")
    async def check(
        kind: Kind, request: Request, who: SignedIn, c: Db, columns: str | None = None
    ) -> CheckOut:
        """Nothing is saved. `columns` is JSON: our field -> the file's column."""
        return (await examine(kind, request, who, c, columns))[0]

    @api.post("/{kind}")
    async def load(
        kind: Kind, request: Request, who: SignedIn, c: Db, columns: str | None = None
    ) -> Loaded:
        """Replace what was loaded before. Rows with problems are left out."""
        out, lines, spare = await examine(kind, request, who, c, columns)
        if not out.ready:
            raise HTTPException(422, "There is nothing in this file that can be loaded")
        if kind == "orders":
            await save.replace_orders(c, lines, out.left_out, who.oid)
        else:
            await save.replace_stock(c, spare, out.left_out, who.oid)
        return await now(c)

    @api.delete("")
    async def delete(who: SignedIn, c: Db) -> Loaded:
        """Delete every imported order, with the plans and notes made from them."""
        await save.delete_all(c, who.oid)
        return await now(c)

    return api
