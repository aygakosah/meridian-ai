"""Settings for the ops agent. Environment variables prefixed OPS_."""

from pydantic_settings import BaseSettings, SettingsConfigDict


class OpsSettings(BaseSettings):
    model_config = SettingsConfigDict(env_prefix="OPS_", extra="ignore")

    azure_endpoint: str = "https://ais-meridian-dev-6600.cognitiveservices.azure.com"
    deployment: str = "gpt-4.1-mini"

    mcp_url: str = "https://ca-erp-mcp-dev.yellowsea-0828fddc.uksouth.azurecontainerapps.io/mcp"
    mcp_client_id: str = "88a70744-8071-4e7c-bbe2-ddd140a666f6"  # audience of Erp.Read tokens

    prompt_id: str = "ops-agent.system"
    prompt_version: int = 2  # 22 Dec: 24 of 24 on the live eval, cleaning alone does less

    # Loop limits: an agent that keeps calling tools is a cost and latency bug.
    max_tool_calls: int = 6
    max_seconds: float = 60
    # 45 s, not 15: the MCP server scales to zero and its cold start took longer than 15 s
    # (16 Dec). Keeping one replica warm would cost money; waiting costs nothing.
    tool_timeout_seconds: int = 45
