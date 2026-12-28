# Late supplier deliveries, deployed (services/disruption/app.py).
#
#   coordinator ──▶ API (ca-late-dev) ──▶ ERP views (read) + late.cases (plans, notes)
#                                   └──▶ model: words only. Code shares out the stock.
#
# Cost: £0 when idle. About 0.3p of tokens per plan.
#
# After the first apply, once: uv run python -m data.late.grant_app --role id-meridian-late-dev

locals {
  late_manage_scope_id = "c3e1d6b2-8f47-4d0a-b7c9-5e2a90d41f36" # fixed so the scope id never changes between applies
  late_app_name        = "ca-late-dev"
  late_env = {
    LATE_DB_HOST        = azurerm_postgresql_flexible_server.erp.fqdn
    LATE_DB_USER        = azurerm_user_assigned_identity.late.name
    LATE_AZURE_ENDPOINT = "https://${azurerm_cognitive_account.foundry.custom_subdomain_name}.cognitiveservices.azure.com"
    LATE_AUTH_TENANT_ID = local.tenant_id
    LATE_AUTH_CLIENT_ID = azuread_application.late.client_id
    AZURE_CLIENT_ID     = azurerm_user_assigned_identity.late.client_id
    WEB_ORIGINS         = local.web_origin # the only page that may call this from a browser (web.tf)
    # Not a secret: the resource only accepts Entra identities.
    APPLICATIONINSIGHTS_CONNECTION_STRING = azurerm_application_insights.dev.connection_string
  }
}

# --- The identity it runs as ------------------------------------------------------------------

resource "azurerm_user_assigned_identity" "late" {
  name                = "id-meridian-late-dev"
  resource_group_name = azurerm_resource_group.dev.name
  location            = local.location
  tags                = local.tags
}

resource "azurerm_role_assignment" "late" {
  for_each = {
    acr_pull  = { scope = azurerm_container_registry.acr.id, role = "AcrPull" }
    models    = { scope = azurerm_cognitive_account.foundry.id, role = "Cognitive Services OpenAI User" }
    telemetry = { scope = azurerm_application_insights.dev.id, role = "Monitoring Metrics Publisher" }
  }
  scope                = each.value.scope
  role_definition_name = each.value.role
  principal_id         = azurerm_user_assigned_identity.late.principal_id
  principal_type       = "ServicePrincipal"
}

# --- App registration: who may use it ---------------------------------------------------------

resource "azuread_application" "late" {
  display_name     = "meridian-late-dev"
  sign_in_audience = "AzureADMyOrg"

  api {
    requested_access_token_version = 2

    oauth2_permission_scope {
      id                         = local.late_manage_scope_id
      value                      = "Deliveries.Manage"
      type                       = "User"
      enabled                    = true
      admin_consent_display_name = "Handle Meridian late deliveries"
      admin_consent_description  = "See late supplier deliveries, draft plans for them and approve those plans, as the signed-in user."
      user_consent_display_name  = "Handle Meridian late deliveries"
      user_consent_description   = "See late supplier deliveries, draft plans for them and approve those plans."
    }
  }

  lifecycle {
    ignore_changes = [identifier_uris]
  }
}

resource "azuread_application_identifier_uri" "late" {
  application_id = azuread_application.late.id
  identifier_uri = "api://${azuread_application.late.client_id}"
}

# Lets you test with an az CLI token, as with the other APIs.
resource "azuread_application_pre_authorized" "late_azure_cli" {
  application_id       = azuread_application.late.id
  authorized_client_id = local.azure_cli_client_id
  permission_ids       = [local.late_manage_scope_id]
}

resource "azuread_service_principal" "late" {
  client_id                    = azuread_application.late.client_id
  app_role_assignment_required = true # Helen's condition 1: assigned users only
}

resource "azuread_app_role_assignment" "late_me" {
  app_role_id         = local.default_access_role
  principal_object_id = data.azuread_client_config.current.object_id
  resource_object_id  = azuread_service_principal.late.object_id
}

# --- The API ----------------------------------------------------------------------------------

resource "azurerm_container_app" "late" {
  count = var.create_app ? 1 : 0

  name                         = local.late_app_name
  resource_group_name          = azurerm_resource_group.dev.name
  container_app_environment_id = azurerm_container_app_environment.dev.id
  revision_mode                = "Single"
  workload_profile_name        = "Consumption"
  tags                         = local.tags

  identity {
    type         = "UserAssigned"
    identity_ids = [azurerm_user_assigned_identity.late.id]
  }

  registry {
    server   = azurerm_container_registry.acr.login_server
    identity = azurerm_user_assigned_identity.late.id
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
    max_replicas = 1 # the per-person plan limit is held in memory: one copy only

    container {
      name = "late"
      # First image only: whatever the knowledge app runs now, so apply this AFTER the pull request
      # with services/disruption/app.py is merged and deployed. CI deploys every later image.
      image   = azurerm_container_app.knowledge[0].template[0].container[0].image
      command = ["uvicorn"]
      args    = ["services.disruption.app:app", "--host", "0.0.0.0", "--port", "8000"]
      cpu     = 0.5
      memory  = "1Gi"

      dynamic "env" {
        for_each = local.late_env
        content {
          name  = env.key
          value = env.value
        }
      }
    }
  }

  lifecycle {
    ignore_changes = [template[0].container[0].image]
  }

  depends_on = [azurerm_role_assignment.late]
}

# --- GitHub may deploy new images to it, nothing else --------------------------------------

resource "azurerm_role_assignment" "github_late_deploy" {
  count = var.create_app ? 1 : 0

  scope                = azurerm_container_app.late[0].id
  role_definition_name = "Container Apps Contributor"
  principal_id         = data.azurerm_user_assigned_identity.github.principal_id
  principal_type       = "ServicePrincipal"
}

output "late_url" {
  value = "https://${local.late_app_name}.${azurerm_container_app_environment.dev.default_domain}"
}

output "late_client_id" {
  description = "Get a token with: az account get-access-token --scope api://<this>/Deliveries.Manage"
  value       = azuread_application.late.client_id
}
