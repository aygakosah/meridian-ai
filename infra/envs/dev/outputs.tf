output "acr_login_server" {
  value = azurerm_container_registry.acr.login_server
}

output "foundry_endpoint" {
  value = "https://${azurerm_cognitive_account.foundry.custom_subdomain_name}.cognitiveservices.azure.com"
}

output "knowledge_url" {
  value = var.create_app ? "https://${azurerm_container_app.knowledge[0].ingress[0].fqdn}" : "(not created yet: set create_app = true)"
}
