"""Ops agent HTTP service: POST /ask, as the signed-in user.

    user's token (Ops.Ask) ──▶ this app ──OBO──▶ the same user's Erp.Read token ──▶ ERP MCP server

So the ERP's audit log shows the person who asked, and the agent can never see more than they can.
Needs OPS_AUTH_TENANT_ID, OPS_AUTH_CLIENT_ID and AZURE_CLIENT_ID (the managed identity). Without
them /ask answers 503: there is no mode without sign-in.
"""

import asyncio
import logging
import time
from collections import defaultdict, deque
from collections.abc import AsyncIterator, Awaitable, Callable
from contextlib import asynccontextmanager
from typing import Annotated, Any

from agent_framework.exceptions import (
    ChatClientContentFilterException,
    ChatClientException,
    ToolException,
)
from azure.core.exceptions import ClientAuthenticationError
from azure.identity.aio import DefaultAzureCredential
from fastapi import Depends, FastAPI, Header, HTTPException, Request
from opentelemetry.instrumentation.fastapi import FastAPIInstrumentor
from pydantic import BaseModel, Field

from services import telemetry
from services.knowledge.auth import (
    Authenticator,
    AuthError,
    EntraTokenValidator,
    User,
    bearer_token,
)
from services.knowledge.obo import OboTokens, TokenExchangeError, TokenProvider
from services.ops_agent.agent import OpsAnswer, ask, build_agent
from services.ops_agent.settings import OpsSettings

logger = logging.getLogger("ops_agent")

MODEL_SCOPE = "https://cognitiveservices.azure.com/.default"

AnswerFn = Callable[[str, str], Awaitable[OpsAnswer]]  # (question, user's Erp.Read token)


class AskIn(BaseModel):
    question: str = Field(min_length=1, max_length=2000)


class LookUp(BaseModel):
    tool: str
    arguments: Any  # so the reader can check which site and which dates were used


class AskOut(BaseModel):
    answer: str
    looked_up: list[LookUp]  # empty = the agent declined, or answered without checking the ERP
    outcome: str  # "ok", "no_tool" or "blocked" (answer withheld)
    prompt: str
    input_tokens: int | None
    output_tokens: int | None
    cost_usd: float | None
    latency_ms: int


class QuestionLimit:
    """At most `per_hour` questions per person, so one account can't use up everyone's quota.

    Held in memory: right only while the app runs as one copy (max_replicas = 1). With more
    copies, count in a shared store or at an API gateway.
    """

    def __init__(self, per_hour: int, clock: Callable[[], float] = time.monotonic) -> None:
        self._per_hour, self._clock = per_hour, clock
        self._asked: defaultdict[str, deque[float]] = defaultdict(deque)

    def allow(self, oid: str) -> bool:
        now, asked = self._clock(), self._asked[oid]
        while asked and now - asked[0] >= 3600:
            asked.popleft()
        if len(asked) >= self._per_hour:
            return False
        asked.append(now)
        return True


def answer_with_agent(settings: OpsSettings, credential: DefaultAzureCredential) -> AnswerFn:
    async def model_token() -> str:
        return str((await credential.get_token(MODEL_SCOPE)).token)

    async def answer(question: str, erp_token: str) -> OpsAnswer:
        # A new agent and ERP connection for each question: nothing of one user's can be reused
        # for the next. The date in the prompt is then always today's too.
        agent, erp, prompt = build_agent(settings, model_token, lambda: erp_token)
        client: Any = agent.client
        async with client, erp:
            return await ask(agent, prompt, question)

    return answer


def create_app(
    settings: OpsSettings | None = None,
    authenticator: Authenticator | None = None,
    erp_tokens: TokenProvider | None = None,
    answer: AnswerFn | None = None,
) -> FastAPI:
    """Build the app. Tests pass fakes; production passes nothing."""

    @asynccontextmanager
    async def lifespan(app: FastAPI) -> AsyncIterator[None]:
        logging.basicConfig(
            level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s %(message)s"
        )
        logging.getLogger("azure").setLevel(logging.WARNING)  # a line per token is only noise
        cfg = settings or OpsSettings()
        app.state.settings = cfg
        app.state.limit = QuestionLimit(cfg.questions_per_hour)
        app.state.authenticator, app.state.erp_tokens = authenticator, erp_tokens
        if authenticator is None and cfg.auth_tenant_id and cfg.auth_client_id:
            app.state.authenticator = EntraTokenValidator(
                cfg.auth_tenant_id, cfg.auth_client_id, cfg.auth_scope
            )
        obo = None
        if (
            erp_tokens is None
            and cfg.auth_tenant_id
            and cfg.auth_client_id
            and cfg.managed_identity_client_id
        ):
            obo = app.state.erp_tokens = OboTokens(
                cfg.auth_tenant_id,
                cfg.auth_client_id,
                cfg.managed_identity_client_id,
                f"api://{cfg.mcp_client_id}/.default",
            )
        async with DefaultAzureCredential(
            managed_identity_client_id=cfg.managed_identity_client_id
        ) as credential:
            app.state.answer = answer or answer_with_agent(cfg, credential)
            try:
                yield
            finally:
                if obo is not None:
                    obo.close()

    app = FastAPI(title="Meridian ops agent", lifespan=lifespan)
    if telemetry.setup("ops-agent"):
        FastAPIInstrumentor.instrument_app(app, excluded_urls="health")

    async def current_user(
        request: Request, authorization: Annotated[str | None, Header()] = None
    ) -> User:
        checker: Authenticator | None = request.app.state.authenticator
        if checker is None:
            raise HTTPException(503, detail="Sign-in is not configured")
        try:
            return await checker.authenticate(bearer_token(authorization))
        except AuthError as err:
            logger.warning("auth rejected status=%d reason=%s", err.status, err.detail)
            headers = {"WWW-Authenticate": "Bearer"} if err.status == 401 else None
            raise HTTPException(err.status, detail=err.detail, headers=headers) from err

    @app.get("/health")
    def health() -> dict[str, str]:
        return {"status": "ok"}

    @app.post("/ask")
    async def ask_ops(
        body: AskIn, request: Request, user: Annotated[User, Depends(current_user)]
    ) -> AskOut:
        state = request.app.state
        cfg: OpsSettings = state.settings
        if state.erp_tokens is None:
            raise HTTPException(503, detail="ERP access is not configured")
        if not state.limit.allow(user.oid):
            logger.warning("question limit reached user=%s", user.oid)
            raise HTTPException(429, detail="You have reached the hourly question limit")
        started = time.perf_counter()
        try:
            async with asyncio.timeout(cfg.request_seconds):
                erp_token = await state.erp_tokens.token_for(user)
                result: OpsAnswer = await state.answer(body.question, erp_token)
        except TokenExchangeError as err:
            logger.warning("erp token exchange failed user=%s: %s", user.oid, err)
            raise HTTPException(503, detail="Could not check your ERP access") from err
        except ChatClientContentFilterException as err:
            logger.warning("ops question blocked by content filter user=%s", user.oid)
            raise HTTPException(
                400, detail="This request was blocked by the content safety filter"
            ) from err
        except (ChatClientException, ToolException, ClientAuthenticationError) as err:
            # The type only: a message can quote the question or a record.
            logger.warning("ops question failed user=%s: %s", user.oid, type(err).__name__)
            raise HTTPException(503, detail="The assistant is busy, try again shortly") from err
        except TimeoutError as err:
            logger.warning("ops question timed out user=%s", user.oid)
            raise HTTPException(504, detail="That took too long, try a narrower question") from err

        latency_ms = round((time.perf_counter() - started) * 1000)
        cost = telemetry.price(cfg.deployment, result.input_tokens or 0, result.output_tokens or 0)
        # The audit trail. Never the question, the answer or the arguments (customer names).
        logger.info(
            "ops_question user=%s outcome=%s tools=%s prompt=%s in=%s out=%s cost_usd=%s "
            "latency_ms=%d",
            user.oid,
            result.outcome,
            [c.name for c in result.tool_calls],
            result.prompt,
            result.input_tokens,
            result.output_tokens,
            cost,
            latency_ms,
        )
        if result.outcome == "erp_unavailable":
            raise HTTPException(503, detail=result.text)
        return AskOut(
            answer=result.text,
            looked_up=[LookUp(tool=c.name, arguments=c.arguments) for c in result.tool_calls],
            outcome=result.outcome,
            prompt=result.prompt,
            input_tokens=result.input_tokens,
            output_tokens=result.output_tokens,
            cost_usd=cost,
            latency_ms=latency_ms,
        )

    return app


app = create_app()
