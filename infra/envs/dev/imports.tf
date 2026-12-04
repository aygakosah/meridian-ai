# One-time adoption of resources created by hand in Week 1. Import blocks are code-reviewed and
# shown in `terraform plan` ("will be imported"), unlike the old `terraform import` command.
# Safe to leave in place after the first apply (already-imported resources are skipped).

locals {
  sub_id     = "/subscriptions/e00a660c-100e-4543-be6d-5c689454ba75"
  foundry_id = "${local.sub_id}/resourceGroups/rg-meridian-dev-uks/providers/Microsoft.CognitiveServices/accounts/ais-meridian-dev-6600"
}

import {
  to = azurerm_resource_group.dev
  id = "${local.sub_id}/resourceGroups/rg-meridian-dev-uks"
}

import {
  to = azurerm_cognitive_account.foundry
  id = local.foundry_id
}

import {
  to = azurerm_cognitive_account_project.default
  id = "${local.foundry_id}/projects/ais-meridian-dev-6600-project"
}

import {
  to = azurerm_cognitive_deployment.gpt41_mini
  id = "${local.foundry_id}/deployments/gpt-4.1-mini"
}
