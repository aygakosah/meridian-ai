# Week 5: sign-in and permission-aware retrieval (ADR-003, option B).
#
#   user ──token for our API──▶ knowledge app ──OBO──▶ token for Search (as the user) ──▶ AI Search
#                                      │                                                  trims to the
#                                      └─ proves it is the app with its managed identity   user's groups
#                                         (federated credential: no client secret anywhere)
#
# Everything here is free: Entra security groups, app registrations and consent grants cost £0.

data "azuread_client_config" "current" {}

locals {
  tenant_id = data.azuread_client_config.current.tenant_id
  # Microsoft's first-party "Azure Cognitive Search" app; its delegated scope is user_impersonation.
  search_app_client_id = "880da380-985e-4198-81b9-e05b1cc53158"
  # Azure CLI: pre-authorised so `az account get-access-token --scope ...` works for local testing.
  azure_cli_client_id = "04b07795-8ddb-461a-bbee-02f9e1bf7b46"
  # Fixed id for our one delegated scope (a UUID we chose; it must never change once in use).
  ask_scope_id = "e47112a4-8b26-47f6-b899-8af2419876bf"
}

# --- Groups that decide who may read restricted documents -------------------------------------
# Created by hand in the 10 Dec spike; adopted here (see imports.tf). Membership is NOT managed by
# Terraform: adding people to groups is an admin task, not infrastructure.

resource "azuread_group" "procurement" {
  display_name     = "sg-meridian-procurement"
  description      = "Meridian AI apprenticeship: Procurement (synthetic, Week 5 spike)"
  security_enabled = true
  mail_enabled     = false
}

resource "azuread_group" "finance" {
  display_name     = "sg-meridian-finance"
  description      = "Meridian AI apprenticeship: Finance (synthetic, Week 5 spike)"
  security_enabled = true
  mail_enabled     = false
}

# --- The knowledge API's app registration -----------------------------------------------------

resource "azuread_application" "knowledge" {
  display_name     = "meridian-knowledge-dev"
  sign_in_audience = "AzureADMyOrg" # single tenant: only Meridian's own accounts

  api {
    requested_access_token_version = 2 # v2 tokens: issuer https://login.microsoftonline.com/<tenant>/v2.0

    oauth2_permission_scope {
      id                         = local.ask_scope_id
      value                      = "Knowledge.Ask"
      type                       = "User"
      enabled                    = true
      admin_consent_display_name = "Ask the Meridian knowledge assistant"
      admin_consent_description  = "Ask questions answered from Meridian documents the signed-in user may read."
      user_consent_display_name  = "Ask the Meridian knowledge assistant"
      user_consent_description   = "Ask questions answered from Meridian documents you may read."
    }
  }

  # Delegated permission the app needs to call Search *as the user* (the OBO step).
  required_resource_access {
    resource_app_id = local.search_app_client_id
    resource_access {
      id   = data.azuread_service_principal.search.oauth2_permission_scope_ids["user_impersonation"]
      type = "Scope"
    }
  }

  lifecycle {
    # Managed by the separate resources below (they need the app's own client id).
    ignore_changes = [identifier_uris]
  }
}

resource "azuread_application_identifier_uri" "knowledge" {
  application_id = azuread_application.knowledge.id
  identifier_uri = "api://${azuread_application.knowledge.client_id}"
}

resource "azuread_application_pre_authorized" "azure_cli" {
  application_id       = azuread_application.knowledge.id
  authorized_client_id = local.azure_cli_client_id
  permission_ids       = [local.ask_scope_id]
}

resource "azuread_service_principal" "knowledge" {
  client_id = azuread_application.knowledge.client_id
  # Gap (noted in week5-permissions.md): restricting the app to assigned *groups* needs Entra ID P1.
  # Today any account in this single tenant can sign in; Search still trims what they can read.
}

data "azuread_service_principal" "search" {
  client_id = local.search_app_client_id
}

# Admin consent, given once for everyone in the tenant, so users are never asked to consent to
# "let the knowledge app call Search as you".
resource "azuread_service_principal_delegated_permission_grant" "search" {
  service_principal_object_id          = azuread_service_principal.knowledge.object_id
  resource_service_principal_object_id = data.azuread_service_principal.search.object_id
  claim_values                         = ["user_impersonation"]
}

# The app proves who it is with its managed identity instead of a client secret.
resource "azuread_application_federated_identity_credential" "knowledge_mi" {
  application_id = azuread_application.knowledge.id
  display_name   = "knowledge-container-app-mi"
  description    = "The knowledge Container App's user-assigned managed identity (no secrets)."
  audiences      = ["api://AzureADTokenExchange"]
  issuer         = "https://login.microsoftonline.com/${local.tenant_id}/v2.0"
  subject        = azurerm_user_assigned_identity.knowledge.principal_id
}
