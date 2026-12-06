# Week 4: RAG (docs/architecture/week4-rag.md). All UK South, all keyless.
# Cost: storage pennies/month; AI Search Free £0; embeddings and Document Intelligence pay per use.

data "azurerm_client_config" "current" {} # whoever runs `terraform apply` (the learner)

# --- Documents (source of truth for ingestion) -----------------------------------------------

resource "azurerm_storage_account" "docs" {
  name                            = "stmeridiandocs6600"
  resource_group_name             = azurerm_resource_group.dev.name
  location                        = local.location
  account_tier                    = "Standard"
  account_replication_type        = "LRS"
  min_tls_version                 = "TLS1_2"
  shared_access_key_enabled       = false # identities only, like the state account
  local_user_enabled              = false # no SFTP/local accounts: Entra ID only
  allow_nested_items_to_be_public = false
  tags                            = local.tags

  blob_properties {
    versioning_enabled = true # an overwritten policy document can be recovered
  }
}

resource "azurerm_storage_container" "documents" {
  name                  = "documents"
  storage_account_id    = azurerm_storage_account.docs.id
  container_access_type = "private"
}

# --- Search index ------------------------------------------------------------------------------

resource "azurerm_search_service" "search" {
  name                = "srch-meridian-dev-6600"
  resource_group_name = azurerm_resource_group.dev.name
  location            = local.location
  sku                 = "free" # £0: 50 MB, 3 indexes, no semantic ranker, one per subscription
  # Entra ID only (no admin/query keys). If the Free tier rejects this, that's an ADR-worthy
  # finding: keys would need Key Vault, which we haven't built yet.
  local_authentication_enabled = false
  tags                         = local.tags
}

# --- Embeddings ----------------------------------------------------------------------------------

resource "azurerm_cognitive_deployment" "embedding" {
  name                   = "text-embedding-3-large"
  cognitive_account_id   = azurerm_cognitive_account.foundry.id
  version_upgrade_option = "NoAutoUpgrade" # re-embedding everything on an upgrade is a decision

  model {
    format  = "OpenAI"
    name    = "text-embedding-3-large"
    version = "1" # the only modern embedding model with UK regional processing
  }

  sku {
    name     = "Standard"
    capacity = 50 # thousand tokens per minute; the whole corpus is ~3K tokens
  }

  depends_on = [azurerm_cognitive_deployment.gpt4o] # one deployment change at a time
}

# --- Roles: the learner runs ingestion from their laptop ----------------------------------------

resource "azurerm_role_assignment" "me_document_intelligence" {
  scope                = azurerm_cognitive_account.foundry.id
  role_definition_name = "Cognitive Services User" # Document Intelligence (layout) on Foundry
  principal_id         = data.azurerm_client_config.current.object_id
}

resource "azurerm_role_assignment" "me_docs_writer" {
  scope                = azurerm_storage_account.docs.id
  role_definition_name = "Storage Blob Data Contributor"
  principal_id         = data.azurerm_client_config.current.object_id
}

resource "azurerm_role_assignment" "me_search_admin" {
  scope                = azurerm_search_service.search.id
  role_definition_name = "Search Service Contributor" # create and change indexes
  principal_id         = data.azurerm_client_config.current.object_id
}

resource "azurerm_role_assignment" "me_search_writer" {
  scope                = azurerm_search_service.search.id
  role_definition_name = "Search Index Data Contributor" # upload chunks
  principal_id         = data.azurerm_client_config.current.object_id
}

# --- Roles: the app only reads ------------------------------------------------------------------

resource "azurerm_role_assignment" "knowledge_search_reader" {
  scope                = azurerm_search_service.search.id
  role_definition_name = "Search Index Data Reader"
  principal_id         = azurerm_user_assigned_identity.knowledge.principal_id
  principal_type       = "ServicePrincipal"
}
