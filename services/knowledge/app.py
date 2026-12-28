"""Knowledge assistant HTTP service.

Run locally (after `az login`):
    $env:KA_AZURE_ENDPOINT = "https://<resource>.cognitiveservices.azure.com"
    $env:KA_AUTH_TENANT_ID = "<tenant id>"; $env:KA_AUTH_CLIENT_ID = "<knowledge_api_client_id>"
    uv run fastapi dev services/knowledge/app.py
Call it with a token from `az account get-access-token --scope api://<client id>/Knowledge.Ask`.
/knowledge/ask answers 503 locally: the OBO exchange needs the Container App's managed identity.
"""

import logging
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from typing import Annotated

from fastapi import Depends, FastAPI, Header, HTTPException, Request
from opentelemetry.instrumentation.fastapi import FastAPIInstrumentor
from pydantic import BaseModel, Field

from services import telemetry
from services.knowledge.ask import answer_question
from services.knowledge.auth import (
    Authenticator,
    AuthError,
    EntraTokenValidator,
    User,
    bearer_token,
)
from services.knowledge.grounded import build_user_message, cited_sources, grounded_checks
from services.knowledge.llm import (
    ChatClient,
    ContentFilteredError,
    FoundryChatClient,
    ModelOutputError,
    ModelUnavailableError,
)
from services.knowledge.planner import plan_searches, retrieve_planned
from services.knowledge.prompts import Prompt, load_prompt
from services.knowledge.retrieval import Retriever, SearchRetriever, SearchUnavailableError
from services.knowledge.router import RouteDecision, route_question
from services.knowledge.search_tokens import (
    OboSearchTokens,
    SearchTokenError,
    SearchTokenProvider,
)
from services.knowledge.settings import Settings
from services.knowledge.triage import route, triage_email
from services.knowledge.triage_schema import TicketTriage
from services.web import allow_web

logger = logging.getLogger("knowledge")


class AskIn(BaseModel):
    question: str = Field(min_length=1, max_length=2000)


class AskOut(BaseModel):
    answer: str
    route: str  # "small" or "strong"
    route_reason: str
    guard: str  # "passed", "retried" (fixed on a second try) or "blocked" (safe fallback)
    prompt_id: str
    prompt_version: int
    model: str
    input_tokens: int
    output_tokens: int
    cost_usd: float
    latency_ms: int


class Citation(BaseModel):
    id: str  # "S1": as cited in the answer
    title: str
    section: str
    effective_date: str
    source_file: str  # the document staff can open to check


class KnowledgeAskOut(BaseModel):
    answer: str
    citations: list[Citation]  # only the sources the answer cited
    guard: str
    prompt_id: str
    prompt_version: int
    model: str
    input_tokens: int
    output_tokens: int
    cost_usd: float
    latency_ms: int  # model time; retrieval adds ~0.3-0.5 s (traced in Week 9)


class TriageIn(BaseModel):
    email: str = Field(min_length=1, max_length=8000)


class TriageOut(BaseModel):
    triage: TicketTriage
    team: str  # decided by code from triage.category, not by the model
    prompt_id: str
    prompt_version: int
    model: str
    input_tokens: int
    output_tokens: int
    cost_usd: float
    latency_ms: int


class HealthOut(BaseModel):
    status: str
    prompt_id: str
    prompt_version: int


def cost_usd(
    input_tokens: int, output_tokens: int, settings: Settings, strong: bool = False
) -> float:
    per_m_in = settings.strong_usd_per_m_input if strong else settings.usd_per_m_input
    per_m_out = settings.strong_usd_per_m_output if strong else settings.usd_per_m_output
    return round(input_tokens * per_m_in / 1_000_000 + output_tokens * per_m_out / 1_000_000, 6)


def create_app(
    client: ChatClient | None = None,
    settings: Settings | None = None,
    retriever: Retriever | None = None,
    authenticator: Authenticator | None = None,
    search_tokens: SearchTokenProvider | None = None,
) -> FastAPI:
    """Build the app. Tests pass fakes and settings; production passes nothing."""

    @asynccontextmanager
    async def lifespan(app: FastAPI) -> AsyncIterator[None]:
        # Uvicorn only configures its own loggers; without this our INFO usage lines vanish.
        # (No-op if logging is already configured, e.g. by pytest.)
        logging.basicConfig(
            level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s %(message)s"
        )
        cfg = settings or Settings()  # type: ignore[call-arg]  # values come from env vars
        app.state.settings = cfg
        app.state.prompt = load_prompt(cfg.prompt_id, cfg.prompt_version)
        app.state.triage_prompt = load_prompt(cfg.triage_prompt_id, cfg.triage_prompt_version)
        app.state.grounded_prompt = load_prompt(cfg.grounded_prompt_id, cfg.grounded_prompt_version)
        app.state.planner_prompt = load_prompt(cfg.planner_prompt_id, cfg.planner_prompt_version)
        # Search is optional: without KA_SEARCH_ENDPOINT, /knowledge/ask returns 503.
        real_search = None
        if retriever is not None:
            app.state.retriever = retriever
        elif client is None and cfg.search_endpoint:
            real_search = SearchRetriever(cfg)
            app.state.retriever = real_search
        else:
            app.state.retriever = None
        # Sign-in is required on every endpoint except /health. Without KA_AUTH_* settings
        # those endpoints answer 503: never "no sign-in" (Week 5, ADR-003).
        if authenticator is not None:
            app.state.authenticator = authenticator
        elif cfg.auth_tenant_id and cfg.auth_client_id:
            app.state.authenticator = EntraTokenValidator(
                cfg.auth_tenant_id, cfg.auth_client_id, cfg.auth_scope
            )
        else:
            app.state.authenticator = None
        real_tokens = None
        if search_tokens is not None:
            app.state.search_tokens = search_tokens
        elif (
            client is None
            and cfg.auth_tenant_id
            and cfg.auth_client_id
            and cfg.managed_identity_client_id
        ):
            real_tokens = OboSearchTokens(
                cfg.auth_tenant_id, cfg.auth_client_id, cfg.managed_identity_client_id
            )
            app.state.search_tokens = real_tokens
        else:
            app.state.search_tokens = None
        if client is not None:
            app.state.client = client
            yield
            return
        real = FoundryChatClient(cfg)
        app.state.client = real
        try:
            yield
        finally:
            await real.close()
            if real_search is not None:
                await real_search.close()
            if real_tokens is not None:
                real_tokens.close()

    app = FastAPI(title="Meridian knowledge assistant", lifespan=lifespan)
    allow_web(app)
    if telemetry.setup("knowledge"):
        FastAPIInstrumentor.instrument_app(app, excluded_urls="health")

    def get_client(request: Request) -> ChatClient:
        result: ChatClient = request.app.state.client
        return result

    def get_prompt(request: Request) -> Prompt:
        result: Prompt = request.app.state.prompt
        return result

    def get_triage_prompt(request: Request) -> Prompt:
        result: Prompt = request.app.state.triage_prompt
        return result

    def get_settings(request: Request) -> Settings:
        result: Settings = request.app.state.settings
        return result

    async def current_user(
        request: Request, authorization: Annotated[str | None, Header()] = None
    ) -> User:
        authenticator: Authenticator | None = request.app.state.authenticator
        if authenticator is None:
            raise HTTPException(status_code=503, detail="Sign-in is not configured")
        try:
            return await authenticator.authenticate(bearer_token(authorization))
        except AuthError as err:
            # Counted, never logged with the token.
            logger.warning("auth rejected status=%d reason=%s", err.status, err.detail)
            headers = {"WWW-Authenticate": "Bearer"} if err.status == 401 else None
            raise HTTPException(err.status, detail=err.detail, headers=headers) from err

    @app.get("/health")
    def health(prompt: Annotated[Prompt, Depends(get_prompt)]) -> HealthOut:
        return HealthOut(status="ok", prompt_id=prompt.id, prompt_version=prompt.version)

    @app.post("/ask")
    async def ask(
        body: AskIn,
        user: Annotated[User, Depends(current_user)],
        llm: Annotated[ChatClient, Depends(get_client)],
        prompt: Annotated[Prompt, Depends(get_prompt)],
        cfg: Annotated[Settings, Depends(get_settings)],
    ) -> AskOut:
        decision = (
            route_question(body.question)
            if cfg.router_enabled
            else RouteDecision(route="small", reason="router off (ADR-002)")
        )
        strong = decision.route == "strong"
        deployment = cfg.strong_deployment if strong else cfg.deployment
        try:
            with telemetry.task("general_question", route=decision.route) as t:
                result = await answer_question(llm, prompt, body.question, deployment)
                t.outcome = result.guard
        except ModelUnavailableError as err:
            logger.warning("model unavailable: %s", err)
            raise HTTPException(status_code=503, detail="Model busy, try again shortly") from err
        except ContentFilteredError as err:
            # Counted, never logged with the text: these are worth reviewing as a trend.
            logger.warning("ask blocked by content filter route=%s", decision.route)
            raise HTTPException(
                status_code=400, detail="This request was blocked by the content safety filter"
            ) from err

        cost = cost_usd(result.input_tokens, result.output_tokens, cfg, strong=strong)
        # The audit trail: one line per call. Traces hold the rest (services/telemetry.py).
        # The question and answer are NOT logged: they may contain personal data.
        logger.info(
            "llm_call user=%s route=%s reason=%r guard=%s prompt=%s v%d model=%s in=%d out=%d "
            "cost_usd=%.6f latency_ms=%d",
            user.oid,
            decision.route,
            decision.reason,
            result.guard,
            prompt.id,
            prompt.version,
            result.model,
            result.input_tokens,
            result.output_tokens,
            cost,
            result.latency_ms,
        )
        return AskOut(
            answer=result.text,
            route=decision.route,
            route_reason=decision.reason,
            guard=result.guard,
            prompt_id=prompt.id,
            prompt_version=prompt.version,
            model=result.model,
            input_tokens=result.input_tokens,
            output_tokens=result.output_tokens,
            cost_usd=cost,
            latency_ms=result.latency_ms,
        )

    @app.post("/knowledge/ask")
    async def knowledge_ask(
        body: AskIn,
        request: Request,
        user: Annotated[User, Depends(current_user)],
        llm: Annotated[ChatClient, Depends(get_client)],
        cfg: Annotated[Settings, Depends(get_settings)],
    ) -> KnowledgeAskOut:
        retriever: Retriever | None = request.app.state.retriever
        prompt: Prompt = request.app.state.grounded_prompt
        search_tokens: SearchTokenProvider | None = request.app.state.search_tokens
        if retriever is None or search_tokens is None:
            raise HTTPException(status_code=503, detail="Document search is not configured")
        try:
            # Fail closed: if the exchange fails we answer 503, never search without the user.
            user_token = await search_tokens.token_for(user)
        except SearchTokenError as err:
            logger.warning("search token exchange failed user=%s: %s", user.oid, err)
            raise HTTPException(
                status_code=503, detail="Could not check your document access, try again shortly"
            ) from err
        try:
            with telemetry.task("document_question", agentic=cfg.agentic_retrieval) as t:
                if cfg.agentic_retrieval:
                    plan = await plan_searches(
                        llm, request.app.state.planner_prompt, body.question, cfg.deployment
                    )
                    sources = await retrieve_planned(
                        retriever, plan, user_token, cfg.agentic_max_sources
                    )
                else:
                    plan = None
                    sources = await retriever.retrieve(body.question, user_token)
                result = await answer_question(
                    llm,
                    prompt,
                    body.question,
                    cfg.deployment,
                    user=build_user_message(sources, body.question),
                    checks=grounded_checks(body.question, sources),
                )
                t.outcome = result.guard
        except (ModelUnavailableError, SearchUnavailableError) as err:
            # Never fall back to answering without sources: that is the 2025 chatbot.
            logger.warning("knowledge ask unavailable: %s", err)
            raise HTTPException(status_code=503, detail="Search busy, try again shortly") from err
        except ContentFilteredError as err:
            logger.warning("knowledge ask blocked by content filter")
            raise HTTPException(
                status_code=400, detail="This request was blocked by the content safety filter"
            ) from err

        cited = cited_sources(result.text, sources) if result.guard != "blocked" else []
        cost = cost_usd(result.input_tokens, result.output_tokens, cfg)
        # Chunk ids are safe to log and let us audit which documents shaped an answer.
        logger.info(
            "llm_call endpoint=knowledge_ask user=%s guard=%s prompt=%s v%d model=%s in=%d "
            "out=%d cost_usd=%.6f latency_ms=%d retrieved=%s cited=%s",
            user.oid,
            result.guard,
            prompt.id,
            prompt.version,
            result.model,
            result.input_tokens,
            result.output_tokens,
            cost,
            result.latency_ms,
            ",".join(s.chunk_id for s in sources),
            ",".join(s.sid for s in cited),
        )
        if plan is not None:
            logger.info(
                "llm_call endpoint=knowledge_plan user=%s prompt=%s v%d queries=%d fallback=%s "
                "in=%d out=%d cost_usd=%.6f latency_ms=%d",
                user.oid,
                request.app.state.planner_prompt.id,
                request.app.state.planner_prompt.version,
                len(plan.queries),
                plan.fallback,
                plan.input_tokens,
                plan.output_tokens,
                cost_usd(plan.input_tokens, plan.output_tokens, cfg),
                plan.latency_ms,
            )
        return KnowledgeAskOut(
            answer=result.text,
            citations=[
                Citation(
                    id=s.sid,
                    title=s.title,
                    section=s.section,
                    effective_date=s.effective_date,
                    source_file=s.source_file,
                )
                for s in cited
            ],
            guard=result.guard,
            prompt_id=prompt.id,
            prompt_version=prompt.version,
            model=result.model,
            input_tokens=result.input_tokens,
            output_tokens=result.output_tokens,
            cost_usd=cost,
            latency_ms=result.latency_ms,
        )

    @app.post("/triage")
    async def triage(
        body: TriageIn,
        user: Annotated[User, Depends(current_user)],
        llm: Annotated[ChatClient, Depends(get_client)],
        prompt: Annotated[Prompt, Depends(get_triage_prompt)],
        cfg: Annotated[Settings, Depends(get_settings)],
    ) -> TriageOut:
        try:
            with telemetry.task("ticket_triage") as t:
                result = await triage_email(llm, prompt, body.email)
                t.outcome = "needs_human" if result.value.needs_human else "ok"
        except ModelUnavailableError as err:
            logger.warning("model unavailable: %s", err)
            raise HTTPException(status_code=503, detail="Model busy, try again shortly") from err
        except ModelOutputError as err:
            # Refused, truncated or filtered: don't guess a label; a person sorts this one.
            logger.warning("triage output unusable: %s", err)
            raise HTTPException(
                status_code=502, detail="Could not classify; send to the manual queue"
            ) from err

        cost = cost_usd(result.input_tokens, result.output_tokens, cfg)
        # Labels are safe to log (fixed lists); the email and summary are not.
        logger.info(
            "llm_call endpoint=triage user=%s prompt=%s v%d model=%s in=%d out=%d cost_usd=%.6f "
            "latency_ms=%d category=%s urgency=%s needs_human=%s",
            user.oid,
            prompt.id,
            prompt.version,
            result.model,
            result.input_tokens,
            result.output_tokens,
            cost,
            result.latency_ms,
            result.value.category,
            result.value.urgency,
            result.value.needs_human,
        )
        return TriageOut(
            triage=result.value,
            team=route(result.value),
            prompt_id=prompt.id,
            prompt_version=prompt.version,
            model=result.model,
            input_tokens=result.input_tokens,
            output_tokens=result.output_tokens,
            cost_usd=cost,
            latency_ms=result.latency_ms,
        )

    return app


app = create_app()
