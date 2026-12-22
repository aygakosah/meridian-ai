# Resources that already existed (created by hand in Week 1) are brought under Terraform with
# the import blocks in imports.tf. Their settings below must MATCH what exists, or plan shows changes.

locals {
  location = "uksouth"
  tags = {
    project    = "meridian"
    env        = "dev"
    managed_by = "terraform"
  }
}

resource "azurerm_resource_group" "dev" {
  name     = "rg-meridian-dev-uks"
  location = local.location
  tags     = local.tags
}

# --- Foundry (Azure AI Services) -------------------------------------------------------------

resource "azurerm_cognitive_account" "foundry" {
  name                          = "ais-meridian-dev-6600"
  resource_group_name           = azurerm_resource_group.dev.name
  location                      = local.location
  kind                          = "AIServices"
  sku_name                      = "S0"
  custom_subdomain_name         = "ais-meridian-dev-6600"
  local_auth_enabled            = false # no API keys: Entra ID only
  project_management_enabled    = true  # allows Foundry projects (agents, evals later)
  public_network_access_enabled = true  # revisit if Helen requires private networking (ADR-001)
  tags                          = local.tags

  identity {
    type = "SystemAssigned"
  }
}

resource "azurerm_cognitive_account_project" "default" {
  name                 = "ais-meridian-dev-6600-project"
  cognitive_account_id = azurerm_cognitive_account.foundry.id
  location             = local.location

  identity {
    type = "SystemAssigned"
  }
}

resource "azurerm_cognitive_deployment" "gpt41_mini" {
  name                   = "gpt-4.1-mini"
  cognitive_account_id   = azurerm_cognitive_account.foundry.id
  rai_policy_name        = "Microsoft.DefaultV2"
  version_upgrade_option = "OnceNewDefaultVersionAvailable"

  model {
    format  = "OpenAI"
    name    = "gpt-4.1-mini"
    version = "2025-04-14" # retires 14 Apr 2027: plan the upgrade (ADR-002)
  }

  sku {
    name     = "Standard" # regional: prompts processed in UK South
    capacity = 50         # thousand tokens per minute: a ceiling, not a charge (was 10 until Week 7)
  }
}

# "Strong" model for the router (Week 3). The only stronger chat model with UK regional
# processing (ADR-002). Pay per token: no cost when idle.
resource "azurerm_cognitive_deployment" "gpt4o" {
  name                   = "gpt-4o"
  cognitive_account_id   = azurerm_cognitive_account.foundry.id
  rai_policy_name        = "Microsoft.DefaultV2"
  version_upgrade_option = "NoAutoUpgrade" # pinned: eval results must describe the model we run

  model {
    format  = "OpenAI"
    name    = "gpt-4o"
    version = "2024-11-20" # retires 14 Apr 2027, same day as gpt-4.1-mini (ADR-002)
  }

  sku {
    name     = "Standard" # regional: prompts processed in UK South
    capacity = 10
  }

  # Azure rejects parallel changes to deployments on one account; do them one at a time.
  depends_on = [azurerm_cognitive_deployment.gpt41_mini]
}
