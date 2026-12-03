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

from services.knowledge.llm import ChatClient, FoundryChatClient, ModelUnavailableError
from services.knowledge.prompts import Prompt, load_prompt
from services.knowledge.settings import Settings

logger = logging.getLogger("knowledge")


class AskIn(BaseModel):
    question: str = Field(min_length=1, max_length=2000)


class AskOut(BaseModel):
    answer: str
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


def cost_usd(input_tokens: int, output_tokens: int, settings: Settings) -> float:
    return round(
        input_tokens * settings.usd_per_m_input / 1_000_000
        + output_tokens * settings.usd_per_m_output / 1_000_000,
        6,
    )


def create_app(client: ChatClient | None = None, settings: Settings | None = None) -> FastAPI:
    """Build the app. Tests pass a fake client and settings; production passes nothing."""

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

    app = FastAPI(title="Meridian knowledge assistant", lifespan=lifespan)

    def get_client(request: Request) -> ChatClient:
        result: ChatClient = request.app.state.client
        return result

    def get_prompt(request: Request) -> Prompt:
        result: Prompt = request.app.state.prompt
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
        try:
            result = await llm.complete(system=prompt.text, user=body.question)
        except ModelUnavailableError as err:
            logger.warning("model unavailable: %s", err)
            raise HTTPException(status_code=503, detail="Model busy, try again shortly") from err

        cost = cost_usd(result.input_tokens, result.output_tokens, cfg)
        # One structured line per call. Week 3 replaces this with OpenTelemetry GenAI traces.
        # The question and answer are NOT logged: they may contain personal data.
        logger.info(
            "llm_call prompt=%s v%d model=%s in=%d out=%d cost_usd=%.6f latency_ms=%d",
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
