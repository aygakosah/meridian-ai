output "acr_login_server" {
  value = azurerm_container_registry.acr.login_server
}

output "foundry_endpoint" {
  value = "https://${azurerm_cognitive_account.foundry.custom_subdomain_name}.cognitiveservices.azure.com"
}

output "knowledge_url" {
  value = var.create_app ? "https://${azurerm_container_app.knowledge[0].ingress[0].fqdn}" : "(not created yet: set create_app = true)"
}

output "search_endpoint" {
  value = "https://${azurerm_search_service.search.name}.search.windows.net"
}

output "docs_container_url" {
  value = "${azurerm_storage_account.docs.primary_blob_endpoint}${azurerm_storage_container.documents.name}"
}

output "knowledge_api_client_id" {
  description = "Client id of the knowledge API app registration; get a token with: az account get-access-token --scope api://<id>/Knowledge.Ask"
  value       = azuread_application.knowledge.client_id
}

output "group_ids" {
  description = "Audience label -> Entra group id, used by ingestion to fill the group_ids permission field."
  value = {
    procurement = azuread_group.procurement.object_id
    finance     = azuread_group.finance.object_id
  }
}
