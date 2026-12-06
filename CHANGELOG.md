# Changelog

All notable changes, one entry per weekly tag. Format: [Keep a Changelog](https://keepachangelog.com/).

## [0.3.0] - 2026-12-06 (Week 3)
### Added
- Rules-based model router (`services/knowledge/router.py`, pattern 2) and a `gpt-4o` 2024-11-20 deployment (UK regional, pinned, pay per token). The router is **off by default** (`KA_ROUTER_ENABLED`) after the evals below.
- `/ask` eval harness: 30-case golden set (learner), `answer-judge` v1 LLM-judge prompt (reasoning before score), `evals/run_ask.py` with string checks, `--runs N` (min/mean/max, flaky cases) and `--models`.
- Output guard (`services/knowledge/guard.py`, `ask.py`): blocks NI numbers, invented contacts, health details repeated from the question and hedged "typical" durations. One corrective retry, then a safe fallback. `/ask` returns `guard`.
- ADR-002 model selection and data residency (decision 1 revised to 1b; decision 2 blocked on contract review).
### Changed
- `/ask` serves `knowledge-assistant` **v3** on gpt-4.1-mini only: **99% over 3 runs at $0.48 per 1k questions** (routed: 92% at $1.21; gpt-4o: 96% at $2.66).
- Cost logging uses UK South **regional** prices (the old defaults were global, 21% low).
- `/ask` returns 400 (not 500) when Azure's content filter blocks a request.
### Known limitations
- The judge is gpt-4o (self-preference bias); 30 cases; injection cases can't be judged (the filter blocks the judge).
- Eval-run latency p50 ~4.5–5 s vs ~1 s for spaced calls: unexplained, to investigate with tracing (Week 9).
- Both UK-processed models retire on 14 Apr 2027 (ADR-002 decision 2).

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
