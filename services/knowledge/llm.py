"""Model client: one small interface, a real Foundry implementation and nothing else.

The app depends on the ChatClient *interface* (a Protocol), so tests can pass a fake
and never call Azure.
"""

import logging
import time
from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from typing import Protocol

import openai
from azure.identity.aio import DefaultAzureCredential, get_bearer_token_provider
from pydantic import BaseModel

from services import telemetry
from services.knowledge.prompts import label_of
from services.knowledge.settings import Settings

# Entra ID scope for Azure OpenAI / Foundry models. Tokens are fetched and refreshed for us.
TOKEN_SCOPE = "https://cognitiveservices.azure.com/.default"

logger = logging.getLogger("knowledge")


# Temporary failures: worth retrying later. A 400 (bad request, input content filter) or
# 401/403 (identity lacks the role) is a bug or config error, so it surfaces as a 500.
_TEMPORARY_ERRORS = (
    openai.RateLimitError,  # 429 still happening after retries
    openai.APIConnectionError,  # network failure or timeout
    openai.InternalServerError,  # 5xx from Azure
)


class ModelUnavailableError(Exception):
    """The model could not answer (rate limit, timeout, outage) even after retries."""


class ModelOutputError(Exception):
    """The model answered but gave no usable structured output (refused, cut off, filtered)."""


class ContentFilteredError(ModelOutputError):
    """Azure's content filter (e.g. Prompt Shields) blocked the request. Not our bug, not
    worth retrying: the caller should tell the user, or route it to a person."""


def _is_content_filter(err: openai.BadRequestError) -> bool:
    return err.code == "content_filter"


@dataclass(frozen=True)
class ChatResult:
    text: str
    model: str
    input_tokens: int
    output_tokens: int
    latency_ms: int


@dataclass(frozen=True)
class ParsedResult[T: BaseModel]:
    value: T  # already validated against the schema
    model: str
    input_tokens: int
    output_tokens: int
    latency_ms: int


class ChatClient(Protocol):
    async def complete(
        self, system: str, user: str, deployment: str | None = None
    ) -> ChatResult: ...

    async def parse[T: BaseModel](
        self, system: str, user: str, schema: type[T], deployment: str | None = None
    ) -> ParsedResult[T]: ...


class FoundryChatClient:
    """Calls a Foundry model deployment via the OpenAI v1 endpoint, keyless."""

    def __init__(self, settings: Settings) -> None:
        self._credential: DefaultAzureCredential | None = None
        self._deployment = settings.deployment
        self._max_tokens = settings.max_output_tokens
        self._structured_max_tokens = settings.structured_max_output_tokens

        api_key: str | Callable[[], Awaitable[str]]
        if settings.dev_access_token is not None:
            logger.warning("Using KA_DEV_ACCESS_TOKEN: local development only")
            api_key = settings.dev_access_token.get_secret_value()
        else:
            self._credential = DefaultAzureCredential()
            api_key = get_bearer_token_provider(self._credential, TOKEN_SCOPE)

        self._client = openai.AsyncOpenAI(
            base_url=settings.azure_endpoint.rstrip("/") + "/openai/v1/",
            api_key=api_key,
            timeout=settings.timeout_seconds,
            max_retries=3,  # SDK retries 429/5xx/timeouts with exponential backoff
        )

    async def complete(self, system: str, user: str, deployment: str | None = None) -> ChatResult:
        """`deployment` overrides the default (small) model, e.g. for the router."""
        start = time.perf_counter()
        try:
            model = deployment or self._deployment
            with telemetry.model_call("chat", model, label_of(system)) as span:
                response = await self._client.chat.completions.create(
                    model=model,
                    messages=[
                        {"role": "system", "content": system},
                        {"role": "user", "content": user},
                    ],
                    temperature=0,
                    max_tokens=self._max_tokens,
                )
                used = response.usage
                telemetry.record_usage(
                    span,
                    response.model,
                    used.prompt_tokens if used else 0,
                    used.completion_tokens if used else 0,
                )
        except _TEMPORARY_ERRORS as err:
            raise ModelUnavailableError(type(err).__name__) from err
        except openai.BadRequestError as err:
            if _is_content_filter(err):
                raise ContentFilteredError("content_filter") from err
            raise

        latency_ms = int((time.perf_counter() - start) * 1000)
        usage = response.usage
        return ChatResult(
            text=response.choices[0].message.content or "",
            model=response.model,
            input_tokens=usage.prompt_tokens if usage else 0,
            output_tokens=usage.completion_tokens if usage else 0,
            latency_ms=latency_ms,
        )

    async def parse[T: BaseModel](
        self, system: str, user: str, schema: type[T], deployment: str | None = None
    ) -> ParsedResult[T]:
        """Structured output: the SDK sends `schema` as a strict JSON schema and the model is
        constrained to match it; the reply comes back as a validated `schema` instance."""
        start = time.perf_counter()
        try:
            model = deployment or self._deployment
            with telemetry.model_call("chat", model, label_of(system)) as span:
                response = await self._client.chat.completions.parse(
                    model=model,
                    messages=[
                        {"role": "system", "content": system},
                        {"role": "user", "content": user},
                    ],
                    response_format=schema,
                    temperature=0,
                    max_tokens=self._structured_max_tokens,
                )
                used = response.usage
                telemetry.record_usage(
                    span,
                    response.model,
                    used.prompt_tokens if used else 0,
                    used.completion_tokens if used else 0,
                )
        except _TEMPORARY_ERRORS as err:
            raise ModelUnavailableError(type(err).__name__) from err
        except openai.BadRequestError as err:
            if _is_content_filter(err):
                raise ContentFilteredError("content_filter") from err
            raise
        except (openai.LengthFinishReasonError, openai.ContentFilterFinishReasonError) as err:
            raise ModelOutputError(type(err).__name__) from err

        latency_ms = int((time.perf_counter() - start) * 1000)
        message = response.choices[0].message
        if message.parsed is None:
            # The model may refuse instead of filling the schema; that's a valid API answer.
            raise ModelOutputError("refusal" if message.refusal else "empty output")
        usage = response.usage
        return ParsedResult(
            value=message.parsed,
            model=response.model,
            input_tokens=usage.prompt_tokens if usage else 0,
            output_tokens=usage.completion_tokens if usage else 0,
            latency_ms=latency_ms,
        )

    async def close(self) -> None:
        await self._client.close()
        if self._credential is not None:
            await self._credential.close()
