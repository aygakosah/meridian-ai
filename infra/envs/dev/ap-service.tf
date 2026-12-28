# Supplier invoices, deployed (services/ap/). One image, three ways to start it:
#
#   PDF ──▶ API (ca-ap-dev) ──▶ Postgres + outbox ──▶ Service Bus ──▶ job: post it
#                                                    every working morning ──▶ job: re-check, escalate
#
# Cost: £0 when idle (the API scales to zero, jobs are charged only while they run). About 1p per
# invoice to read and check. The queue itself is in ap.tf.
#
# After the first apply, once: uv run python -m data.ap.grant_app --role id-meridian-ap-dev --demo-approver

locals {
  ap_approve_scope_id = "7d0f6f0e-5a3c-4e0b-9a55-2c1b7f6f4c21" # fixed so the scope id never changes between applies
  ap_app_name         = "ca-ap-dev"
  ap_env = {
    AP_DB_HOST        = azurerm_postgresql_flexible_server.erp.fqdn
    AP_DB_USER        = azurerm_user_assigned_identity.ap.name
    AP_SERVICEBUS     = "${azurerm_servicebus_namespace.ap.name}.servicebus.windows.net"
    AP_AZURE_ENDPOINT = "https://${azurerm_cognitive_account.foundry.custom_subdomain_name}.cognitiveservices.azure.com"
    AP_AUTH_TENANT_ID = local.tenant_id
    AP_AUTH_CLIENT_ID = azuread_application.ap.client_id
    AZURE_CLIENT_ID   = azurerm_user_assigned_identity.ap.client_id
    # Not a secret: the resource only accepts Entra identities.
    APPLICATIONINSIGHTS_CONNECTION_STRING = azurerm_application_insights.dev.connection_string
  }
  ap_jobs = {
    post  = "caj-ap-post-dev"  # a message arrived
    daily = "caj-ap-daily-dev" # every working morning
  }
}

# --- The identity it runs as ------------------------------------------------------------------

resource "azurerm_user_assigned_identity" "ap" {
  name                = "id-meridian-ap-dev"
  resource_group_name = azurerm_resource_group.dev.name
  location            = local.location
  tags                = local.tags
}

resource "azurerm_role_assignment" "ap" {
  for_each = {
    acr_pull  = { scope = azurerm_container_registry.acr.id, role = "AcrPull" }
    models    = { scope = azurerm_cognitive_account.foundry.id, role = "Cognitive Services User" } # Document Intelligence and the model
    telemetry = { scope = azurerm_application_insights.dev.id, role = "Monitoring Metrics Publisher" }
    send      = { scope = azurerm_servicebus_queue.ap_posting.id, role = "Azure Service Bus Data Sender" }
    receive   = { scope = azurerm_servicebus_queue.ap_posting.id, role = "Azure Service Bus Data Receiver" }
  }
  scope                = each.value.scope
  role_definition_name = each.value.role
  principal_id         = azurerm_user_assigned_identity.ap.principal_id
  principal_type       = "ServicePrincipal"
}

# --- App registration: who may use it ---------------------------------------------------------

resource "azuread_application" "ap" {
  display_name     = "meridian-ap-dev"
  sign_in_audience = "AzureADMyOrg"

  api {
    requested_access_token_version = 2

    oauth2_permission_scope {
      id                         = local.ap_approve_scope_id
      value                      = "Invoices.Approve"
      type                       = "User"
      enabled                    = true
      admin_consent_display_name = "Handle Meridian supplier invoices"
      admin_consent_description  = "Upload and see supplier invoices as the signed-in user, and approve those they are an approver for."
      user_consent_display_name  = "Handle Meridian supplier invoices"
      user_consent_description   = "Upload and see supplier invoices, and approve those you are an approver for."
    }
  }

  lifecycle {
    ignore_changes = [identifier_uris]
  }
}

resource "azuread_application_identifier_uri" "ap" {
  application_id = azuread_application.ap.id
  identifier_uri = "api://${azuread_application.ap.client_id}"
}

# Lets you test with an az CLI token, as with the other APIs.
resource "azuread_application_pre_authorized" "ap_azure_cli" {
  application_id       = azuread_application.ap.id
  authorized_client_id = local.azure_cli_client_id
  permission_ids       = [local.ap_approve_scope_id]
}

resource "azuread_service_principal" "ap" {
  client_id                    = azuread_application.ap.client_id
  app_role_assignment_required = true # Helen's condition 1: assigned users only
}

resource "azuread_app_role_assignment" "ap_me" {
  app_role_id         = local.default_access_role
  principal_object_id = data.azuread_client_config.current.object_id
  resource_object_id  = azuread_service_principal.ap.object_id
}

# --- The API ----------------------------------------------------------------------------------

resource "azurerm_container_app" "ap" {
  count = var.create_app ? 1 : 0

  name                         = local.ap_app_name
  resource_group_name          = azurerm_resource_group.dev.name
  container_app_environment_id = azurerm_container_app_environment.dev.id
  revision_mode                = "Single"
  workload_profile_name        = "Consumption"
  tags                         = local.tags

  identity {
    type         = "UserAssigned"
    identity_ids = [azurerm_user_assigned_identity.ap.id]
  }

  registry {
    server   = azurerm_container_registry.acr.login_server
    identity = azurerm_user_assigned_identity.ap.id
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
    max_replicas = 1 # the per-person upload limit is held in memory: one copy only

    container {
      name = "ap"
      # First image only: whatever the knowledge app runs now, so apply this AFTER the pull request
      # with services/ap/pipeline.py is merged and deployed. CI deploys every later image.
      image   = azurerm_container_app.knowledge[0].template[0].container[0].image
      command = ["uvicorn"]
      args    = ["services.ap.app:app", "--host", "0.0.0.0", "--port", "8000"]
      cpu     = 0.5
      memory  = "1Gi"

      dynamic "env" {
        for_each = merge(local.ap_env, { WEB_ORIGINS = local.web_origin })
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

  depends_on = [azurerm_role_assignment.ap]
}

# --- The worker, as two jobs ------------------------------------------------------------------

resource "azurerm_container_app_job" "ap" {
  for_each = var.create_app ? local.ap_jobs : {}

  name                         = each.value
  resource_group_name          = azurerm_resource_group.dev.name
  location                     = local.location
  container_app_environment_id = azurerm_container_app_environment.dev.id
  workload_profile_name        = "Consumption"
  replica_timeout_in_seconds   = 600
  replica_retry_limit          = 0 # an unposted message is offered again anyway
  tags                         = local.tags

  identity {
    type         = "UserAssigned"
    identity_ids = [azurerm_user_assigned_identity.ap.id]
  }

  registry {
    server   = azurerm_container_registry.acr.login_server
    identity = azurerm_user_assigned_identity.ap.id
  }

  dynamic "event_trigger_config" {
    for_each = each.key == "post" ? [1] : []
    content {
      scale {
        min_executions              = 0
        max_executions              = 1 # one run empties the queue
        polling_interval_in_seconds = 30
        rules {
          name             = "invoice-waiting"
          custom_rule_type = "azure-servicebus"
          identity_id      = azurerm_user_assigned_identity.ap.id # no connection string
          metadata = {
            namespace    = azurerm_servicebus_namespace.ap.name
            queueName    = azurerm_servicebus_queue.ap_posting.name
            messageCount = "10"
          }
        }
      }
    }
  }

  dynamic "schedule_trigger_config" {
    for_each = each.key == "daily" ? [1] : []
    content {
      cron_expression = "0 7 * * 1-5" # UTC. Fails harmlessly while the dev database is stopped
    }
  }

  template {
    container {
      name    = "ap-worker"
      image   = azurerm_container_app.knowledge[0].template[0].container[0].image
      command = ["python"]
      args    = ["-m", "services.ap.worker", "run"]
      cpu     = 0.5
      memory  = "1Gi"

      dynamic "env" {
        for_each = local.ap_env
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

  depends_on = [azurerm_role_assignment.ap]
}

# --- GitHub may deploy new images to these, nothing else --------------------------------------

resource "azurerm_role_assignment" "github_ap_deploy" {
  count = var.create_app ? 1 : 0

  scope                = azurerm_container_app.ap[0].id
  role_definition_name = "Container Apps Contributor"
  principal_id         = data.azurerm_user_assigned_identity.github.principal_id
  principal_type       = "ServicePrincipal"
}

resource "azurerm_role_assignment" "github_ap_jobs_deploy" {
  for_each = azurerm_container_app_job.ap

  scope                = each.value.id
  role_definition_name = "Container Apps Jobs Contributor"
  principal_id         = data.azurerm_user_assigned_identity.github.principal_id
  principal_type       = "ServicePrincipal"
}

output "ap_url" {
  value = "https://${local.ap_app_name}.${azurerm_container_app_environment.dev.default_domain}"
}

output "ap_client_id" {
  description = "Get a token with: az account get-access-token --scope api://<this>/Invoices.Approve"
  value       = azuread_application.ap.client_id
}
