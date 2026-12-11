"""Configuration from environment variables (or a local, git-ignored .env file).

No secrets live here: authentication is Entra ID, so the endpoint is the only address needed.
"""

from pydantic import Field, SecretStr
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_prefix="KA_", env_file=".env", extra="ignore")

    # e.g. https://ais-meridian-dev-6600.cognitiveservices.azure.com
    azure_endpoint: str
    deployment: str = "gpt-4.1-mini"  # small model: default route and triage
    strong_deployment: str = "gpt-4o"  # router's "strong" route (UK regional, ADR-002)
    # Off since ADR-002 evidence update 2: routing matched gpt-4.1-mini's quality at 3x the
    # cost across 3 eval runs. Kept behind a flag to re-test if the golden set changes.
    router_enabled: bool = False
    prompt_id: str = "knowledge-assistant.system"
    prompt_version: int = 3  # v3: 99% over 3 eval runs on gpt-4.1-mini with the guard (ADR-002)
    triage_prompt_id: str = "ticket-triage.system"
    triage_prompt_version: int = 3  # bump only after the eval passes on the new version
    timeout_seconds: float = 30.0
    max_output_tokens: int = 800
    # Triage replies are ~80 tokens. Azure counts max_tokens against the TPM limit when it
    # admits a request, so a tight cap lets more requests through the same quota.
    structured_max_output_tokens: int = 300

    # RAG (Week 4). e.g. https://srch-meridian-dev-6600.search.windows.net (terraform output)
    search_endpoint: str | None = None
    search_index: str = "meridian-docs-heading"  # the chunking strategy the eval picks
    embedding_deployment: str = "text-embedding-3-large"
    embedding_dimensions: int = 1024  # cut from 3,072: Free tier index is 50 MB
    top_k: int = 5  # heading index: recall@5 = 100% on the retrieval eval (2026-12-06)
    grounded_prompt_id: str = "knowledge-grounded.system"
    grounded_prompt_version: int = 3  # v3: fixes ret-023 (neighbouring-situation answer)
    # Agentic RAG (Week 5, pattern 4): plan 1-3 searches per question. Off until the multi-hop
    # eval shows it helps without hurting single-hop questions (evals/run_multihop.py).
    agentic_retrieval: bool = False
    planner_prompt_id: str = "knowledge-planner.system"
    planner_prompt_version: int = 1
    agentic_max_sources: int = 8  # merged sources sent to the answer prompt

    # Sign-in (Week 5, infra/envs/dev/auth.tf). Unset = protected endpoints answer 503: they
    # never fall back to "no sign-in".
    auth_tenant_id: str | None = None
    auth_client_id: str | None = None  # the knowledge API app registration
    auth_scope: str = "Knowledge.Ask"
    # The Container App's user-assigned identity; also read by DefaultAzureCredential.
    managed_identity_client_id: str | None = Field(default=None, validation_alias="AZURE_CLIENT_ID")
    # Ingestion only: audience label -> Entra group id, e.g. KA_GROUP_IDS from
    # `terraform output -json group_ids`. "all" needs no mapping.
    group_ids: dict[str, str] = {}

    # LOCAL DOCKER ONLY. A container can't reuse your Windows `az login`, so you may pass a
    # short-lived Entra access token (expires in ~1 hour). Never set this in Azure: there the
    # managed identity is used. SecretStr stops it appearing in logs or error messages.
    dev_access_token: SecretStr | None = None

    # USD per 1M tokens: UK South *regional* (Standard) list prices from the Azure retail
    # prices API, 2026-12-05. Regional costs ~21% more than Global. Recheck when prices change.
    usd_per_m_input: float = 0.484  # gpt-4.1-mini
    usd_per_m_output: float = 1.936
    strong_usd_per_m_input: float = 3.025  # gpt-4o 2024-11-20
    strong_usd_per_m_output: float = 12.10
