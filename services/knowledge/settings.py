"""Configuration from environment variables (or a local, git-ignored .env file).

No secrets live here: authentication is Entra ID, so the endpoint is the only address needed.
"""

from pydantic import SecretStr
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_prefix="KA_", env_file=".env", extra="ignore")

    # e.g. https://ais-meridian-dev-6600.cognitiveservices.azure.com
    azure_endpoint: str
    deployment: str = "gpt-4.1-mini"
    prompt_id: str = "knowledge-assistant.system"
    prompt_version: int = 1
    triage_prompt_id: str = "ticket-triage.system"
    triage_prompt_version: int = 3  # bump only after the eval passes on the new version
    timeout_seconds: float = 30.0
    max_output_tokens: int = 800
    # Triage replies are ~80 tokens. Azure counts max_tokens against the TPM limit when it
    # admits a request, so a tight cap lets more requests through the same quota.
    structured_max_output_tokens: int = 300

    # LOCAL DOCKER ONLY. A container can't reuse your Windows `az login`, so you may pass a
    # short-lived Entra access token (expires in ~1 hour). Never set this in Azure: there the
    # managed identity is used. SecretStr stops it appearing in logs or error messages.
    dev_access_token: SecretStr | None = None

    # USD per 1M tokens. These are approximate list prices for gpt-4.1-mini; check the Azure
    # pricing page for your region and deployment type, and update them if they differ.
    usd_per_m_input: float = 0.40
    usd_per_m_output: float = 1.60
