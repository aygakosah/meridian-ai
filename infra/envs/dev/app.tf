# The knowledge service. Created only once an image exists in ACR (see var.create_app):
# a Container App can't start from an empty registry.

resource "azurerm_container_app" "knowledge" {
  count = var.create_app ? 1 : 0

  name                         = "ca-knowledge-dev"
  resource_group_name          = azurerm_resource_group.dev.name
  container_app_environment_id = azurerm_container_app_environment.dev.id
  revision_mode                = "Single" # "Multiple" later for canary traffic splits
  workload_profile_name        = "Consumption"
  tags                         = local.tags

  identity {
    type         = "UserAssigned"
    identity_ids = [azurerm_user_assigned_identity.knowledge.id]
  }

  registry {
    server   = azurerm_container_registry.acr.login_server
    identity = azurerm_user_assigned_identity.knowledge.id # pull with identity, no password
  }

  ingress {
    external_enabled = true # public HTTPS URL (revisit with Helen: ADR-001)
    target_port      = 8000
    traffic_weight {
      latest_revision = true
      percentage      = 100
    }
  }

  template {
    min_replicas = 0 # scale to zero: £0 when idle, cold start after quiet periods
    max_replicas = 1

    container {
      name   = "knowledge"
      image  = "${azurerm_container_registry.acr.login_server}/knowledge:bootstrap"
      cpu    = 0.25
      memory = "0.5Gi"

      env {
        name  = "WEB_ORIGINS" # the only page that may call this from a browser (web.tf)
        value = local.web_origin
      }
      env {
        name  = "KA_AZURE_ENDPOINT"
        value = "https://${azurerm_cognitive_account.foundry.custom_subdomain_name}.cognitiveservices.azure.com"
      }
      env {
        # /knowledge/ask (Week 4). The identity reads it via Search Index Data Reader (rag.tf).
        name  = "KA_SEARCH_ENDPOINT"
        value = "https://${azurerm_search_service.search.name}.search.windows.net"
      }
      env {
        # Week 5 sign-in: tokens must be issued by this tenant for this app registration (auth.tf).
        name  = "KA_AUTH_TENANT_ID"
        value = local.tenant_id
      }
      env {
        name  = "KA_AUTH_CLIENT_ID"
        value = azuread_application.knowledge.client_id
      }
      env {
        # Tells DefaultAzureCredential which managed identity to use.
        name  = "AZURE_CLIENT_ID"
        value = azurerm_user_assigned_identity.knowledge.client_id
      }
      env {
        # Traces (services/telemetry.py). Not a secret: the resource only accepts Entra identities.
        name  = "APPLICATIONINSIGHTS_CONNECTION_STRING"
        value = azurerm_application_insights.dev.connection_string
      }
    }
  }

  lifecycle {
    # CI deploys new images; without this, every `terraform apply` would roll the app back.
    ignore_changes = [template[0].container[0].image]
  }

  # The identity must be allowed to pull before the first revision starts.
  depends_on = [azurerm_role_assignment.knowledge_acr_pull]
}

# GitHub may update this one app (deploy new images), nothing else.
resource "azurerm_role_assignment" "github_app_deploy" {
  count = var.create_app ? 1 : 0

  scope                = azurerm_container_app.knowledge[0].id
  role_definition_name = "Container Apps Contributor"
  principal_id         = data.azurerm_user_assigned_identity.github.principal_id
  principal_type       = "ServicePrincipal"
}

# Updating an app also needs "join" on its environment (Azure checks linked resources).
# On the environment scope this role only grants read + join: no app lives under it in ARM.
resource "azurerm_role_assignment" "github_env_join" {
  scope                = azurerm_container_app_environment.dev.id
  role_definition_name = "Container Apps Contributor"
  principal_id         = data.azurerm_user_assigned_identity.github.principal_id
  principal_type       = "ServicePrincipal"
}
