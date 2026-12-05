# Changelog

All notable changes, one entry per weekly tag. Format: [Keep a Changelog](https://keepachangelog.com/).

## [0.2.0] - 2026-12-05 (Week 2)
### Added
- ADR-001: Container Apps (Consumption, scale to zero) + ACR Basic for hosting.
- Bootstrap script: Terraform remote state (keyless storage), GitHub OIDC identity with federated credential, `dev` environment.
- Terraform `infra/envs/dev`: Foundry account/project/deployment (imported), Log Analytics, ACR, Container Apps environment, knowledge app, least-privilege role assignments.
- `deploy-dev` workflow: OIDC sign-in, build + push image, new revision, smoke test. `/ask` live from the cloud URL.
- Ticket triage (pattern 1): `POST /triage` with strict structured output (`TicketTriage` schema), routing to teams in code, `<email>` data boundary, order ID verified against the email in code.
- Prompts `ticket-triage.system` v1–v3 (v3 served); 22-case synthetic golden set and `evals/run_triage.py` with per-field thresholds (category 0.95, urgency 0.87, order_id 1.0, needs_human 0.95). v3: 100% / 90.9% / 100% / 95.5%.
### Changed
- CI: terraform fmt/validate job; `checks`, `docker-build` and `terraform` are required checks on `main`.
### Known limitations
- Golden set is small (22 cases, ~5% per case); grow to ~100 before further prompt tuning.
- tri-017 (abusive email) still misses `needs_human`.
- Evals run locally, not yet in CI (needs model access from PR builds).

## [0.1.0] - 2026-12-03 (Week 1)
### Added
- Discovery note (`docs/field/discovery-01.md`) and use-case scoring matrix (`docs/product/use-case-scoring.md`).
- Knowledge assistant system prompt v1 and golden set v0 (8/9; ka-008 known limitation, fix in Week 9).
- `services/knowledge`: FastAPI `/health` + `/ask`, keyless Foundry access via Entra ID, per-call token/cost/latency log.
- Dockerfile, CI (gitleaks, ruff, mypy, pytest, docker build), pre-commit hooks.
