"""Knowledge assistant HTTP service.

Run locally (after `az login`):
    $env:KA_AZURE_ENDPOINT = "https://<resource>.cognitiveservices.azure.com"
    uv run fastapi dev services/knowledge/app.py
"""

import logging
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from typing import Annotated

from fastapi import Depends, FastAPI, HTTPException, Request
from pydantic import BaseModel, Field

from services.knowledge.ask import answer_question
from services.knowledge.grounded import build_user_message, cited_sources, grounded_checks
from services.knowledge.llm import (
    ChatClient,
    ContentFilteredError,
    FoundryChatClient,
    ModelOutputError,
    ModelUnavailableError,
)
from services.knowledge.prompts import Prompt, load_prompt
from services.knowledge.retrieval import Retriever, SearchRetriever, SearchUnavailableError
from services.knowledge.router import RouteDecision, route_question
from services.knowledge.settings import Settings
from services.knowledge.triage import route, triage_email
from services.knowledge.triage_schema import TicketTriage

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
        # Search is optional: without KA_SEARCH_ENDPOINT, /knowledge/ask returns 503.
        real_search = None
        if retriever is not None:
            app.state.retriever = retriever
        elif client is None and cfg.search_endpoint:
            real_search = SearchRetriever(cfg)
            app.state.retriever = real_search
        else:
            app.state.retriever = None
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

    app = FastAPI(title="Meridian knowledge assistant", lifespan=lifespan)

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

    @app.get("/health")
    def health(prompt: Annotated[Prompt, Depends(get_prompt)]) -> HealthOut:
        return HealthOut(status="ok", prompt_id=prompt.id, prompt_version=prompt.version)

    @app.post("/ask")
    async def ask(
        body: AskIn,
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
            result = await answer_question(llm, prompt, body.question, deployment)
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
        # One structured line per call (OpenTelemetry GenAI traces replace this in Week 9).
        # The question and answer are NOT logged: they may contain personal data.
        logger.info(
            "llm_call route=%s reason=%r guard=%s prompt=%s v%d model=%s in=%d out=%d "
            "cost_usd=%.6f latency_ms=%d",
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
        llm: Annotated[ChatClient, Depends(get_client)],
        cfg: Annotated[Settings, Depends(get_settings)],
    ) -> KnowledgeAskOut:
        retriever: Retriever | None = request.app.state.retriever
        prompt: Prompt = request.app.state.grounded_prompt
        if retriever is None:
            raise HTTPException(status_code=503, detail="Document search is not configured")
        try:
            sources = await retriever.retrieve(body.question)
            result = await answer_question(
                llm,
                prompt,
                body.question,
                cfg.deployment,
                user=build_user_message(sources, body.question),
                checks=grounded_checks(body.question, sources),
            )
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
            "llm_call endpoint=knowledge_ask guard=%s prompt=%s v%d model=%s in=%d out=%d "
            "cost_usd=%.6f latency_ms=%d retrieved=%s cited=%s",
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
        llm: Annotated[ChatClient, Depends(get_client)],
        prompt: Annotated[Prompt, Depends(get_triage_prompt)],
        cfg: Annotated[Settings, Depends(get_settings)],
    ) -> TriageOut:
        try:
            result = await triage_email(llm, prompt, body.email)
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
            "llm_call prompt=%s v%d model=%s in=%d out=%d cost_usd=%.6f latency_ms=%d "
            "category=%s urgency=%s needs_human=%s",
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
