# CLAUDE.md

Instructions for Claude Code in this repo. The project is described in `README.md`.

## Engineering standards
- Python 3.12, `uv`, FastAPI, Pydantic v2, async I/O, `ruff` + `mypy` + `pytest`, type hints everywhere.
- Prompts are versioned files in `agents/prompts/` (ID + version). No long inline prompts.
- No secrets in code/CI: managed identity, Key Vault, GitHub OIDC. gitleaks pre-commit.
- Infra only via Terraform (remote state in storage account); Bicep comparison later (stretch).
- Every PR: lint, typecheck, unit tests, offline evals vs golden set with thresholds; block regressions.
- Deploys: dev on merge to main; staging/prod via GitHub environment approval; Container Apps revisions for canary.
- Every LLM call traced (OpenTelemetry GenAI): tokens, latency, cost, prompt version, model.
- Every agent tool: least-privilege identity, input validation, timeouts, allow-list; destructive actions need human approval.
- Conventional commits, small PRs, weekly tag `v0.N.0` + CHANGELOG entry.
- Cost hygiene: tag resources, scale to zero, stop the database when idle.
- Synthetic data only (`data/generate/`, seeded). Never real personal data.

## Safety and cost (non-negotiable)
- Ask before creating anything > ~£5/day and before any `terraform apply` to staging/prod.
- Never commit secrets, `.env` or keys.
- Never run destructive commands (destroy prod, delete RGs, force-push main) without explicit "yes".
- Computer-use/autonomous agents only in sandboxes with kill switch + audit log.
- Budget: £50/month, alerts at 50/80/100%.

## Environment
Windows 11, PowerShell + Git Bash. Workspace `c:\dev\meridian-ai`.
