# Week 6 step 2b: the ERP MCP server (services/erp_mcp/), deployed as its own Container App.
#
# Same image as the knowledge service, different start command: one build, one image to scan.
# Cost: Container Apps Consumption with min_replicas = 0, so £0 when idle (within the free grant).
# The database login for the app's identity is made in SQL, not here: see data/erp/grant_app.py.

locals {
  erp_read_scope_id = "353b7e5a-7117-412a-8a1f-f3e97ca808b7" # fixed so the scope id never changes between applies
  erp_mcp_app_name  = "ca-erp-mcp-dev"
  erp_mcp_url       = "https://${local.erp_mcp_app_name}.${azurerm_container_app_environment.dev.default_domain}"
}

# --- Identity the MCP server runs as (and signs in to Postgres with) --------------------------

resource "azurerm_user_assigned_identity" "erp_mcp" {
  name                = "id-meridian-erp-mcp-dev"
  resource_group_name = azurerm_resource_group.dev.name
  location            = local.location
  tags                = local.tags
}

resource "azurerm_role_assignment" "erp_mcp_acr_pull" {
  scope                = azurerm_container_registry.acr.id
  role_definition_name = "AcrPull"
  principal_id         = azurerm_user_assigned_identity.erp_mcp.principal_id
  principal_type       = "ServicePrincipal"
}

# --- App registration: who may call the MCP server --------------------------------------------

resource "azuread_application" "erp_mcp" {
  display_name     = "meridian-erp-mcp-dev"
  sign_in_audience = "AzureADMyOrg"

  api {
    requested_access_token_version = 2

    oauth2_permission_scope {
      id                         = local.erp_read_scope_id
      value                      = "Erp.Read"
      type                       = "User"
      enabled                    = true
      admin_consent_display_name = "Read Meridian ERP reports"
      admin_consent_description  = "Read order, delivery and supplier reports through the ERP tools, as the signed-in user."
      user_consent_display_name  = "Read Meridian ERP reports"
      user_consent_description   = "Read order, delivery and supplier reports through the ERP tools."
    }
  }

  lifecycle {
    ignore_changes = [identifier_uris]
  }
}

resource "azuread_application_identifier_uri" "erp_mcp" {
  application_id = azuread_application.erp_mcp.id
  identifier_uri = "api://${azuread_application.erp_mcp.client_id}"
}

# Lets you test with an az CLI token (as with the knowledge API). The ops agent gets its own
# pre-authorisation in step 3.
resource "azuread_application_pre_authorized" "erp_mcp_azure_cli" {
  application_id       = azuread_application.erp_mcp.id
  authorized_client_id = local.azure_cli_client_id
  permission_ids       = [local.erp_read_scope_id]
}

resource "azuread_service_principal" "erp_mcp" {
  client_id                    = azuread_application.erp_mcp.client_id
  app_role_assignment_required = true # same rule as Helen's condition 1: assigned users only
}

resource "azuread_app_role_assignment" "erp_mcp_me" {
  app_role_id         = local.default_access_role
  principal_object_id = data.azuread_client_config.current.object_id
  resource_object_id  = azuread_service_principal.erp_mcp.object_id
}

# --- The Container App ---------------------------------------------------------------------

resource "azurerm_container_app" "erp_mcp" {
  count = var.create_app ? 1 : 0

  name                         = local.erp_mcp_app_name
  resource_group_name          = azurerm_resource_group.dev.name
  container_app_environment_id = azurerm_container_app_environment.dev.id
  revision_mode                = "Single"
  workload_profile_name        = "Consumption"
  tags                         = local.tags

  identity {
    type         = "UserAssigned"
    identity_ids = [azurerm_user_assigned_identity.erp_mcp.id]
  }

  registry {
    server   = azurerm_container_registry.acr.login_server
    identity = azurerm_user_assigned_identity.erp_mcp.id
  }

  ingress {
    external_enabled = true # the ops agent will call it; every request still needs a token
    target_port      = 8000
    traffic_weight {
      latest_revision = true
      percentage      = 100
    }
  }

  template {
    min_replicas = 0
    max_replicas = 1

    container {
      name = "erp-mcp"
      # First image only: the build from the merge of PR #46, the first one containing the
      # MCP server. CI deploys every later image (ignore_changes below).
      image   = "${azurerm_container_registry.acr.login_server}/knowledge:7aa2f82c479c2055250cb4a62c50a8ddb5411855"
      command = ["uvicorn"]
      args    = ["services.erp_mcp.app:app", "--host", "0.0.0.0", "--port", "8000", "--proxy-headers"]
      cpu     = 0.25
      memory  = "0.5Gi"

      env {
        name  = "ERP_DB_HOST"
        value = azurerm_postgresql_flexible_server.erp.fqdn
      }
      env {
        # The Postgres login is the identity's name (created by data/erp/grant_app.py).
        name  = "ERP_DB_USER"
        value = azurerm_user_assigned_identity.erp_mcp.name
      }
      env {
        name  = "ERP_AUTH_TENANT_ID"
        value = local.tenant_id
      }
      env {
        name  = "ERP_AUTH_CLIENT_ID"
        value = azuread_application.erp_mcp.client_id
      }
      env {
        name  = "ERP_PUBLIC_URL"
        value = local.erp_mcp_url
      }
      env {
        name  = "AZURE_CLIENT_ID"
        value = azurerm_user_assigned_identity.erp_mcp.client_id
      }
    }
  }

  lifecycle {
    ignore_changes = [template[0].container[0].image]
  }

  depends_on = [azurerm_role_assignment.erp_mcp_acr_pull]
}

resource "azurerm_role_assignment" "github_erp_mcp_deploy" {
  count = var.create_app ? 1 : 0

  scope                = azurerm_container_app.erp_mcp[0].id
  role_definition_name = "Container Apps Contributor"
  principal_id         = data.azurerm_user_assigned_identity.github.principal_id
  principal_type       = "ServicePrincipal"
}

output "erp_mcp_url" {
  value = local.erp_mcp_url
}

output "erp_mcp_client_id" {
  description = "Audience for tokens to the ERP MCP server: az account get-access-token --scope api://<this>/Erp.Read"
  value       = azuread_application.erp_mcp.client_id
}

output "erp_mcp_identity_name" {
  value = azurerm_user_assigned_identity.erp_mcp.name
}
