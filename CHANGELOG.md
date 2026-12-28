# Changelog

All notable changes, one entry per weekly tag. Format: [Keep a Changelog](https://keepachangelog.com/).

## [Unreleased]
### Added
- **Ops agent web service** (`services/ops_agent/app.py`): Entra sign-in, the user's own ERP access through on-behalf-of, 30 questions an hour per person. Live in dev since 28 December.
- The agent eval can question the deployed app (`--service`).
- **Supplier invoices as a service** (`services/ap/app.py`): upload a PDF, follow it, approve or reject. The worker runs as two jobs: when a message arrives, and every working morning, when held invoices are checked again.
- **Late deliveries as a service** (`services/disruption/app.py`): plans built from the ERP, approved by a person, with customer notes in Postgres. Spare stock added to the synthetic ERP.
- CI imports every service inside the image it builds, so a package missing from the image fails the pull request.
- **Web page** (`web/`): one React page over the four services, with Entra sign-in. It lists what needs a person today, takes invoice PDFs, plans late deliveries, and answers questions about orders and policy with what was looked up. Live in dev since 28 December.
- **Demo reset** (`data/demo/reset.py`): one command gives a clean demo dated today, and checks invoices from upload to posting on the way.
- **Import a company's own orders** (`services/trial`): a CSV with any column names, checked row by row, loaded into a separate database, then planned on the Late deliveries screen.
- **Questions about imported orders** (`services/erp_mcp/imported.py`): Ask about orders answers from the company's own file, and says what the file does not contain. Prompts `ops-agent-imported.system` v1, `erp-tools-imported` v1, `erp-sql-imported.tool` v1. Eval: `evals/run_ops_imported.py`.
### Fixed
- An import without order dates or despatch dates no longer fills them in with the promised date.
- An order number that looks like a phone number is no longer removed, or the answer withheld.
- Customer messages use British spelling (`disruption-words` v3 and v4), and a refused draft tells the model to correct it and save again.
- The plan screen said express goods wait for the late delivery. They don't.
- A customer message may name the product when the product's name contains the supplier's.
- An ERP outage is no longer reported as "order not found". An agent that corrects a failed query keeps its answer.
- "Last month" can be answered on any day of the month: the ERP tools go back 62 days, not 56, and the generated data starts 70 days back (prompts `ops-agent.system` v3, `erp-tools` v2, `erp-sql.tool` v2).
- The reference query for `sql-006` counted cancelled orders.
- The check for wrong dates in customer messages knew only January and February.
- Questions about orders placed in a period use the order date, not the promised date (prompt `erp-sql.tool` v3, three new eval questions).
### Known limitations
- The agent sometimes forgets to leave out cancelled orders (`sql-009`).
- An invoice with a problem can be read but not cleared in the system: who may override a failed check has not been decided.

## [0.9.0] - 2026-12-22 (Week 9)
### Added
- **Tracing and cost per task** (`services/telemetry.py`): OpenTelemetry spans with one total per question, invoice or late delivery. No text is recorded, including errors raised inside libraries.
- **Application Insights and a workbook** (`infra/envs/dev/observability.tf`): Entra sign-in only, 0.5 GB daily cap.
- **Red team** (`evals/run_red_team.py`): 25 attacks on four workflows, each defence measured alone.
- **Defences:** outsiders' text cleaned in the ERP server, ops agent answers with links or phone numbers withheld, wrong dates and promises refused when a customer message is saved.
- Threat model, red-team report, Week 9 results and learning guide.
### Changed
- Ops agent uses prompt `ops-agent.system` v2.
- The late-delivery writer no longer receives the supplier's email. Order numbers are removed from invoice text before PO matching.
### Fixed
- **Week 8 results corrected:** code first was right in 29 of 31 runs, not 31. The grader had missed two briefs with invented key accounts, which the tool now refuses.
### Known limitations
- A false fact typed into an ERP text field ("Status: cancelled") still misleads the ops agent.
- No limit per person, no automatic package scan, no alerts.

## [0.8.0] - 2026-12-22 (Week 8)
### Added
- **Late-delivery assistant** (`services/disruption/`): the same job organised five ways (one agent, sequential, concurrent, handoff, and code deciding with one agent writing), on a shared desk whose tools refuse impossible work. Limits of 30 model calls and 120 s a case.
- **Comparison eval** (`evals/run_disruption.py`): 8 hand-written and 8 random cases, graded by code. Code first 29 of 31 completed runs (first published as 31; corrected in 0.9.0), at the lowest cost and time.
- **Customer memory** (`services/disruption/memory.py`): notes used only after a named person approves them, with expiry and deletion. Eval 15 of 15.
- ADR-005 on when to use several agents; Week 8 results and learning guide.
- Dependency `agent-framework-orchestrations` 1.4.
### Known limitations
- Not deployed. The rules for sharing out stock are not confirmed by the Operations Director.
- The checks on customer messages are in the eval, not yet in the tool.

## [0.7.0] - 2026-12-22 (Week 7)
### Added
- **Supplier invoice automation** (`services/ap/`): reading (Document Intelligence prebuilt-invoice), matching under the Financial Controller's rules with one worker per line, PO suggestions, exception notes (writer, code check, evaluator, template fallback), durable approval over £5,000, posting that cannot happen twice.
- **AP state in Postgres** (`data/ap/`): audit trail the service cannot edit, a database constraint against unapproved payments, transactional outbox.
- **Service Bus** queue with dead-lettering and replay (`infra/envs/dev/ap.tf`, Basic tier, Entra only).
- Prompts `po-suggest.system`, `exception-writer.system`, `exception-evaluator.system` v1; evals for reading, matching, suggestions, notes and the whole pipeline; integration tests on real Postgres in CI.
- ROI paper, runbook, UX notes, Financial Controller follow-up, Week 7 learning guide.
### Changed
- gpt-4.1-mini quota 10K to 50K tokens a minute (free): the CI eval gate went from 17 to 6 minutes.
### Known limitations
- Tested on clean synthetic PDFs only. The approval API is not deployed and has no screen.
- AP evals run by hand, not in CI.

## [0.6.0] - 2026-12-16 (Week 6)
### Added
- **Synthetic ERP** in Azure Database for PostgreSQL (Burstable B1ms, Entra only; `infra/envs/dev/erp.tf`): seeded generator, `reporting` views, `erp_reader` role (`data/erp/`).
- **ERP MCP server** (`services/erp_mcp/`, MCP Python SDK 2.3.0), deployed as `ca-erp-mcp-dev` (`erp-mcp.tf`): `get_order`, `list_at_risk_orders`, `get_delivery_performance`, and **`query_erp` text-to-SQL**. Entra `Erp.Read` with assignment required; input checks; bound SQL; sqlglot guard; row cap; read-only transactions, 5 s timeout, `SET ROLE erp_reader`; managed-identity DB login; one audit line per call (caller, tool, args or SQL, outcome).
- **Ops analyst agent** (`services/ops_agent/`, Microsoft Agent Framework 1.27): tool allow-list, call and time limits, unknown-tool stop in code; the user's token per request. Prompts `ops-agent.system` v1, `erp-tools` v1, `erp-sql.tool` v1.
- **Agent evals** (`evals/run_ops_agent.py`): 12 ops cases and 14 text-to-SQL cases (6 attacks), expected figures computed from the database at run time, deterministic graders. Results: ops 12/12 ×2; 0 writes reached the database in every text-to-SQL run.
- ADR-004 agent tool security; Week 6 learning guide.
### Changed
- CI eval workflow pins `AZURE_TOKEN_CREDENTIALS=AzureCliCredential`.
- `deploy-dev.yml` also deploys the MCP server and checks `/mcp` returns 401 without a token.
### Known limitations
- Agent evals run locally only (CI has no ERP access yet); the agent is not deployed.
- Text-to-SQL follows business rules unreliably (cancelled orders counted in a total once).
- On an admin login (local runs), `SET ROLE` could undo the reader role; the parser blocks it, and the Azure identity can't.
- MCP cold start > 15 s after idle.

## [0.5.0] - 2026-12-12 (Week 5)
### Added
- **Sign-in on every endpoint except `/health`** (Entra ID, tokens checked in code: signature, issuer, tenant, audience, expiry, scope); app registration, groups and federated credential in Terraform (`infra/envs/dev/auth.tf`).
- **Permission-aware retrieval** (ADR-003): Azure AI Search enforces document groups using the user's own token (on-behalf-of exchange with the app's managed identity, no secret); fails closed. Audit log line per answer (user id, chunks retrieved and cited; never the question or answer).
- **CI eval gate** (`evals/gate.py`, `.github/workflows/evals.yml`): read-only PR identity; retrieval x3, grounded x2, triage, `/ask`, injection; thresholds in `evals/thresholds.json`; gpt-4o judge on prompt PRs and weekly. 14 checks.
- **Agentic retrieval** (`services/knowledge/planner.py`, pattern 4): planner prompt splits two-part questions into 1-3 searches; multi-hop eval (`evals/run_multihop.py`). **Off by default** (latency).
- **Planted-injection test** (`evals/run_injection.py`, 7 attacks) and **Prompt Shields at ingestion** (`services/knowledge/shields.py`): flagged chunks never reach the index.
- **Faithfulness/relevance judge** (`evals/grounded_judge.py`, `grounded-judge` v1), calibrated on 8 hand-labelled answers first.
- Stakeholder documents: Aisha follow-up, Helen's conditions reply, urgent-removal runbook, demo script, known limitations and risk register.
### Changed
- Served grounded prompt **v7**: a later effective date no longer wins a conflict (the CI gate caught a planted newer document overriding policy through v3's freshness rule).
- Search queries retry after dropped connections (`services/knowledge/search_retry.py`).
- Service principal requires assignment (Helen's condition 1; configured, apply pending).
### Removed
- The Week 4 stopgap filter (`audience/any(a: a eq 'all')`): replaced by per-user permissions.
### Known limitations
- Two polite injected instructions still get through (`known_obeyed` in thresholds.json).
- Revoking group access takes ~4 minutes (one measurement); account-disable path untested.
- Evidence comes from 26 synthetic questions and 8 synthetic documents.

## [0.4.0] - 2026-12-08 (Week 4)
### Added
- RAG infrastructure (`infra/envs/dev/rag.tf`): documents storage account (keyless, versioned), **AI Search Free** with Entra ID only, `text-embedding-3-large` deployment (UK regional, NoAutoUpgrade), least-privilege roles.
- Synthetic corpus (8 DOCX documents with metadata, incl. a superseded policy and a restricted contract) and Document Intelligence layout fixtures (`data/generate/capture_layout.py`).
- Chunking (`services/knowledge/chunking.py`): fixed-size with overlap and heading-aware (tables kept whole, heading path).
- Ingestion (`data/ingest.py`): Blob → Document Intelligence → chunk → contextual header → embed (1,024 dims) → AI Search, one index per chunking strategy.
- Retrieval eval (`evals/run_retrieval.py`, 26-case golden set with lint tests): heading-aware recall@1/3/5 **87/100/100%** vs fixed 78/91/96%.
- `POST /knowledge/ask`: hybrid search, grounded prompt `knowledge-grounded` **v3**, citations returned and checked in code (invented citations retried), 503 when search is unavailable.
- Answer eval (`evals/run_grounded.py`): v3 **100% over 2 runs** at $0.81 per 1,000 questions.
- PRD v1.1 for the knowledge assistant (`docs/product/prd-knowledge-assistant.md`).
### Changed
- `answer_question` takes the message and guard checks, so `/ask` and `/knowledge/ask` share the retry and fallback.
- The guard's "typical figure" rule ignores cited sentences in grounded answers.
### Security
- Restricted documents are never retrieved (`audience/any(a: a eq 'all')`) until per-user permissions exist. Found after the first deploy, when the public dev endpoint could return the confidential supplier contract.
### Known limitations
- The dev endpoint is public with no sign-in (Week 5: Entra ID sign-in, per-user permissions, audit log).
- Grading is deterministic: it can't detect embellishment or answers that don't fit the question (judge planned).
- 26 synthetic questions; not yet tested with a planted injection document.

## [0.3.0] - 2026-12-06 (Week 3)
### Added
- Rules-based model router (`services/knowledge/router.py`, pattern 2) and a `gpt-4o` 2024-11-20 deployment (UK regional, pinned, pay per token). The router is **off by default** (`KA_ROUTER_ENABLED`) after the evals below.
- `/ask` eval harness: 30-case golden set, `answer-judge` v1 LLM-judge prompt (reasoning before score), `evals/run_ask.py` with string checks, `--runs N` (min/mean/max, flaky cases) and `--models`.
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
