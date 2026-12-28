"""ASGI entry point:  uvicorn services.erp_mcp.app:app --port 8001

Refuses to start without sign-in settings: there is no unauthenticated mode for HTTP.
"""

import logging
from urllib.parse import urlparse

from azure.identity.aio import DefaultAzureCredential
from mcp.server.transport_security import TransportSecuritySettings

from services.erp_mcp.db import ErpDb
from services.erp_mcp.imported import PATH, build_imported_server
from services.erp_mcp.server import EntraMcpVerifier, auth_settings, build_server, combine
from services.erp_mcp.settings import ErpSettings
from services.knowledge.auth import EntraTokenValidator

logging.basicConfig(level=logging.INFO)

settings = ErpSettings()  # type: ignore[call-arg]  # values come from ERP_* env vars
if not (settings.auth_tenant_id and settings.auth_client_id):
    raise RuntimeError("ERP_AUTH_TENANT_ID and ERP_AUTH_CLIENT_ID are required")

credential = DefaultAzureCredential(managed_identity_client_id=settings.managed_identity_client_id)
validator = EntraTokenValidator(
    settings.auth_tenant_id, settings.auth_client_id, settings.auth_scope
)
verifier = EntraMcpVerifier(validator, settings.auth_scope)
server = build_server(
    ErpDb(settings, credential),
    tools_prompt=settings.tools_prompt,
    auth=auth_settings(settings.auth_tenant_id, settings.public_url, settings.auth_scope),
    verifier=verifier,
)
# A company's own imported orders: another database, another address, the same sign-in.
imported = build_imported_server(
    ErpDb(settings.model_copy(update={"db_name": settings.trial_db_name}), credential),
    auth=auth_settings(settings.auth_tenant_id, settings.public_url, settings.auth_scope, PATH),
    verifier=verifier,
)
security = TransportSecuritySettings(
    allowed_hosts=[urlparse(settings.public_url).netloc], allowed_origins=[]
)
app = combine(
    *(
        s.streamable_http_app(
            streamable_http_path=path,
            stateless_http=True,
            json_response=True,
            transport_security=security,
        )
        for s, path in ((server, "/mcp"), (imported, PATH))
    )
)
