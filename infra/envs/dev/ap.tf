# --- Week 7: accounts payable. The queue between "approved" and "paid" -----------------------
# Cost (UK South, retail, checked 22 Dec 2026): Basic tier, £0.038 per million operations and no
# fixed charge. We use a few thousand a month: under 1p. Standard would add £7.63 a month for
# topics and duplicate detection; we need neither, because the worker is idempotent.
#
# One-off per subscription: `az provider register --namespace Microsoft.ServiceBus`.

resource "azurerm_servicebus_namespace" "ap" {
  name                = "sb-meridian-dev-6600"
  resource_group_name = azurerm_resource_group.dev.name
  location            = local.location
  sku                 = "Basic"
  local_auth_enabled  = false # Entra sign-in only: no connection strings to leak
  minimum_tls_version = "1.2"
  tags                = local.tags
}

resource "azurerm_servicebus_queue" "ap_posting" {
  name                                 = "ap-posting"
  namespace_id                         = azurerm_servicebus_namespace.ap.id
  max_delivery_count                   = 5      # then the dead-letter queue. Same as MAX_DELIVERIES in queue.py
  lock_duration                        = "PT1M" # time to finish one batch before it is offered again
  default_message_ttl                  = "P14D" # the Basic tier's maximum
  dead_lettering_on_message_expiration = true   # an unpaid invoice must never just vanish
}

# You, for the live test from your laptop. The deployed worker gets its own identity, with
# Sender and Receiver on this one queue only.
resource "azurerm_role_assignment" "me_ap_queue" {
  scope                = azurerm_servicebus_queue.ap_posting.id
  role_definition_name = "Azure Service Bus Data Owner"
  principal_id         = data.azuread_client_config.current.object_id
  principal_type       = "User"
}

output "ap_servicebus" {
  value = "${azurerm_servicebus_namespace.ap.name}.servicebus.windows.net"
}
