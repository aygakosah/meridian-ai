terraform {
  required_version = ">= 1.10"

  required_providers {
    azurerm = {
      source  = "hashicorp/azurerm"
      version = "~> 5.0" # 5.x only: a future 6.0 with breaking changes is never picked up silently
    }
    azuread = {
      source  = "hashicorp/azuread"
      version = "~> 3.10" # Entra ID: groups, app registration, consent (Week 5)
    }
  }

  # State lives in the storage account created by infra/bootstrap/bootstrap.ps1.
  # Entra ID auth only (keys are disabled on that account). Locally this uses your az login;
  # in GitHub Actions it uses the OIDC token automatically.
  backend "azurerm" {
    resource_group_name  = "rg-meridian-tfstate"
    storage_account_name = "stmeridiantfe00a66"
    container_name       = "tfstate"
    key                  = "dev.tfstate"
    use_azuread_auth     = true
  }
}

provider "azurerm" {
  features {}
  # Pinned, so resources can never land in whichever subscription az happens to default to.
  subscription_id = "e00a660c-100e-4543-be6d-5c689454ba75"
  # Don't auto-register every Azure service; bootstrap registers the ones we use.
  resource_provider_registrations = "none"
}

provider "azuread" {
  # Uses the same az login (locally) as azurerm. Needs rights to create app registrations.
}
