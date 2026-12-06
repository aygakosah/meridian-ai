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
