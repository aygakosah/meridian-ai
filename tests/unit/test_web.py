"""Only our own page may call the services from a browser."""

from collections.abc import Callable

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from services.ap.app import create_app as invoices
from services.disruption.app import create_app as late
from services.knowledge.app import create_app as knowledge
from services.ops_agent.app import create_app as ops

OURS = "https://ours.example"
ASK = {"Access-Control-Request-Method": "POST", "Access-Control-Request-Headers": "authorization"}


@pytest.mark.parametrize("make", [invoices, late, knowledge, ops])
def test_only_our_page_may_call_from_a_browser(
    make: Callable[[], FastAPI], monkeypatch: pytest.MonkeyPatch
) -> None:
    def allowed(origin: str) -> str | None:
        # No `with`: the app is not started, so no Azure settings are needed.
        reply = TestClient(make()).options("/ask", headers=ASK | {"Origin": origin})
        return reply.headers.get("access-control-allow-origin")

    monkeypatch.delenv("WEB_ORIGINS", raising=False)
    assert allowed(OURS) is None
    monkeypatch.setenv("WEB_ORIGINS", OURS)
    assert allowed(OURS) == OURS
    assert allowed("https://ours.example.evil.test") is None
