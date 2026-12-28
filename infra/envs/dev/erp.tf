# --- Week 6: synthetic "ERP" database (Postgres) for the ops agent's tools -------------------
# Cost (UK South, retail, checked 14 Dec 2026): B1ms compute £0.0145/h ≈ £10.60/month if always on,
# £0 while stopped (`make db-stop`; Azure restarts a stopped server after 7 days). Storage 32 GB
# ≈ £3/month whether running or not. Backups: 7 days, included up to the storage size.
#
# One-off per subscription: `az provider register --namespace Microsoft.DBforPostgreSQL` (done 14 Dec).
#
# Security: Entra ID sign-in only (password auth OFF, so there is no password to leak).
# Public endpoint, reachable from Azure services and from my laptop's IP only. A private endpoint
# needs a VNet for Container Apps (Week 11 stretch). Who may read what is set by database roles,
# created by data/erp/roles.sql, not here.

variable "dev_client_ip" {
  description = "Your public IP, to reach the database from your laptop. Put it in a gitignored *.auto.tfvars file."
  type        = string
  default     = null
}

data "azuread_user" "me" {
  object_id = data.azuread_client_config.current.object_id
}

resource "azurerm_postgresql_flexible_server" "erp" {
  name                          = "psql-meridian-dev-6600"
  resource_group_name           = azurerm_resource_group.dev.name
  location                      = local.location
  version                       = "16"
  sku_name                      = "B_Standard_B1ms"
  storage_mb                    = 32768
  storage_tier                  = "P4"
  auto_grow_enabled             = false # a runaway query must not grow the bill
  backup_retention_days         = 7
  geo_redundant_backup_enabled  = false
  public_network_access_enabled = true

  authentication {
    active_directory_auth_enabled = true
    password_auth_enabled         = false
    tenant_id                     = data.azurerm_client_config.current.tenant_id
  }

  tags = local.tags

  lifecycle {
    ignore_changes = [zone] # Azure picks a zone; don't fight it
  }
}

# Entra admin: me. Used only to create the database roles; apps never use it.
resource "azurerm_postgresql_flexible_server_active_directory_administrator" "me" {
  server_name         = azurerm_postgresql_flexible_server.erp.name
  resource_group_name = azurerm_resource_group.dev.name
  tenant_id           = data.azurerm_client_config.current.tenant_id
  object_id           = data.azuread_client_config.current.object_id
  principal_name      = data.azuread_user.me.user_principal_name
  principal_type      = "User"
}

resource "azurerm_postgresql_flexible_server_database" "erp" {
  name      = "erp"
  server_id = azurerm_postgresql_flexible_server.erp.id
  charset   = "UTF8"
  collation = "en_US.utf8"
}

# A company's own orders, imported through the web page. A separate database, so an import can't
# touch the Meridian one. No extra cost. After the first apply, once:
#   uv run python -m data.trial.setup --role id-meridian-late-dev
resource "azurerm_postgresql_flexible_server_database" "trial" {
  name      = "trial"
  server_id = azurerm_postgresql_flexible_server.erp.id
  charset   = "UTF8"
  collation = "en_US.utf8"
}

# 0.0.0.0 is Azure's special value for "allow Azure services" (our Container Apps have no fixed IP
# without a VNet). It lets any Azure-hosted client *reach* the server; sign-in still needs an Entra
# identity that we created a role for. Recorded as a risk for Helen.
resource "azurerm_postgresql_flexible_server_firewall_rule" "azure_services" {
  name             = "allow-azure-services"
  server_id        = azurerm_postgresql_flexible_server.erp.id
  start_ip_address = "0.0.0.0"
  end_ip_address   = "0.0.0.0"
}

resource "azurerm_postgresql_flexible_server_firewall_rule" "learner" {
  count            = var.dev_client_ip == null ? 0 : 1
  name             = "learner-laptop"
  server_id        = azurerm_postgresql_flexible_server.erp.id
  start_ip_address = var.dev_client_ip
  end_ip_address   = var.dev_client_ip
}

output "erp_db_host" {
  value = azurerm_postgresql_flexible_server.erp.fqdn
}
