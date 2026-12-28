"""Settings for the ERP MCP server. All from environment variables prefixed ERP_."""

from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict


class ErpSettings(BaseSettings):
    model_config = SettingsConfigDict(env_prefix="ERP_", extra="ignore")

    db_host: str = "psql-meridian-dev-6600.postgres.database.azure.com"
    db_name: str = "erp"
    trial_db_name: str = "trial"  # a company's own imported orders (imported.py)
    # The Postgres login: your UPN locally, the managed identity's name when deployed.
    db_user: str
    db_role: str = "erp_reader"  # every query runs as this role, whatever the login can do
    statement_timeout_ms: int = 5000

    auth_tenant_id: str | None = None
    auth_client_id: str | None = None  # the ERP MCP app registration
    auth_scope: str = "Erp.Read"
    public_url: str = "http://localhost:8001"  # where clients reach this server

    tools_prompt: str = "erp-tools.v2"
    managed_identity_client_id: str | None = Field(default=None, validation_alias="AZURE_CLIENT_ID")
