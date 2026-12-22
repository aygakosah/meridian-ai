"""A chat client for evals: few calls at once, and it waits out the dev per-minute quota.

Production code must not wait like this (it falls back instead); an eval must, or a busy minute
would be scored as a bad prompt.
"""

from __future__ import annotations

import asyncio

from pydantic import BaseModel

from services.knowledge.llm import ChatClient, ChatResult, ModelUnavailableError, ParsedResult


class PatientClient:
    def __init__(self, inner: ChatClient, at_once: int = 4, waits: tuple[int, ...] = (15, 30, 60)):
        self._inner, self._gate, self._waits = inner, asyncio.Semaphore(at_once), waits

    async def complete(self, system: str, user: str, deployment: str | None = None) -> ChatResult:
        raise NotImplementedError("evals here only use parse")

    async def parse[T: BaseModel](
        self, system: str, user: str, schema: type[T], deployment: str | None = None
    ) -> ParsedResult[T]:
        async with self._gate:
            for wait in self._waits:
                try:
                    return await self._inner.parse(system, user, schema, deployment)
                except ModelUnavailableError:
                    await asyncio.sleep(wait)
            return await self._inner.parse(system, user, schema, deployment)
