"""What did this task cost, how long did it take, and what happened inside it? (Week 9)

One TASK is one thing a person asked for: a question, an invoice, a late delivery. It may take
one model call or twenty. Every model call, tool call and search inside it becomes a span (a timed
step), and the task's own span carries the totals.

    with task("late_delivery", variant="code_first") as t:
        ...                       # model calls in here are counted, by whichever library makes them
        t.outcome = "ok"

Spans follow the OpenTelemetry GenAI names (gen_ai.*), so our model client and Microsoft Agent
Framework look the same in the trace. Ours start with meridian.*

PRIVACY: spans hold ids, counts and names. Never questions, answers, emails, documents or error
messages, because those can contain personal data.

Where spans go: Application Insights if APPLICATIONINSIGHTS_CONNECTION_STRING is set, a local
file if MERIDIAN_TRACE_FILE is set, otherwise nowhere (tests).
"""

from __future__ import annotations

import json
import logging
import os
from collections.abc import Iterator
from contextlib import contextmanager
from contextvars import ContextVar
from dataclasses import dataclass, field
from pathlib import Path
from threading import Lock
from typing import Any

from opentelemetry import trace
from opentelemetry.sdk.resources import Resource
from opentelemetry.sdk.trace import ReadableSpan, SpanProcessor, TracerProvider
from opentelemetry.trace import Span, SpanKind, Status, StatusCode

logger = logging.getLogger("telemetry")

# USD per 1M tokens (input, output), UK South regional, Azure retail prices API, 22 Dec 2026.
# Written on the task when it runs, so a later price change does not rewrite history.
PRICES: dict[str, tuple[float, float]] = {
    "gpt-4.1-mini": (0.484, 1.936),
    "gpt-4o": (3.025, 12.10),
    "text-embedding-3-large": (0.158, 0.0),
}
# Only these are model calls. `invoke_agent` repeats the tokens of the calls inside it, so adding
# it as well would count them twice.
_MODEL_CALLS = ("chat", "embeddings")


def price(model: str, tokens_in: int, tokens_out: int) -> float | None:
    """USD, or None for a model we have no price for. Never guess: a gap must be visible."""
    for name, (per_in, per_out) in PRICES.items():
        # A dated name is the same model: "gpt-4.1-mini-2025-04-14". "gpt-4o-mini" is NOT gpt-4o.
        if model == name or model.startswith(f"{name}-20"):
            return (tokens_in * per_in + tokens_out * per_out) / 1_000_000
    return None


@dataclass
class Task:
    outcome: str = "ok"
    model_calls: int = 0
    tokens_in: int = 0
    tokens_out: int = 0
    usd: float = 0.0
    unpriced: int = 0  # model calls we could not put a price on
    prompts: set[str] = field(default_factory=set)
    _lock: Lock = field(default_factory=Lock, repr=False)

    def count(self, model: str, tokens_in: int, tokens_out: int) -> None:
        usd = price(model, tokens_in, tokens_out)
        with self._lock:
            self.model_calls += 1
            self.tokens_in += tokens_in
            self.tokens_out += tokens_out
            self.usd += usd or 0.0
            self.unpriced += usd is None


_current: ContextVar[Task | None] = ContextVar("meridian_task", default=None)


def _tracer() -> trace.Tracer:
    return trace.get_tracer("meridian")


@contextmanager
def task(name: str, **attributes: str | int | bool) -> Iterator[Task]:
    """One unit of work for a person. Tasks inside a task are counted in both."""
    t, outer = Task(), _current.get()
    token = _current.set(t)
    marks: dict[str, str | int | bool] = {"meridian.task": name}
    marks |= {f"meridian.{k}": v for k, v in attributes.items()}
    with _tracer().start_as_current_span(
        f"task {name}",
        attributes=marks,
        record_exception=False,  # the message could quote a question or a document
        set_status_on_exception=False,
    ) as span:
        try:
            yield t
        except BaseException as err:
            t.outcome = "error" if t.outcome == "ok" else t.outcome
            fail(span, err)
            raise
        finally:
            _current.reset(token)
            span.set_attributes(
                {
                    "meridian.outcome": t.outcome,
                    "meridian.model_calls": t.model_calls,
                    "meridian.tokens_in": t.tokens_in,
                    "meridian.tokens_out": t.tokens_out,
                    "meridian.cost_usd": round(t.usd, 6),
                    "meridian.unpriced_calls": t.unpriced,
                    "meridian.prompts": ", ".join(sorted(t.prompts)),
                }
            )
            if outer is not None:
                with outer._lock:
                    outer.model_calls += t.model_calls
                    outer.tokens_in += t.tokens_in
                    outer.tokens_out += t.tokens_out
                    outer.usd += t.usd
                    outer.unpriced += t.unpriced
                    outer.prompts |= t.prompts


def fail(span: Span, err: BaseException) -> None:
    """Mark a span failed with the error's TYPE only."""
    span.set_attribute("error.type", type(err).__name__)
    span.set_status(Status(StatusCode.ERROR))


def used_prompt(label: str) -> None:
    """Record a prompt version, e.g. "ops-agent.system v1", on the current task."""
    if label and (t := _current.get()) is not None:
        t.prompts.add(label)


def add_cost(usd: float) -> None:
    """A cost that is not tokens, such as a page read by Document Intelligence."""
    if (t := _current.get()) is not None:
        with t._lock:
            t.usd += usd


@contextmanager
def model_call(operation: str, model: str, prompt: str = "") -> Iterator[Span]:
    """A span for one call our own client makes. Call `record_usage` before it ends."""
    used_prompt(prompt)
    attributes = {
        "gen_ai.operation.name": operation,
        "gen_ai.provider.name": "azure.ai.openai",
        "gen_ai.request.model": model,
    }
    if prompt:
        attributes["meridian.prompt"] = prompt
    with _tracer().start_as_current_span(
        f"{operation} {model}",
        kind=SpanKind.CLIENT,
        attributes=attributes,
        record_exception=False,
        set_status_on_exception=False,
    ) as span:
        try:
            yield span
        except BaseException as err:
            fail(span, err)
            raise


def record_usage(span: Span, model: str, tokens_in: int, tokens_out: int) -> None:
    span.set_attributes(
        {
            "gen_ai.response.model": model,
            "gen_ai.usage.input_tokens": tokens_in,
            "gen_ai.usage.output_tokens": tokens_out,
        }
    )


@contextmanager
def step(name: str, **attributes: str | int) -> Iterator[Span]:
    """A span for anything else worth timing, such as a search."""
    with _tracer().start_as_current_span(
        name,
        attributes={f"meridian.{k}": v for k, v in attributes.items()},
        record_exception=False,
        set_status_on_exception=False,
    ) as span:
        try:
            yield span
        except BaseException as err:
            fail(span, err)
            raise


# --- collecting -------------------------------------------------------------------------------


class CountModelCalls(SpanProcessor):
    """Adds each finished model call to the task it happened in, whichever library made it."""

    def on_end(self, span: ReadableSpan) -> None:
        a: Any = span.attributes or {}
        t = _current.get()
        if t is None or a.get("gen_ai.operation.name") not in _MODEL_CALLS:
            return
        model = str(a.get("gen_ai.response.model") or a.get("gen_ai.request.model") or "")
        t.count(
            model,
            int(a.get("gen_ai.usage.input_tokens") or 0),
            int(a.get("gen_ai.usage.output_tokens") or 0),
        )


class DropErrorText(SpanProcessor):
    """Removes error messages and stack traces that a library put on its own spans.

    An error can quote the data that caused it. We keep the error's type only. Must come before
    every processor that sends or stores: they all receive this same finished span.
    """

    def on_end(self, span: ReadableSpan) -> None:
        a = dict(span.attributes or {})
        recorded = [str((e.attributes or {}).get("exception.type", "")) for e in span.events]
        kind = a.get("error.type") or next((k for k in recorded if k), "")
        # The SDK has no public way to edit a finished span. test_telemetry.py guards this.
        if kind:
            # Azure's exporter drops the standard "error.type", so the workbook reads our copy.
            span._attributes = {**a, "error.type": kind, "meridian.error": kind}
        span._events = ()
        if span.status.description:
            span._status = Status(span.status.status_code)


class WriteToFile(SpanProcessor):
    """One JSON line per span: enough to report cost per task without Azure."""

    def __init__(self, path: Path) -> None:
        path.parent.mkdir(parents=True, exist_ok=True)
        self._path, self._lock = path, Lock()

    def on_end(self, span: ReadableSpan) -> None:
        context = span.get_span_context()
        row = {
            "name": span.name,
            "trace": f"{context.trace_id:032x}" if context else "",
            "span": f"{context.span_id:016x}" if context else "",
            "parent": f"{span.parent.span_id:016x}" if span.parent else None,
            "ms": round(((span.end_time or 0) - (span.start_time or 0)) / 1e6, 1),
            "attributes": dict(span.attributes or {}),
        }
        with self._lock, self._path.open("a", encoding="utf-8") as f:
            f.write(json.dumps(row, default=str) + "\n")


_done = False


def setup(service: str) -> bool:
    """Call once, when a program starts. True if spans are being sent somewhere."""
    global _done
    connection = os.environ.get("APPLICATIONINSIGHTS_CONNECTION_STRING")
    file = os.environ.get("MERIDIAN_TRACE_FILE")
    if _done or not (connection or file):
        return _done
    processors: list[SpanProcessor] = [DropErrorText(), CountModelCalls()]
    if file:
        processors.append(WriteToFile(Path(file)))
    resource = Resource.create({"service.name": service})
    if connection:
        # Imported here: slow to load, and tests and laptops usually don't need it.
        from azure.identity import DefaultAzureCredential
        from azure.monitor.opentelemetry import configure_azure_monitor

        # The console log already goes to Log Analytics; sending it twice would be paid twice.
        os.environ.setdefault("OTEL_LOGS_EXPORTER", "none")
        off = ("azure_sdk", "django", "fastapi", "flask", "httpx", "psycopg2", "requests",
               "urllib", "urllib3")  # fmt: skip
        configure_azure_monitor(
            connection_string=connection,
            credential=DefaultAzureCredential(),  # Entra: the resource refuses keys
            resource=resource,
            span_processors=processors,
            instrumentation_options={name: {"enabled": False} for name in off},
            enable_live_metrics=False,
            enable_performance_counters=False,
            sampling_ratio=1.0,  # every task: at our volume, sampling would only hide things
        )
    else:
        provider = TracerProvider(resource=resource)
        for p in processors:
            provider.add_span_processor(p)
        trace.set_tracer_provider(provider)
    _done = True
    logger.info("telemetry on service=%s azure=%s file=%s", service, bool(connection), bool(file))
    return True


def flush() -> None:
    """Send what is waiting. Short programs call this before they exit."""
    provider = trace.get_tracer_provider()
    if isinstance(provider, TracerProvider):
        provider.force_flush()
