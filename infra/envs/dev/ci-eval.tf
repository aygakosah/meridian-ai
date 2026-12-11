# Week 5: CI eval gate. Pull-request builds run the offline evals against dev models and search.
#
# A separate identity from the deploy one (id-meridian-github): PR code is untrusted until reviewed,
# so this identity can only READ search results and CALL models. It can't deploy, write, or bypass
# document permissions (Search Index Data Reader has no elevated read; ADR-003).
# Cost: £0 for the identity; each gated PR spends about 13p of model calls (evals/gate.py).

locals {
  # GitHub's immutable subject prefix for this repo (see infra/bootstrap/bootstrap.ps1).
  github_subject_prefix = "repo:aygakosah@55270045/meridian-ai@1480829448"
}

resource "azurerm_user_assigned_identity" "ci_eval" {
  name                = "id-meridian-ci-eval-dev"
  resource_group_name = azurerm_resource_group.dev.name
  location            = local.location
  tags                = local.tags
}

# Trusts only pull_request jobs in this repo. GitHub never issues OIDC tokens to fork PRs.
resource "azurerm_federated_identity_credential" "ci_eval_pr" {
  name                      = "github-pull-request"
  user_assigned_identity_id = azurerm_user_assigned_identity.ci_eval.id
  audience                  = ["api://AzureADTokenExchange"]
  issuer                    = "https://token.actions.githubusercontent.com"
  subject                   = "${local.github_subject_prefix}:pull_request"
}

resource "azurerm_role_assignment" "ci_eval_openai_user" {
  scope                = azurerm_cognitive_account.foundry.id
  role_definition_name = "Cognitive Services OpenAI User" # chat + embeddings, no management
  principal_id         = azurerm_user_assigned_identity.ci_eval.principal_id
  principal_type       = "ServicePrincipal"
}

resource "azurerm_role_assignment" "ci_eval_search_reader" {
  scope                = azurerm_search_service.search.id
  role_definition_name = "Search Index Data Reader" # query only; no elevated read
  principal_id         = azurerm_user_assigned_identity.ci_eval.principal_id
  principal_type       = "ServicePrincipal"
}

output "ci_eval_client_id" {
  description = "Set as the GitHub repo variable AZURE_EVAL_CLIENT_ID (an id, not a secret)."
  value       = azurerm_user_assigned_identity.ci_eval.client_id
}

# Weekly judged eval and manual runs execute on main (merged code only). Same read-only
# identity, second trusted subject. Cost: £0.
resource "azurerm_federated_identity_credential" "ci_eval_main" {
  name                      = "github-main"
  user_assigned_identity_id = azurerm_user_assigned_identity.ci_eval.id
  audience                  = ["api://AzureADTokenExchange"]
  issuer                    = "https://token.actions.githubusercontent.com"
  subject                   = "${local.github_subject_prefix}:ref:refs/heads/main"
}
