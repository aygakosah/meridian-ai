# The web page (web/): one React app over the four services.
#
#   browser ──sign in──▶ Entra ──a token for each service──▶ knowledge, ops agent, invoices, late deliveries
#
# Static files only: no server, no secrets, no data. Every service checks the person's token itself.
# Cost: £0 (Static Web Apps Free plan).
#
# One-off per subscription: `az provider register --namespace Microsoft.Web`.
# After the first apply, once: gh variable set WEB_CONFIG --body "$(terraform output -raw web_config)"

locals {
  web_origin = "https://${azurerm_static_web_app.web.default_host_name}"

  # The services the page may call, and the one permission it asks for on each.
  web_apis = {
    knowledge = {
      url      = "https://${try(azurerm_container_app.knowledge[0].ingress[0].fqdn, "")}"
      client   = azuread_application.knowledge.client_id
      scope    = "Knowledge.Ask"
      scope_id = local.ask_scope_id
      sp       = azuread_service_principal.knowledge.object_id
    }
    ops = {
      url      = "https://${local.ops_agent_app_name}.${azurerm_container_app_environment.dev.default_domain}"
      client   = azuread_application.ops_agent.client_id
      scope    = "Ops.Ask"
      scope_id = local.ops_ask_scope_id
      sp       = azuread_service_principal.ops_agent.object_id
    }
    invoices = {
      url      = "https://${local.ap_app_name}.${azurerm_container_app_environment.dev.default_domain}"
      client   = azuread_application.ap.client_id
      scope    = "Invoices.Approve"
      scope_id = local.ap_approve_scope_id
      sp       = azuread_service_principal.ap.object_id
    }
    late = {
      url      = "https://${local.late_app_name}.${azurerm_container_app_environment.dev.default_domain}"
      client   = azuread_application.late.client_id
      scope    = "Deliveries.Manage"
      scope_id = local.late_manage_scope_id
      sp       = azuread_service_principal.late.object_id
    }
  }
}

resource "azurerm_static_web_app" "web" {
  name                = "stapp-meridian-dev"
  resource_group_name = azurerm_resource_group.dev.name
  # Not offered in the UK, and West Europe refuses new customers (28 Dec 2026). Only the page's own
  # files live here: the browser sends data straight to the services in UK South.
  location                     = "eastus2"
  sku_tier                     = "Free"
  sku_size                     = "Free"
  preview_environments_enabled = false
  tags                         = local.tags

  # The publish workflow writes these two on every run. Without this, each plan would clear them.
  lifecycle {
    ignore_changes = [repository_branch, repository_url]
  }
}

# --- Sign-in ----------------------------------------------------------------------------------

resource "azuread_application" "web" {
  display_name     = "meridian-web-dev"
  sign_in_audience = "AzureADMyOrg"

  single_page_application { # authorization code + PKCE: a browser can't keep a secret, so it has none
    redirect_uris = ["${local.web_origin}/"]
  }

  dynamic "required_resource_access" {
    for_each = local.web_apis
    content {
      resource_app_id = required_resource_access.value.client
      resource_access {
        id   = required_resource_access.value.scope_id
        type = "Scope"
      }
    }
  }
}

resource "azuread_service_principal" "web" {
  client_id                    = azuread_application.web.client_id
  app_role_assignment_required = true # Helen's condition 1: assigned users only
}

resource "azuread_app_role_assignment" "web_me" {
  app_role_id         = local.default_access_role
  principal_object_id = data.azuread_client_config.current.object_id
  resource_object_id  = azuread_service_principal.web.object_id
}

# Admin consent, once for the tenant, for these four permissions only.
resource "azuread_service_principal_delegated_permission_grant" "web" {
  for_each = local.web_apis

  service_principal_object_id          = azuread_service_principal.web.object_id
  resource_service_principal_object_id = each.value.sp
  claim_values                         = [each.value.scope]
}

# --- GitHub may publish the page --------------------------------------------------------------
# Static Web Apps takes a deployment token. GitHub reads it at deploy time with its own identity,
# so no long-lived secret is stored there. The role can only do that, and it is granted on this one
# app only (the assignment below).

resource "azurerm_role_definition" "web_deployer" {
  name        = "Meridian web deployer (dev)"
  scope       = azurerm_resource_group.dev.id # the smallest place a custom role can be stored
  description = "Read a static web app's deployment token."
  permissions {
    actions = ["Microsoft.Web/staticSites/read", "Microsoft.Web/staticSites/listSecrets/action"]
  }
  assignable_scopes = [azurerm_resource_group.dev.id]
}

resource "azurerm_role_assignment" "github_web_deploy" {
  scope              = azurerm_static_web_app.web.id
  role_definition_id = azurerm_role_definition.web_deployer.role_definition_resource_id
  principal_id       = data.azurerm_user_assigned_identity.github.principal_id
  principal_type     = "ServicePrincipal"
}

output "web_url" {
  value = local.web_origin
}

output "web_config" {
  description = "What the page needs to know. Addresses and ids, no secrets: any visitor can read them."
  value = jsonencode({
    tenantId = local.tenant_id
    clientId = azuread_application.web.client_id
    apis     = { for k, a in local.web_apis : k => { url = a.url, scope = "api://${a.client}/${a.scope}" } }
  })
}
