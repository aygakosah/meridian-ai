"""Cost per task: counted once, priced honestly, and nothing private in the trace (Week 9)."""

from __future__ import annotations

import asyncio
import json
import os
import subprocess
import sys
from collections.abc import Iterator
from pathlib import Path
from typing import Any

import pytest
from opentelemetry import trace
from opentelemetry.sdk.trace import TracerProvider
from opentelemetry.sdk.trace.export import SimpleSpanProcessor
from opentelemetry.sdk.trace.export.in_memory_span_exporter import InMemorySpanExporter
from opentelemetry.trace import StatusCode

from services import telemetry
from services.knowledge.prompts import label_of, load_prompt
from services.knowledge.settings import Settings


@pytest.fixture
def spans(monkeypatch: pytest.MonkeyPatch) -> Iterator[InMemorySpanExporter]:
    """Collect spans in memory, without touching the program-wide provider."""
    memory, provider = InMemorySpanExporter(), TracerProvider()
    provider.add_span_processor(telemetry.CountModelCalls())
    provider.add_span_processor(SimpleSpanProcessor(memory))
    monkeypatch.setattr(telemetry, "_tracer", lambda: provider.get_tracer("test"))
    yield memory


def called(model: str = "gpt-4.1-mini-2025-04-14", tokens: tuple[int, int] = (1000, 100)) -> None:
    with telemetry.model_call("chat", "gpt-4.1-mini", "words v1") as span:
        telemetry.record_usage(span, model, *tokens)


def attributes(spans: InMemorySpanExporter, name: str) -> dict[str, Any]:
    return dict(next(s for s in spans.get_finished_spans() if s.name == name).attributes or {})


def test_prices_agree_with_the_settings() -> None:
    s = Settings(azure_endpoint="https://example.com", _env_file=None)  # type: ignore[call-arg]
    assert telemetry.PRICES["gpt-4.1-mini"] == (s.usd_per_m_input, s.usd_per_m_output)
    assert telemetry.PRICES["gpt-4o"] == (s.strong_usd_per_m_input, s.strong_usd_per_m_output)


@pytest.mark.parametrize(
    ("model", "usd"),
    [
        ("gpt-4.1-mini", 0.484 + 1.936),
        ("gpt-4.1-mini-2025-04-14", 0.484 + 1.936),
        ("gpt-4o-2024-11-20", 3.025 + 12.10),
        ("gpt-4o-mini", None),  # a different model, not a cheap gpt-4o
        ("some-new-model", None),
        ("", None),
    ],
)
def test_price(model: str, usd: float | None) -> None:
    got = telemetry.price(model, 1_000_000, 1_000_000)
    assert got == (None if usd is None else pytest.approx(usd))


def test_a_task_adds_up_its_calls(spans: InMemorySpanExporter) -> None:
    with telemetry.task("late_delivery", variant="single") as t:
        called()
        called()
        telemetry.add_cost(0.01)
    a = attributes(spans, "task late_delivery")
    assert a["meridian.model_calls"] == 2 and a["meridian.tokens_in"] == 2000
    assert a["meridian.cost_usd"] == pytest.approx(2 * (0.000484 + 0.0001936) + 0.01, abs=1e-6)
    assert a["meridian.prompts"] == "words v1" and a["meridian.variant"] == "single"
    assert t.outcome == a["meridian.outcome"] == "ok"


def test_the_summary_span_of_an_agent_is_not_counted_again(spans: InMemorySpanExporter) -> None:
    with telemetry.task("ops_question") as t, telemetry.model_call("invoke_agent", "m") as agent:
        called()
        telemetry.record_usage(agent, "gpt-4.1-mini", 1000, 100)
    assert (t.model_calls, t.tokens_in) == (1, 1000)


def test_a_model_without_a_price_is_reported_not_guessed(spans: InMemorySpanExporter) -> None:
    with telemetry.task("x") as t:
        called("brand-new-model")
    assert (t.usd, t.unpriced, t.tokens_in) == (0.0, 1, 1000)


def test_tasks_at_the_same_time_do_not_mix(spans: InMemorySpanExporter) -> None:
    async def one(calls: int) -> int:
        with telemetry.task("x") as t:
            for _ in range(calls):
                await asyncio.sleep(0)
                called()
        return t.model_calls

    async def all_of_them() -> list[int]:
        return list(await asyncio.gather(*(one(n) for n in (1, 2, 3))))

    assert asyncio.run(all_of_them()) == [1, 2, 3]


def test_calls_made_by_workers_inside_a_task_are_counted(spans: InMemorySpanExporter) -> None:
    async def worker() -> None:
        called()

    async def run() -> int:
        with telemetry.task("x") as t:
            await asyncio.gather(*(worker() for _ in range(3)))
        return t.model_calls

    assert asyncio.run(run()) == 3


def test_a_task_inside_a_task_counts_in_both(spans: InMemorySpanExporter) -> None:
    with telemetry.task("outer") as outer:
        called()
        with telemetry.task("inner") as inner:
            called()
    assert (outer.model_calls, inner.model_calls) == (2, 1)


def test_an_error_keeps_its_type_and_loses_its_message(spans: InMemorySpanExporter) -> None:
    secret = "what does Dana Smith earn?"
    with pytest.raises(ValueError), telemetry.task("x"), telemetry.model_call("chat", "m"):
        raise ValueError(secret)
    for span in spans.get_finished_spans():
        assert (span.attributes or {})["error.type"] == "ValueError"
        assert secret not in span.to_json()
    assert attributes(spans, "task x")["meridian.outcome"] == "error"


def test_a_library_cannot_leak_an_error_message_or_stack_trace() -> None:
    """Found live: the MCP client recorded a full stack trace on its own span."""
    memory, provider = InMemorySpanExporter(), TracerProvider()
    provider.add_span_processor(telemetry.DropErrorText())  # first, as in setup()
    provider.add_span_processor(SimpleSpanProcessor(memory))
    secret = "what does Dana Smith earn?"
    with (
        pytest.raises(ValueError),
        provider.get_tracer("a library").start_as_current_span("call", attributes={"kept": "yes"}),
    ):
        raise ValueError(secret)
    provider.get_tracer("a library").start_span("fine").end()
    ours = provider.get_tracer("ours").start_span("ours")
    telemetry.fail(ours, TimeoutError(secret))
    ours.end()
    failed, fine, own = memory.get_finished_spans()
    assert secret not in failed.to_json() and "Traceback" not in failed.to_json()
    assert failed.attributes == {
        "kept": "yes",
        "error.type": "ValueError",
        "meridian.error": "ValueError",
    }
    assert failed.status.status_code == StatusCode.ERROR
    assert dict(fine.attributes or {}) == {}
    assert (own.attributes or {})["meridian.error"] == "TimeoutError"


def test_prompt_version_is_found_from_the_text_we_send() -> None:
    prompt = load_prompt("knowledge-grounded.system", 7)
    assert label_of(prompt.text) == "knowledge-grounded.system v7"
    assert label_of(prompt.text + "\nCorrection: cite a source.") == prompt.label
    assert label_of("some other text") == ""


def test_nothing_is_set_up_without_a_destination(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("APPLICATIONINSIGHTS_CONNECTION_STRING", raising=False)
    monkeypatch.delenv("MERIDIAN_TRACE_FILE", raising=False)
    monkeypatch.setattr(telemetry, "_done", False)
    assert telemetry.setup("test") is False


def test_spans_can_go_to_a_file(tmp_path: Path) -> None:
    provider = TracerProvider()
    provider.add_span_processor(telemetry.WriteToFile(tmp_path / "t" / "trace.jsonl"))
    with provider.get_tracer("test").start_as_current_span("a"):
        provider.get_tracer("test").start_span("b").end()
    b, a = (json.loads(x) for x in (tmp_path / "t" / "trace.jsonl").open(encoding="utf-8"))
    assert (b["name"], a["name"]) == ("b", "a") and b["parent"] == a["span"]
    assert trace.get_tracer_provider() is not provider


def test_a_question_to_the_real_service_is_traced_without_its_text(tmp_path: Path) -> None:
    """In a program of its own, because telemetry is set up once per program. The model is faked
    at the network, so our real client and FastAPI's own spans are in the trace."""
    out = tmp_path / "trace.jsonl"
    code = """
import httpx, openai
from fastapi.testclient import TestClient
from pydantic import SecretStr
from services.knowledge.app import create_app
from services.knowledge.llm import FoundryChatClient
from services.knowledge.settings import Settings
from tests.unit.auth_fakes import AUTH, AcceptTestToken, FakeSearchTokens
from tests.unit.test_grounded import FakeRetriever, src

reply = {"id": "1", "object": "chat.completion", "created": 1, "model": "gpt-4.1-mini-2025-04-14",
         "choices": [{"index": 0, "finish_reason": "stop",
                      "message": {"role": "assistant", "content": "ANSWER 14 days [S1]."}}],
         "usage": {"prompt_tokens": 1000, "completion_tokens": 100, "total_tokens": 1100}}
s = Settings(azure_endpoint="https://example.com", dev_access_token=SecretStr("t"), _env_file=None)
llm = FoundryChatClient(s)
llm._client = openai.AsyncOpenAI(api_key="t", base_url="https://example.com", http_client=
    httpx.AsyncClient(transport=httpx.MockTransport(lambda r: httpx.Response(200, json=reply))))
app = create_app(client=llm, settings=s, retriever=FakeRetriever([src("S1")]),
                 authenticator=AcceptTestToken(), search_tokens=FakeSearchTokens())
with TestClient(app, headers=AUTH) as c:
    r = c.post("/knowledge/ask", json={"question": "SECRET question about Dana Smith?"})
    assert r.status_code == 200, r.text
    c.get("/health")
"""
    env = {**os.environ, "MERIDIAN_TRACE_FILE": str(out), "PYTHONPATH": "."}
    env.pop("APPLICATIONINSIGHTS_CONNECTION_STRING", None)
    done = subprocess.run([sys.executable, "-c", code], env=env, capture_output=True, text=True)
    assert done.returncode == 0, done.stderr
    raw = out.read_text(encoding="utf-8")
    for private in ("SECRET", "Dana", "ANSWER", "14 days", "user-oid-1", "test-user-token"):
        assert private not in raw
    rows = {r["name"]: r for r in map(json.loads, raw.splitlines())}
    web, whole, call = (
        rows["POST /knowledge/ask"], rows["task document_question"], rows["chat gpt-4.1-mini"]
    )  # fmt: skip
    assert whole["parent"] == web["span"] and call["parent"] == whole["span"]
    assert whole["attributes"]["meridian.cost_usd"] == pytest.approx(0.000678, abs=1e-6)
    assert call["attributes"]["meridian.prompt"] == "knowledge-grounded.system v7"
    assert not any("health" in name for name in rows)
