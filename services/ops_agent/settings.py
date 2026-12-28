"""Settings for the ops agent. Environment variables prefixed OPS_."""

from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict


class OpsSettings(BaseSettings):
    model_config = SettingsConfigDict(env_prefix="OPS_", extra="ignore")

    azure_endpoint: str = "https://ais-meridian-dev-6600.cognitiveservices.azure.com"
    deployment: str = "gpt-4.1-mini"

    mcp_url: str = "https://ca-erp-mcp-dev.yellowsea-0828fddc.uksouth.azurecontainerapps.io/mcp"
    mcp_client_id: str = "88a70744-8071-4e7c-bbe2-ddd140a666f6"  # audience of Erp.Read tokens

    prompt_id: str = "ops-agent.system"
    prompt_version: int = 3
    # A company's own imported orders: their own prompt, and their own address on the same server.
    imported_prompt_id: str = "ops-agent-imported.system"
    imported_prompt_version: int = 1

    @property
    def imported_mcp_url(self) -> str:
        return self.mcp_url.removesuffix("/mcp") + "/trial/mcp"

    # Loop limits: an agent that keeps calling tools is a cost and latency bug.
    max_tool_calls: int = 6
    max_seconds: float = 60
    # 45 s, not 15: the MCP server scales to zero and its cold start took longer than 15 s
    # (16 Dec). Keeping one replica warm would cost money; waiting costs nothing.
    tool_timeout_seconds: int = 45

    # The web service (app.py). Without these settings /ask answers 503, never "no sign-in".
    auth_tenant_id: str | None = None
    auth_client_id: str | None = None  # the ops agent's app registration
    auth_scope: str = "Ops.Ask"
    managed_identity_client_id: str | None = Field(default=None, validation_alias="AZURE_CLIENT_ID")
    questions_per_hour: int = 30  # per person
    request_seconds: float = 180  # Container Apps cuts a request off at 240 s; answer before that
