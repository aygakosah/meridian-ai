"""Settings and database sign-in for the AP services. No passwords: an Entra token is used."""

from __future__ import annotations

from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from azure.core.credentials_async import AsyncTokenCredential
from pydantic_settings import BaseSettings, SettingsConfigDict

from services.ap.note import NOTE_MAX_TOKENS
from services.ap.store import Conn
from services.knowledge.llm import FoundryChatClient
from services.knowledge.settings import Settings
from services.pg import connect_as


class ApSettings(BaseSettings):
    """From AP_ environment variables."""

    model_config = SettingsConfigDict(env_prefix="AP_")

    db_host: str
    db_user: str
    db_name: str = "erp"
    servicebus: str  # sb-....servicebus.windows.net
    queue: str = "ap-posting"
    auth_tenant_id: str = ""  # approval API only
    auth_client_id: str = ""
    auth_scope: str = "Invoices.Approve"
    azure_endpoint: str = ""  # reading PDFs, PO suggestions and notes
    deployment: str = "gpt-4.1-mini"
    uploads_per_hour: int = 20  # for one person: each costs about 1p


@asynccontextmanager
async def connect(s: ApSettings, credential: AsyncTokenCredential) -> AsyncIterator[Conn]:
    async with connect_as("ap_service", s.db_host, s.db_name, s.db_user, credential) as conn:
        yield conn


def open_llm(s: ApSettings) -> FoundryChatClient:
    return FoundryChatClient(
        Settings(
            azure_endpoint=s.azure_endpoint,
            deployment=s.deployment,
            structured_max_output_tokens=NOTE_MAX_TOKENS,
        )
    )
