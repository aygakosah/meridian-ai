# Week 2 platform: dev environment on Azure

Goal: `/ask` answering from a public HTTPS URL in Azure, with every resource defined in Terraform
and deployments driven by GitHub Actions without any stored secret.

## Picture

```mermaid
flowchart LR
  subgraph GH[GitHub]
    PR[PR merged to main] --> WF[deploy-dev workflow]
  end
  WF -- "1. OIDC token (no secret)" --> ENTRA[Entra ID app<br/>gh-meridian-dev]
  WF -- "2. push image" --> REG[(Container registry<br/>ADR-001 decides)]
  WF -- "3. new revision" --> CA

  subgraph RG[rg-meridian-dev-uks · UK South]
    CA[Container App<br/>knowledge · scale 0..1] -- "managed identity<br/>(OpenAI User role)" --> FDY[Foundry resource<br/>gpt-4.1-mini]
    CA -- logs --> LAW[(Log Analytics<br/>+ App Insights)]
    UAMI[User-assigned<br/>managed identity] -.attached to.- CA
  end

  subgraph ST[rg-meridian-tfstate]
    SA[(Storage account<br/>Terraform state)]
  end

  DEV[You: terraform plan/apply] --> SA
  DEV --> RG
  USER[Staff browser / curl] -- HTTPS --> CA
```

## Who does what

| Step | Done by | Identity | Why that one |
|---|---|---|---|
| Create state storage + GitHub identity (bootstrap, once) | You, `az` CLI | Your account | Terraform can't store its state in a storage account that Terraform hasn't created yet (chicken and egg) |
| Create/change Azure resources | You, `terraform apply` | Your account | Infra changes are rare and reviewed; CI runs `plan` later (stretch) |
| Ship a new app version | GitHub Actions on merge to `main` | `gh-meridian-dev` via OIDC | No secret to leak; can only push images and update this one app |
| App calls the model | Container App at runtime | User-assigned managed identity | Replaces `KA_DEV_ACCESS_TOKEN`; least privilege: OpenAI User role on one resource |

## Trade-offs to know

- **Scale to zero** costs nothing while idle, but the first request after a quiet period waits a few
  seconds (cold start). That's fine for dev. For a demo to Tom, warm it up first or set min replicas to 1 for the day.
- **Terraform sets the image once; CI changes it after that.** We tell Terraform to ignore the image
  (`lifecycle.ignore_changes`) so `apply` doesn't roll the app back to an old version.
- **Importing** the Foundry resource you made by hand puts it under Terraform without recreating it.
  The deployment and endpoint stay the same.
- **Key Vault is deferred.** We have no secrets (everything is Entra ID). Add it the day a secret appears.
  Adding it now would be over-engineering.
