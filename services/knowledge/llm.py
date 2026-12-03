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

from services.knowledge.settings import Settings

# Entra ID scope for Azure OpenAI / Foundry models. Tokens are fetched and refreshed for us.
TOKEN_SCOPE = "https://cognitiveservices.azure.com/.default"

logger = logging.getLogger("knowledge")


class ModelUnavailableError(Exception):
    """The model could not answer (rate limit, timeout, outage) even after retries."""


@dataclass(frozen=True)
class ChatResult:
    text: str
    model: str
    input_tokens: int
    output_tokens: int
    latency_ms: int


class ChatClient(Protocol):
    async def complete(self, system: str, user: str) -> ChatResult: ...


class FoundryChatClient:
    """Calls a Foundry model deployment via the OpenAI v1 endpoint, keyless."""

    def __init__(self, settings: Settings) -> None:
        self._credential: DefaultAzureCredential | None = None
        self._deployment = settings.deployment
        self._max_tokens = settings.max_output_tokens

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

    async def complete(self, system: str, user: str) -> ChatResult:
        start = time.perf_counter()
        try:
            response = await self._client.chat.completions.create(
                model=self._deployment,
                messages=[
                    {"role": "system", "content": system},
                    {"role": "user", "content": user},
                ],
                temperature=0,
                max_tokens=self._max_tokens,
            )
        except (
            openai.RateLimitError,  # 429 still happening after retries
            openai.APIConnectionError,  # network failure or timeout
            openai.InternalServerError,  # 5xx from Azure
        ) as err:
            # Temporary failures only. A 400 (bad request, content filter) or 401/403
            # (identity lacks the role) is a bug or config error, so let it surface as a 500.
            raise ModelUnavailableError(type(err).__name__) from err

        latency_ms = int((time.perf_counter() - start) * 1000)
        usage = response.usage
        return ChatResult(
            text=response.choices[0].message.content or "",
            model=response.model,
            input_tokens=usage.prompt_tokens if usage else 0,
            output_tokens=usage.completion_tokens if usage else 0,
            latency_ms=latency_ms,
        )

    async def close(self) -> None:
        await self._client.close()
        if self._credential is not None:
            await self._credential.close()
