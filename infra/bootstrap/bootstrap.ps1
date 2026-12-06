<#
One-off bootstrap: creates what Terraform needs before Terraform itself can run.

  1. rg-meridian-tfstate      resource group for shared, long-lived things
  2. stmeridiantf<sub>        storage account for Terraform state (keys disabled, versioned)
  3. id-meridian-github       managed identity GitHub Actions signs in as (OIDC, no secret)
  4. GitHub environment "dev" (main branch only) + non-secret variables for the workflow

Cost: storage account (Standard LRS) is pennies a month; the rest is free.
Safe to re-run: every step checks for or tolerates existing resources.
Run from the repo root:  powershell -ExecutionPolicy Bypass -File infra\bootstrap\bootstrap.ps1
#>

$ErrorActionPreference = "Stop"

$Subscription = "e00a660c-100e-4543-be6d-5c689454ba75"   # Pay-As-You-Go (not a secret)
$Location = "uksouth"
$StateRg = "rg-meridian-tfstate"
$StateAccount = "stmeridiantf" + $Subscription.Substring(0, 6)   # globally unique, deterministic
$StateContainer = "tfstate"
$GitHubIdentity = "id-meridian-github"
$Repo = "aygakosah/meridian-ai"
$Environment = "dev"
$Tags = @("project=meridian", "env=shared", "managed_by=bootstrap")

function Invoke-AzCli {
    # az is a native program: PowerShell doesn't stop on its errors unless we check.
    $output = az @args
    if ($LASTEXITCODE -ne 0) { throw "az $($args -join ' ') failed" }
    return $output
}

Write-Host "== 0. Subscription"
Invoke-AzCli account set --subscription $Subscription
$Tenant = Invoke-AzCli account show --query tenantId -o tsv
Write-Host "Using $(Invoke-AzCli account show --query name -o tsv) ($Subscription)"

Write-Host "== 0b. Resource providers (a new subscription has most services switched off; free)"
$Providers = @("Microsoft.Storage", "Microsoft.App", "Microsoft.ContainerRegistry",
    "Microsoft.OperationalInsights", "Microsoft.Insights", "Microsoft.ManagedIdentity",
    "Microsoft.CognitiveServices", "Microsoft.Search")
foreach ($p in $Providers) { Invoke-AzCli provider register --namespace $p -o none }
foreach ($p in $Providers) {
    foreach ($attempt in 1..30) {
        $state = Invoke-AzCli provider show -n $p --query registrationState -o tsv
        if ($state -eq "Registered") { break }
        Write-Host "  $p is $state, waiting 10s..."
        Start-Sleep -Seconds 10
    }
    if ($state -ne "Registered") { throw "$p did not register in time. Re-run the script." }
}
Write-Host "All providers registered"

Write-Host "== 1. Resource group $StateRg"
Invoke-AzCli group create -n $StateRg -l $Location --tags @Tags -o none

Write-Host "== 2. State storage account $StateAccount"
Invoke-AzCli storage account create -n $StateAccount -g $StateRg -l $Location `
    --sku Standard_LRS --kind StorageV2 --min-tls-version TLS1_2 `
    --allow-blob-public-access false --allow-shared-key-access false `
    --tags @Tags -o none
# Versioning + soft delete: a corrupted or deleted state file can be recovered.
Invoke-AzCli storage account blob-service-properties update -n $StateAccount -g $StateRg `
    --enable-versioning true --enable-delete-retention true --delete-retention-days 7 `
    --enable-container-delete-retention true --container-delete-retention-days 7 -o none

# Keys are disabled, so even you (subscription Owner) need a data-plane role to read/write state.
$Me = Invoke-AzCli ad signed-in-user show --query id -o tsv
$StateAccountId = Invoke-AzCli storage account show -n $StateAccount -g $StateRg --query id -o tsv
az role assignment create --assignee-object-id $Me --assignee-principal-type User `
    --role "Storage Blob Data Contributor" --scope $StateAccountId -o none 2>$null
Write-Host "Role 'Storage Blob Data Contributor' on state account: assigned (or already present)"

Write-Host "== 3. State container (retries while the new role propagates, up to ~3 min)"
$created = $false
foreach ($attempt in 1..9) {
    az storage container create -n $StateContainer --account-name $StateAccount --auth-mode login -o none 2>$null
    if ($LASTEXITCODE -eq 0) { $created = $true; break }
    Write-Host "  role not active yet, retry $attempt/9 in 20s..."
    Start-Sleep -Seconds 20
}
if (-not $created) { throw "Could not create container '$StateContainer'. Wait a few minutes and re-run." }

Write-Host "== 4. GitHub identity $GitHubIdentity + federated credential"
Invoke-AzCli identity create -n $GitHubIdentity -g $StateRg -l $Location --tags @Tags -o none
$ClientId = Invoke-AzCli identity show -n $GitHubIdentity -g $StateRg --query clientId -o tsv
# Ask GitHub for the repo's real subject prefix. Repos created after mid-2026 use the immutable
# format repo:OWNER@OWNER_ID/REPO@REPO_ID, which survives renames and can't be hijacked by
# someone re-creating a deleted repo with the same name.
$Prefix = gh api "repos/$Repo/actions/oidc/customization/sub" --jq .sub_claim_prefix
if (-not $Prefix) { $Prefix = "repo:$Repo" }   # older repos: classic format
$Subject = "${Prefix}:environment:$Environment"   # only jobs using environment 'dev' in this repo
$CredName = "github-$Environment"
$existing = Invoke-AzCli identity federated-credential list --identity-name $GitHubIdentity -g $StateRg --query "[?name=='$CredName'].subject" -o tsv
$action = if (-not $existing) { "create" } elseif ($existing -ne $Subject) { "update" } else { "" }
if ($action) {
    Invoke-AzCli identity federated-credential $action --name $CredName `
        --identity-name $GitHubIdentity -g $StateRg `
        --issuer "https://token.actions.githubusercontent.com" `
        --subject $Subject --audiences "api://AzureADTokenExchange" -o none
}
Write-Host "Federated credential trusts: $Subject"

Write-Host "== 5. GitHub environment '$Environment' (deploys from main only) + variables"
gh api -X PUT "repos/$Repo/environments/$Environment" `
    -F "deployment_branch_policy[protected_branches]=false" `
    -F "deployment_branch_policy[custom_branch_policies]=true" --silent
gh api -X POST "repos/$Repo/environments/$Environment/deployment-branch-policies" `
    -f name=main -f type=branch --silent 2>$null
# IDs are not secrets: without a matching federated credential they grant nothing.
gh variable set AZURE_CLIENT_ID --env $Environment --repo $Repo --body $ClientId
gh variable set AZURE_TENANT_ID --env $Environment --repo $Repo --body $Tenant
gh variable set AZURE_SUBSCRIPTION_ID --env $Environment --repo $Repo --body $Subscription

Write-Host ""
Write-Host "== Done. Values for Terraform (not secrets):"
Write-Host "  state storage account : $StateAccount"
Write-Host "  state container       : $StateContainer"
Write-Host "  github identity       : $GitHubIdentity (clientId $ClientId)"
