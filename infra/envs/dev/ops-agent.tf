# The ops agent as a web service (services/ops_agent/app.py).
#
#   user ──token (Ops.Ask)──▶ ops agent ──OBO──▶ the same user's Erp.Read token ──▶ ERP MCP server
#
# It can call the model and nothing else in Azure as itself. ERP data is only ever read as the user.
# Same image as the other services, different start command.
# Cost: Consumption with min_replicas = 0, so £0 when idle. About 0.2p of tokens per question.

locals {
  ops_ask_scope_id   = "a597042c-8828-4477-abd8-cd99b51d949f" # fixed so the scope id never changes between applies
  ops_agent_app_name = "ca-ops-agent-dev"
}

# --- The identity it runs as ------------------------------------------------------------------

resource "azurerm_user_assigned_identity" "ops_agent" {
  name                = "id-meridian-ops-agent-dev"
  resource_group_name = azurerm_resource_group.dev.name
  location            = local.location
  tags                = local.tags
}

resource "azurerm_role_assignment" "ops_agent_acr_pull" {
  scope                = azurerm_container_registry.acr.id
  role_definition_name = "AcrPull"
  principal_id         = azurerm_user_assigned_identity.ops_agent.principal_id
  principal_type       = "ServicePrincipal"
}

resource "azurerm_role_assignment" "ops_agent_openai_user" {
  scope                = azurerm_cognitive_account.foundry.id
  role_definition_name = "Cognitive Services OpenAI User" # call models, no management
  principal_id         = azurerm_user_assigned_identity.ops_agent.principal_id
  principal_type       = "ServicePrincipal"
}

resource "azurerm_role_assignment" "telemetry_ops_agent" {
  scope                = azurerm_application_insights.dev.id
  role_definition_name = "Monitoring Metrics Publisher" # send traces, not read them
  principal_id         = azurerm_user_assigned_identity.ops_agent.principal_id
  principal_type       = "ServicePrincipal"
}

# --- App registration: who may ask ------------------------------------------------------------

resource "azuread_application" "ops_agent" {
  display_name     = "meridian-ops-agent-dev"
  sign_in_audience = "AzureADMyOrg"

  api {
    requested_access_token_version = 2

    oauth2_permission_scope {
      id                         = local.ops_ask_scope_id
      value                      = "Ops.Ask"
      type                       = "User"
      enabled                    = true
      admin_consent_display_name = "Ask the Meridian ops agent"
      admin_consent_description  = "Ask questions about orders and deliveries, answered from ERP data the signed-in user may read."
      user_consent_display_name  = "Ask the Meridian ops agent"
      user_consent_description   = "Ask questions about orders and deliveries you may read."
    }
  }

  # Delegated permission to call the ERP tools *as the user* (the OBO step).
  required_resource_access {
    resource_app_id = azuread_application.erp_mcp.client_id
    resource_access {
      id   = local.erp_read_scope_id
      type = "Scope"
    }
  }

  lifecycle {
    ignore_changes = [identifier_uris]
  }
}

resource "azuread_application_identifier_uri" "ops_agent" {
  application_id = azuread_application.ops_agent.id
  identifier_uri = "api://${azuread_application.ops_agent.client_id}"
}

# Lets you test with an az CLI token, as with the other two APIs.
resource "azuread_application_pre_authorized" "ops_agent_azure_cli" {
  application_id       = azuread_application.ops_agent.id
  authorized_client_id = local.azure_cli_client_id
  permission_ids       = [local.ops_ask_scope_id]
}

resource "azuread_service_principal" "ops_agent" {
  client_id                    = azuread_application.ops_agent.client_id
  app_role_assignment_required = true # Helen's condition 1: assigned users only
}

# Everyone who may ask must ALSO be assigned to the ERP app (erp-mcp.tf), or the exchange fails.
resource "azuread_app_role_assignment" "ops_agent_me" {
  app_role_id         = local.default_access_role
  principal_object_id = data.azuread_client_config.current.object_id
  resource_object_id  = azuread_service_principal.ops_agent.object_id
}

# Admin consent, once for the tenant, for this one permission only.
resource "azuread_service_principal_delegated_permission_grant" "ops_agent_erp" {
  service_principal_object_id          = azuread_service_principal.ops_agent.object_id
  resource_service_principal_object_id = azuread_service_principal.erp_mcp.object_id
  claim_values                         = ["Erp.Read"]
}

# The app proves who it is with its managed identity instead of a client secret.
resource "azuread_application_federated_identity_credential" "ops_agent_mi" {
  application_id = azuread_application.ops_agent.id
  display_name   = "ops-agent-container-app-mi"
  description    = "The ops agent Container App's user-assigned managed identity (no secrets)."
  audiences      = ["api://AzureADTokenExchange"]
  issuer         = "https://login.microsoftonline.com/${local.tenant_id}/v2.0"
  subject        = azurerm_user_assigned_identity.ops_agent.principal_id
}

# --- The Container App ------------------------------------------------------------------------

resource "azurerm_container_app" "ops_agent" {
  count = var.create_app ? 1 : 0

  name                         = local.ops_agent_app_name
  resource_group_name          = azurerm_resource_group.dev.name
  container_app_environment_id = azurerm_container_app_environment.dev.id
  revision_mode                = "Single"
  workload_profile_name        = "Consumption"
  tags                         = local.tags

  identity {
    type         = "UserAssigned"
    identity_ids = [azurerm_user_assigned_identity.ops_agent.id]
  }

  registry {
    server   = azurerm_container_registry.acr.login_server
    identity = azurerm_user_assigned_identity.ops_agent.id
  }

  ingress {
    external_enabled = true # every request except /health needs a token
    target_port      = 8000
    traffic_weight {
      latest_revision = true
      percentage      = 100
    }
  }

  template {
    min_replicas = 0
    max_replicas = 1 # the per-person question limit is held in memory: one copy only

    container {
      name = "ops-agent"
      # First image only: whatever the knowledge app runs now, so apply this AFTER the pull request
      # with services/ops_agent/app.py is merged and deployed. CI deploys every later image.
      image   = azurerm_container_app.knowledge[0].template[0].container[0].image
      command = ["uvicorn"]
      args    = ["services.ops_agent.app:app", "--host", "0.0.0.0", "--port", "8000"]
      cpu     = 0.5
      memory  = "1Gi"

      env {
        name  = "WEB_ORIGINS" # the only page that may call this from a browser (web.tf)
        value = local.web_origin
      }
      env {
        name  = "OPS_AZURE_ENDPOINT"
        value = "https://${azurerm_cognitive_account.foundry.custom_subdomain_name}.cognitiveservices.azure.com"
      }
      env {
        name  = "OPS_MCP_URL"
        value = "${local.erp_mcp_url}/mcp"
      }
      env {
        name  = "OPS_MCP_CLIENT_ID"
        value = azuread_application.erp_mcp.client_id
      }
      env {
        name  = "OPS_AUTH_TENANT_ID"
        value = local.tenant_id
      }
      env {
        name  = "OPS_AUTH_CLIENT_ID"
        value = azuread_application.ops_agent.client_id
      }
      env {
        name  = "AZURE_CLIENT_ID"
        value = azurerm_user_assigned_identity.ops_agent.client_id
      }
      env {
        # Not a secret: the resource only accepts Entra identities.
        name  = "APPLICATIONINSIGHTS_CONNECTION_STRING"
        value = azurerm_application_insights.dev.connection_string
      }
    }
  }

  lifecycle {
    ignore_changes = [template[0].container[0].image]
  }

  depends_on = [azurerm_role_assignment.ops_agent_acr_pull]
}

resource "azurerm_role_assignment" "github_ops_agent_deploy" {
  count = var.create_app ? 1 : 0

  scope                = azurerm_container_app.ops_agent[0].id
  role_definition_name = "Container Apps Contributor"
  principal_id         = data.azurerm_user_assigned_identity.github.principal_id
  principal_type       = "ServicePrincipal"
}

output "ops_agent_url" {
  value = "https://${local.ops_agent_app_name}.${azurerm_container_app_environment.dev.default_domain}"
}

output "ops_agent_client_id" {
  description = "Get a token with: az account get-access-token --scope api://<this>/Ops.Ask"
  value       = azuread_application.ops_agent.client_id
}
