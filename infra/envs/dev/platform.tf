# Shared platform pieces for the dev environment (ADR-001).

# Identity GitHub Actions signs in as (created by infra/bootstrap; read here, not managed).
data "azurerm_user_assigned_identity" "github" {
  name                = "id-meridian-github"
  resource_group_name = "rg-meridian-tfstate"
}

# --- Logs ------------------------------------------------------------------------------------

resource "azurerm_log_analytics_workspace" "dev" {
  name                = "log-meridian-dev-uks"
  resource_group_name = azurerm_resource_group.dev.name
  location            = local.location
  sku                 = "PerGB2018"
  retention_in_days   = 30
  daily_quota_gb      = 0.5 # hard cap: a log storm can't blow the budget
  tags                = local.tags
}

# --- Container registry (ACR Basic, ~£4/month) -----------------------------------------------

resource "azurerm_container_registry" "acr" {
  name                = "acrmeridiandev6600" # globally unique, letters and digits only
  resource_group_name = azurerm_resource_group.dev.name
  location            = local.location
  sku                 = "Basic"
  admin_enabled       = false # no registry username/password; identities only
  tags                = local.tags
}

# GitHub may push images, nothing else on the registry.
resource "azurerm_role_assignment" "github_acr_push" {
  scope                = azurerm_container_registry.acr.id
  role_definition_name = "AcrPush"
  principal_id         = data.azurerm_user_assigned_identity.github.principal_id
  principal_type       = "ServicePrincipal"
}

# --- Container Apps environment (Consumption: £0 when scaled to zero) ------------------------

resource "azurerm_container_app_environment" "dev" {
  name                       = "cae-meridian-dev-uks"
  resource_group_name        = azurerm_resource_group.dev.name
  location                   = local.location
  logs_destination           = "log-analytics" # required in azurerm 5.x; omitted = logs only streamed, not kept
  log_analytics_workspace_id = azurerm_log_analytics_workspace.dev.id
  tags                       = local.tags

  # Azure adds this pay-per-use profile to every new environment; declaring it stops drift.
  workload_profile {
    name                  = "Consumption"
    workload_profile_type = "Consumption"
  }
}

# --- Identity the knowledge app runs as --------------------------------------------------------

resource "azurerm_user_assigned_identity" "knowledge" {
  name                = "id-meridian-knowledge-dev"
  resource_group_name = azurerm_resource_group.dev.name
  location            = local.location
  tags                = local.tags
}

# The app may call models on this one Foundry resource (no management rights).
resource "azurerm_role_assignment" "knowledge_openai_user" {
  scope                = azurerm_cognitive_account.foundry.id
  role_definition_name = "Cognitive Services OpenAI User"
  principal_id         = azurerm_user_assigned_identity.knowledge.principal_id
  principal_type       = "ServicePrincipal"
}

# The app may pull images from our registry.
resource "azurerm_role_assignment" "knowledge_acr_pull" {
  scope                = azurerm_container_registry.acr.id
  role_definition_name = "AcrPull"
  principal_id         = azurerm_user_assigned_identity.knowledge.principal_id
  principal_type       = "ServicePrincipal"
}
