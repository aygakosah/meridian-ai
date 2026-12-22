# Traces and the cost-per-task workbook (Week 9).
# Cost: Application Insights has no fixed price. It stores its data in the Log Analytics workspace
# (platform.tf): the first 5 GB a month are free, then about $2.88 a GB (Azure retail prices,
# 22 Dec 2026). We expect well under 0.1 GB a month. The cap below and the workspace's own cap stop
# a runaway. The workbook is free.

resource "azurerm_application_insights" "dev" {
  name                         = "appi-meridian-dev-uks"
  resource_group_name          = azurerm_resource_group.dev.name
  location                     = local.location
  workspace_id                 = azurerm_log_analytics_workspace.dev.id
  application_type             = "web"
  daily_data_cap_in_gb         = 0.5
  local_authentication_enabled = false # Entra only: the connection string alone can't send data
  sampling_percentage          = 100
  tags                         = local.tags
}

# Who may send traces. Sending does not allow reading.
resource "azurerm_role_assignment" "telemetry_knowledge" {
  scope                = azurerm_application_insights.dev.id
  role_definition_name = "Monitoring Metrics Publisher"
  principal_id         = azurerm_user_assigned_identity.knowledge.principal_id
  principal_type       = "ServicePrincipal"
}

resource "azurerm_role_assignment" "telemetry_me" {
  scope                = azurerm_application_insights.dev.id
  role_definition_name = "Monitoring Metrics Publisher"
  principal_id         = data.azurerm_client_config.current.object_id
  principal_type       = "User"
}

locals {
  # One row per task: what a person asked for, with its totals (services/telemetry.py).
  tasks_kql = <<-KQL
    let tasks = dependencies
    | where isnotempty(customDimensions["meridian.task"])
    | extend task = tostring(customDimensions["meridian.task"]),
             variant = tostring(customDimensions["meridian.variant"]),
             outcome = tostring(customDimensions["meridian.outcome"]),
             prompts = tostring(customDimensions["meridian.prompts"]),
             usd = todouble(customDimensions["meridian.cost_usd"]),
             calls = toint(customDimensions["meridian.model_calls"]),
             tokens = toint(customDimensions["meridian.tokens_in"]) + toint(customDimensions["meridian.tokens_out"]),
             unpriced = toint(customDimensions["meridian.unpriced_calls"]);
  KQL

  workbook_queries = [
    {
      title = "Cost and speed per task"
      look  = "table"
      kql   = <<-KQL
        tasks
        | summarize tasks = count(), avg_usd = round(avg(usd), 5), p95_usd = round(percentile(usd, 95), 5),
                    total_usd = round(sum(usd), 3), median_s = round(percentile(duration, 50) / 1000, 1),
                    p95_s = round(percentile(duration, 95) / 1000, 1), model_calls = round(avg(calls), 1),
                    tokens = round(avg(tokens), 0), calls_without_a_price = sum(unpriced)
          by task, variant
        | order by total_usd desc
      KQL
    },
    {
      title = "Spend per hour, by task (USD)"
      look  = "barchart"
      kql   = "tasks | summarize usd = sum(usd) by bin(timestamp, 1h), task | render barchart"
    },
    {
      title = "How tasks ended (blocked, retried, error...)"
      look  = "table"
      kql   = <<-KQL
        tasks
        | summarize tasks = count() by task, outcome
        | join kind=inner (tasks | summarize all_tasks = count() by task) on task
        | project task, outcome, tasks, percent = round(100.0 * tasks / all_tasks, 1)
        | order by task asc, tasks desc
      KQL
    },
    {
      title = "Cost by prompt version"
      look  = "table"
      kql   = <<-KQL
        tasks
        | where isnotempty(prompts)
        | summarize tasks = count(), avg_usd = round(avg(usd), 5), median_s = round(percentile(duration, 50) / 1000, 1),
                    not_ok_percent = round(100.0 * countif(outcome !in ("ok", "passed", "post")) / count(), 1)
          by task, prompts
        | order by task asc, tasks desc
      KQL
    },
    {
      title = "Errors inside tasks"
      look  = "table"
      kql   = <<-KQL
        dependencies
        | where isnotempty(customDimensions["meridian.error"])
        | summarize errors = count(), latest = max(timestamp) by step = name, error = tostring(customDimensions["meridian.error"])
        | order by errors desc
      KQL
    },
  ]
}

resource "azurerm_application_insights_workbook" "cost_per_task" {
  name                = "7c1f7f0e-2b5e-4f0b-9a5e-6d1f0c9b0a09" # a workbook's name must be a GUID
  resource_group_name = azurerm_resource_group.dev.name
  location            = local.location
  display_name        = "Meridian AI: cost per task"
  source_id           = lower(azurerm_application_insights.dev.id)
  tags                = local.tags

  data_json = jsonencode({
    version = "Notebook/1.0"
    items = concat(
      [
        {
          type = 1
          name = "intro"
          content = {
            json = "## Cost per task\nA task is one thing a person asked for: a question, an invoice, a late delivery. **An outcome of \"ok\" means it finished, not that the answer was right.** Quality comes from the evals."
          }
        },
        {
          type = 9
          name = "time"
          content = {
            version = "KqlParameterItem/1.0"
            parameters = [{
              id           = "0f0c2f1c-0c9d-4b59-9d0e-3a1b8f3e2a10"
              version      = "KqlParameterItem/1.0"
              name         = "Time"
              type         = 4
              isRequired   = true
              value        = { durationMs = 604800000 }
              typeSettings = { selectableValues = [{ durationMs = 86400000 }, { durationMs = 604800000 }, { durationMs = 2592000000 }] }
            }]
          }
        },
      ],
      [
        for i, q in local.workbook_queries : {
          type = 3
          name = "query-${i}"
          content = {
            version                  = "KqlItem/1.0"
            query                    = "${local.tasks_kql}\n${q.kql}"
            size                     = 0
            title                    = q.title
            timeContextFromParameter = "Time"
            queryType                = 0
            resourceType             = "microsoft.insights/components"
            visualization            = q.look
          }
        }
      ],
    )
    fallbackResourceIds = [azurerm_application_insights.dev.id]
  })
}

output "applicationinsights_connection_string" {
  description = "An address, not a secret: sending also needs an Entra identity with the publisher role."
  value       = azurerm_application_insights.dev.connection_string
  sensitive   = true
}
