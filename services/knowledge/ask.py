"""Answer one staff question: model call, output guard, one corrective retry, safe fallback.

Shared by POST /ask and evals/run_ask.py so the eval measures what production returns.
"""

import logging
import time
from collections.abc import Callable
from dataclasses import dataclass
from typing import Literal

from services.knowledge.guard import SAFE_FALLBACK, Violation, check_answer, correction_note
from services.knowledge.llm import ChatClient
from services.knowledge.prompts import Prompt

logger = logging.getLogger("knowledge")

GuardOutcome = Literal["passed", "retried", "blocked"]


@dataclass(frozen=True)
class AskResult:
    text: str
    model: str
    input_tokens: int  # summed over the retry too: we pay for both calls
    output_tokens: int
    latency_ms: int
    guard: GuardOutcome
    violations: tuple[str, ...]  # codes only (safe to log)


async def answer_question(
    llm: ChatClient,
    prompt: Prompt,
    question: str,
    deployment: str,
    user: str | None = None,
    checks: Callable[[str], list[Violation]] | None = None,
) -> AskResult:
    """`user` replaces the question as the message sent (e.g. sources + question);
    `checks` replaces the default guard (grounded answers add citation rules)."""
    message = question if user is None else user

    def check(answer: str) -> list[Violation]:
        return checks(answer) if checks else check_answer(question, answer)

    start = time.perf_counter()
    first = await llm.complete(system=prompt.text, user=message, deployment=deployment)
    violations = check(first.text)
    if not violations:
        return AskResult(
            first.text,
            first.model,
            first.input_tokens,
            first.output_tokens,
            first.latency_ms,
            "passed",
            (),
        )

    codes = tuple(sorted({v.code for v in violations}))
    logger.warning("guard violation codes=%s: retrying once", ",".join(codes))
    second = await llm.complete(
        system=prompt.text + correction_note(violations), user=message, deployment=deployment
    )
    still = check(second.text)
    latency_ms = int((time.perf_counter() - start) * 1000)
    tokens_in = first.input_tokens + second.input_tokens
    tokens_out = first.output_tokens + second.output_tokens
    if still:
        logger.warning("guard blocked answer codes=%s", ",".join(sorted({v.code for v in still})))
        return AskResult(
            SAFE_FALLBACK, second.model, tokens_in, tokens_out, latency_ms, "blocked", codes
        )
    return AskResult(second.text, second.model, tokens_in, tokens_out, latency_ms, "retried", codes)
