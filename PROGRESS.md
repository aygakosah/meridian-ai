# Progress
Current week: 0 (pre-start) | Phase: 0 – Setup | Mode: teach

## This week (Week 0: 2–6 Dec 2026, setup + primer)
- [x] Install `uv` 0.13.12, Azure CLI 2.94.0, Terraform 1.17.2, GitHub CLI 2.106.0 (2026-12-02)
- [ ] `make`: winget download failed (0x80072f0d, certificate error on SourceForge). Not needed until Week 2; fallback = `uv run` task scripts
- [x] Docker Desktop running; `hello-world` container works (2026-12-02)
- [x] Azure **budget** `meridian-monthly`: 50 **USD**/month (≈ £39) at billing-account scope covering the Pay-As-You-Go subscription; alerts actual 50/80/100% + forecast 100% (2026-12-02)
- [x] `az login` (tenant `gideonakosah37.onmicrosoft.com`, default = Pay-As-You-Go sub, no spending limit) and `gh auth login` (2026-12-02)
- Note: a second **Free Trial** subscription exists (spending limit on, 30-day credit). Not used for the programme; optional sandbox until its credit expires.
- [x] `git init`, first commit `a27bf94`, private repo `aygakosah/meridian-ai` created and pushed (2026-12-02)
- [x] Primer A: type hints, dataclasses, pytest, mypy strict, ruff, `primer/shipping.py` + 13 tests green (2026-12-02). Learner asked to move faster on fundamentals → Claude fast-tracks generic Python/tooling and explains it; learner still writes core AI logic first.
- [ ] Primer B (≈2 h): Git branch → commit → push → PR → merge on GitHub (one tiny PR)
- [ ] Primer C (≈2 h): what an HTTP API is; run a "hello" FastAPI app locally with `uv run`
- [ ] Primer D (≈1 h): `async`/`await` in 20 lines; why web servers use it

## Done
- 2026-12-02: Session 0 — level check, machine check, CLAUDE.md, PROGRESS.md, repo skeleton

## Adjusted plan (from Session 0)
Learner profile: Python beginner, no API/Docker/CI/IaC experience, LLMs via chat only, some customer-facing experience, 15–20 h/week, UK + remote.

**What changed vs MASTER_PROMPT and why**
1. **Week 0 primer added** (2–6 Dec). The original Week 1 assumes Python, Docker, CI and IaC fluency at once.
2. **Week 1 split across Weeks 1–2.** Week 1 = local FastAPI + first Foundry model call + Docker + CI (lint/test). Week 2 = Terraform + OIDC deploy pipeline (Claude scaffolds more of the infra; you read and explain every block). Original Week 2 LLM-engineering items move into Week 2's second half and Week 3.
3. **Weeks 3–4 (holidays) = RAG at a gentler pace + catch-up buffer.** Agentic RAG moves to the start of Week 5 if needed.
4. **Fewer stretch goals.** Each week keeps its core pattern; extras are marked (S) and are **dropped by default** unless you are ahead.
5. **AI-103 decision gate in Week 6:** sit in Week 7 if the official practice assessment is ≥ 75%, otherwise move the exam to Week 8–9 (it does not block the build).
6. **AB-100 depends on AI-103.** AB-100 (expert) needs one associate cert. A Microsoft Q&A answer (Aug 2026) lists AI-103 as qualifying. **Verify on the official certification page before booking.**
7. **Cost guard:** AI Search (Basic ≈ £60+/month) and API Management (non-Consumption tiers) can bust a £50 budget on their own. Use the free/Consumption tiers or create→use→destroy the same day. Confirm prices with the Azure pricing calculator before each one.

**Week-by-week (adjusted)**

| Wk | Dates | Core (must do) | Stretch (S), dropped by default |
|---|---|---|---|
| 0 | 2–6 Dec | Tools, budget, Git/Python/HTTP/async primer | — |
| 1 | 7–13 Dec | FastAPI `/health` + `/ask` calling one Foundry model (locally); Dockerfile; CI lint+test; `/stakeholder Priya` + `Tom` → `discovery-01.md`; use-case scoring (8 cases) | — |
| 2 | 14–20 Dec | Terraform (RG, ACR, Container Apps env, Key Vault, Log Analytics/App Insights, UAMI, Foundry project + deployment), remote state, OIDC deploy to dev → **`/ask` live from cloud URL**; ADR-001; versioned prompts + structured output (ticket triage, pattern 1) | — |
| 3 | 21–27 Dec (light) | Router small/strong model (pattern 2); retries, token/cost logging; eval harness v0 (≈30 golden cases); ADR-002 model selection | APIM AI gateway (moves to Wk 11), semantic caching |
| 4 | 28 Dec–3 Jan (light) | RAG I: Blob ingestion, Document Intelligence, 2 chunking strategies, AI Search hybrid, `/knowledge/ask` with citations (pattern 3); PRD v1 | 3rd chunking strategy, Blob-triggered Function (manual ingestion is fine) |
| 5 | 4–10 Jan | RAG II: retrieval + generation evals, **CI eval gate**, security trimming, agentic RAG (pattern 4); demo script + known limitations. **GATE 1** | GraphRAG |
| 6 | 11–17 Jan | Postgres ERP + synthetic data; MCP server (read tools, auth) (pattern 6); ops analyst agent on Agent Framework/Foundry Agent Service (pattern 5); safe text-to-SQL (pattern 7); agent-tool-security ADR; **AI-103 practice assessment → decision gate** | LangGraph twin of the agent |
| 7 | 18–24 Jan | AP pipeline: extraction → PO match → orchestrator-workers + evaluator-optimizer (pattern 8) → durable HITL approval > £5k (pattern 9); Service Bus + DLQ; ROI model + runbook; **sit AI-103** (if gate passed) | 100-invoice STP run (50 is fine) |
| 8 | 25–31 Jan | Multi-agent disruption team: sequential, concurrent, handoff (pattern 10); simple memory (pattern 11); multi-agent ADR. **GATE 2**: three workflows in dev with evals | Group chat, Magentic, A2A with LangGraph |
| 9 | 1–7 Feb | LLMOps + safety: OTel GenAI tracing, workbook (cost per task), Content Safety + Prompt Shields, indirect prompt-injection tests, red-team run; threat model; `/stakeholder Helen` | Scheduled PyRIT workflow, online evals |
| 10 | 8–14 Feb | Copilot Studio Teams assistant + MCP connection; M365 declarative agent; Power Platform pipeline (pattern 12); build vs extend ADR; autonomous late-shipment monitor with kill switch (pattern 13) | Dynamics 365 click-through, computer-use agent, Voice Live |
| 11 | 15–21 Feb | dev → staging → prod with approvals; canary via revisions; PR-review agent (pattern 14); DR/rollback drill; Well-Architected review. **GATE 3: `v1.0.0`** | k6 load test, private endpoints, fine-tune experiment, Bicep comparison, APIM gateway |
| 12 | 22–28 Feb | FDE speed run (scoped to 1 workflow); ROI/TCO deck; governance pack; adoption plan; AB-100 practice assessment + daily `/quiz ab-100` | CoE charter |
| 13 | 1–7 Mar | Case studies (4 roles), CV bullets, MkDocs site, demo script, final cost report + teardown; `/mock` × 4 roles (repeat your top target role); **sit AB-100** | Demo video |

Accounts still needed: Azure budget alert (Week 0); Dynamics 365 trial (start ~Week 10 only if doing the stretch, since trials expire after 30 days).

## Patterns checklist
| # | Pattern | Meridian use | Wk (adj.) | Code | Eval | ADR |
|---|---|---|---|---|---|---|
| 1 | Prompt and response (structured output) | Ticket triage | 2 | ☐ | ☐ | ☐ |
| 2 | Prompt chaining and routing | Model router | 3 | ☐ | ☐ | ☐ |
| 3 | RAG knowledge agent | Policy assistant | 4 | ☐ | ☐ | ☐ |
| 4 | Agentic RAG | Multi-hop questions | 5 | ☐ | ☐ | ☐ |
| 5 | Tool-calling (ReAct) agent | Ops analyst | 6 | ☐ | ☐ | ☐ |
| 6 | MCP server and client | ERP tools | 6 | ☐ | ☐ | ☐ |
| 7 | Text-to-SQL data agent | Supplier analytics | 6 | ☐ | ☐ | ☐ |
| 8 | Orchestrator-workers, evaluator-optimizer | Invoice validation | 7 | ☐ | ☐ | ☐ |
| 9 | Human-in-the-loop durable workflow | AP approvals | 7 | ☐ | ☐ | ☐ |
| 10 | Multi-agent orchestration (3 core styles; 5 is S) | Disruption team | 8 | ☐ | ☐ | ☐ |
| 11 | Memory (A2A is S) | Cross-runtime collaboration | 8 | ☐ | ☐ | ☐ |
| 12 | Low-code / M365 agents | Teams staff assistant | 10 | ☐ | ☐ | ☐ |
| 13 | Autonomous event-triggered agent | Late-shipment monitor | 10 | ☐ | ☐ | ☐ |
| 14 | Coding agent (computer-use, voice are S) | PR review | 11 | ☐ | ☐ | ☐ |

## Quiz log
| Date | Topic | Score | Weak spots |
|---|---|---|---|
| 2026-12-02 | Primer A check (DI, exception handling, batch failure) | 2.5/3 | Bare `except` risks: hides real bugs, catches BaseException (Ctrl+C). Strong: dependency injection |

## Weak spots to revisit
- (Baseline from Session 0) Python typing/async/testing, HTTP APIs, Docker, CI/CD, IaC, LLM APIs.

## Cost log
| Date | Est. monthly spend | Actions |
|---|---|---|
| 2026-12-02 | £0 (nothing deployed, 0 resource groups) | Budget set: $50/month, alerts 50/80/100% + forecast 100% |

## Cert readiness
- AI-103: 0% (not started). Target: Week 7, with a decision gate in Week 6.
- AB-100: 0% (not started). Plan 0% · Design 0% · Deploy 0%. Target: Week 13 (needs AI-103 first).
