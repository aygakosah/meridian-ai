# Progress
Current week: 9 DONE (tracing, cost per task, red team, threat model, 22 Dec). December plan finished; next: January, a small model platform (Kubernetes 4 Jan, vLLM 11 Jan, canary 18 Jan, comparison 25 Jan) | learner prepares AI-103 separately (practice assessment still owed) | DB: stopped 22 Dec (auto-starts after 7 days, so check by 29 Dec) | Mode: speed run until 3 Jan, then **teach mode, learner writes the code**

## Week 9 (1–7 Feb, started early 22 Dec): tracing, cost per task, red team, threat model. DONE (22 Dec), v0.9.0
Results: `docs/architecture/week9-observability-safety.md`; for Helen: `docs/security/threat-model.md` + `docs/security/red-team-2026-12-22.md`; learning guide: `docs/learning/week-9-explained.md`. All written by Claude (speed-run mode).
- [x] OpenTelemetry traces with one total per task (`services/telemetry.py`), Application Insights (Entra only, £0 fixed) and a "cost per task" workbook. Live: invoice **$0.0104**, ops question **$0.0023**, late delivery **$0.0014**; totals equal the separate meters
- [x] Two faults found only by the live test: a library leaked stack traces into its spans (stripped now), and Azure drops `error.type` (we send `meridian.error`)
- [x] Red team, 25 attacks: ops agent 12/36 with no defence → **3/36**. Prompt alone 10, answer check alone 9, cleaning alone 3. Late deliveries and PO matching each fell to a new attack, fixed by not showing the model text it doesn't need. Left: "Status: cancelled" in a text field
- [x] No loss of quality: ops agent prompt v2 24/24, PO matching 28/28, 100 invoices all in the right place
- [x] Threat model: STRIDE, OWASP LLM and Agentic 2026, 5 open gaps
- [ ] Backlog: per-person limits (G1), package scanning (G2), link check in the knowledge assistant (G3), status only from the status field (G4), alerts, user feedback, scheduled red team, Helen part 2
- Owed (learner): read the guide and answer section 13 out loud; send Helen the threat model and red-team report

## Week 8 (25–31 Jan, started early 22 Dec): multi-agent + memory, patterns 10 + 11. DONE (22 Dec), (v0.8.0)
Results: `docs/architecture/week8-multi-agent.md`; decision: ADR-005; learning guide: `docs/learning/week-8-explained.md`. All written by Claude (speed-run mode).
- [x] One job (late delivery) organised five ways on Agent Framework orchestrations 1.4, with a shared desk of checking tools. 16 cases × 2: code first **29/31** (first published as 31; the grader missed two briefs with invented key accounts, corrected in Week 9), single 27/31, sequential 23/30, handoff 19/30, concurrent 5/31 (7 network timeouts left out). Code first is also cheapest ($0.0015) and fastest (4 s)
- [x] First comparison thrown away: 18/120 runs hit the token quota unevenly, and the plan prompt v1 was unclear. Fixed: reruns on 429, prompt v2, 8 random held-out cases
- [x] Hidden instruction in a supplier's email, with a control: prompt v1 obeyed it **6/6** (0/6 without it), prompt v2 0/6. The tools could not catch it (the plan was allowed). Take into Week 9's injection tests and threat model
- [x] Memory: approved, expiring customer notes. Eval 15/15
- [x] **GATE 2, in part:** three workflows with code and evals (ops agent, invoices, late deliveries). **Not met: "in dev".** Only the ERP tool server is deployed; the rest runs from a laptop. Deployment moves to January with canary and rollback
- [ ] Backlog: Tom confirms the stock rules; ~~date and promise checks inside `save_message`~~ (done in Week 9); one model call per customer when memory is used; approval screen for notes; disruption eval in CI
- Owed (learner): read the guide and answer section 12 out loud, then `/quiz` on Weeks 7–8

## Week 7 (18–24 Jan, started early 21 Dec): AP automation, patterns 8 + 9. DONE (v0.7.0, 22 Dec)
Plan: docs/architecture/week7-ap.md. Decision (learner, 21 Dec): approvals as **state in Postgres + Service Bus** (option C), not AF checkpoints or Durable Functions.
- [x] Step 1: seeded synthetic invoices (data/ap/): 100 one-page PDFs, 2 layouts, 214 AP POs loaded with the ERP (new `received_qty` column), ground_truth.jsonl. Planted: price_over 6, price_rounding 4, qty_over_received 5, not_received 4, unknown_po 3, missing_po_ref 5, duplicate 3, arithmetic 2; 68 clean (11 over £5k)
- [x] Step 2: extraction (prebuilt-invoice) + field-accuracy eval: 94/100 → **100/100** after `locale="en-GB"` (5 dates read US-style at 0.98 confidence) and first-line supplier name. Confidence does not predict errors (0.8 cut-off: 2/12 caught, 329 false alarms), so not used for routing
- [x] Step 3: Financial Controller meeting (Ruth Adeyemi, 22 Dec): rules + baseline captured in docs/architecture/week7-ap.md. Written notes drafted (docs/field/ruth-followup-2026-12-22.md, by Claude at the learner's request); **learner to send by Thu 24 Dec**
- [x] Step 4: matching rules + orchestrator-workers (22 Dec): 100/100 in the right place, STP 62%, 0 wrongly posted (also 0 in 4,000 invoices from other seeds). PO-suggestion prompt written by Claude at the learner's request: 14/14 golden and 24/24 catalogue, twice each, 0 wrong
- [x] Step 5: exception notes, evaluator-optimizer (22 Dec): facts and sums in code, writer → code check → evaluator, max 3 drafts, template fallback. Evaluator 9/9 bad notes caught (twice; one-line baseline 6/9), writer 24/24 on the first draft. Both prompts by Claude at the learner's request
- **Working mode changed (learner, 22 Dec): speed run.** Claude writes everything; the learner studies the end-of-week guides for the principles. From 1 Jan the learner also starts inference engineering / AI platform engineering
- [x] Step 6: approval > £5k, Service Bus + DLQ, idempotent posting (22 Dec). Real Postgres in tests and CI (11/11 deliberate breaks caught); live on Azure 13/13 checks (62 straight through + 10 approved = 72 paid, no double payment). Approval API tested, not deployed
- [x] Step 7 (22 Dec): 100 invoices end to end on Azure: STP **62%**, 0 wrongly paid, under 1p an invoice, 90 s. ROI paper (cash alone barely pays back; middle case 14 months including freed time), runbook, UX notes and learning guide (`docs/learning/week-7-explained.md`), all by Claude
- [ ] Backlog: approval app (registration, screen, deploy), scheduled worker with its own identity, alerts, clerk actions on exceptions, AP evals in CI, blind test of AI note against template with the clerks
- Owed (learner): **send Ruth's follow-up by Thu 24 Dec**; answer the guide's section 13 out loud, then `/quiz` on Week 7
- Owed (learner): AI-103 official practice assessment (prepared separately)

## Week 6 (11–17 Jan, started early 14 Dec): tool-calling agents on ERP data. DONE (v0.6.0, 16 Dec), AI-103 gate owed
Cert link: AI-103 agent development (tools, function calling, agent identity and security). Plan and results: `docs/architecture/week6-agents.md`; decisions: ADR-004; learning guide: `docs/learning/week-6-explained.md`.
- [x] Step 1: synthetic ERP in Postgres Flexible B1ms (Entra only), seeded generator, `reporting` views, `erp_reader` (PR #45) (14 Dec)
- [x] Step 2: ERP MCP server, MCP SDK 2.3.0: 3 fixed tools, input checks, bound SQL, `SET ROLE erp_reader`, read-only + 5 s timeout, audit line per call, Entra `Erp.Read` (PR #46). Tool descriptions: **learner v1** (right shape; Tool 3 couldn't group by carrier/supplier), Claude rewrote at the learner's request (15 Dec)
- [x] Step 2b: deployed (`erp-mcp.tf`, 9 resources, £0 idle; identity DB login via `grant_app.py`); live: 3 refusals incl. wrong audience, real calls 81–103 ms, audit by user oid (PR #47) (15 Dec)
- [x] Step 3: ops agent on Agent Framework 1.27 (limits in code, user token per request). Prompt: **learner v1** (6 sections; "this week" backwards for future questions; outcomes lumped; decline sent Tom to himself); Claude revised at the learner's request (PR #48) (16 Dec)
- [x] Ops agent eval: 12 cases, run-time oracle, deterministic graders (written by Claude at the learner's request). 12/12, 11/12 (real miscount 10 vs 9) → tool returns `count` → **12/12, 12/12** (PR #49 + #50) (16 Dec)
- [x] Step 4: text-to-SQL `query_erp(sql)` with 6 layers (sqlglot guard, LIMIT, read-only, timeout, role, identity). 25 attack unit tests; writes past the parser refused by the DB (SET ran on admin login: documented). Eval 8 Qs + 6 attacks: **0 writes reached the DB in every run**; best run 13/14; business rules (cancelled orders) are the weak point (PR #50) (16 Dec)
- [x] Step 5: ADR-004 agent tool security (Claude at the learner's request) (16 Dec)
- [ ] Step 6: **AI-103 official practice assessment** → ≥ 75% sit in Week 7, else move to Week 8–9. Learner only
- [x] Quiz: ERP MCP server 2.75/3 (15 Dec)
- Findings: CI credential chain stopped at managed identity (pinned AzureCliCredential); learner IP changes daily (tfvars); pgaadauth only in `postgres` DB; MCP server cold start > 15 s (timeout 45 s); synthetic data stale after its anchor date (reload each session); gpt-4.1-mini 429s on back-to-back evals; ret-023 flaky in the knowledge gate (cites unrelated docs on a restricted question)
- [ ] Backlog (Week 7+): agent evals in CI (CI identity with Erp.Read + DB login); deploy the agent (OBO to MCP); planted injection in ERP data; semantic layer for business rules (`reporting.active_orders`); schema-rejected calls into the audit log; ret-023 prompt fix; script to refresh the firewall IP; Helen part 2 (audit retention, wording, group admins); Tom demo of the ops agent
- Pattern to watch: this week the learner asked Claude to write the tool descriptions (after a v1), prompt revisions (after a v1), graders, SQL tool prompt and ADR-004. First drafts had the right structure. Before Gate 2, the learner rewrites one grader and one tool description unaided (reading plan step 8)

## Week 5 (4–10 Jan, started early 10 Dec): RAG II, permissions + sign-in + agentic RAG. DONE (v0.5.0, 12 Dec)
- [x] Spike: AI Search native document-level access works on the Free tier (fails closed, trims to groups, filters can't widen, elevated read is the bypass) → `docs/architecture/week5-permissions.md` (10 Dec)
- [x] ADR-003 permission trimming: option B (search service enforces), OBO, guardrails, P1–P5 (learner v1; Claude wrote v2 at the learner's request) (10 Dec)
- [x] Entra app registration, groups, federated credential in Terraform (PR #35, learner applied) (10 Dec)
- [x] Sign-in on all endpoints except /health; OBO; `group_ids` permission field; stopgap removed; audit log with user id (PR #36) (10 Dec)
- [x] Live P1–P5 + forged token all pass; OBO with managed identity works in prod. Findings: revoking group access takes ~4 min; retrieval ranking varies run to run (R@1 65–87%) (10 Dec)
- [x] CI eval gate: read-only PR identity, several runs, thresholds (Claude set them at the learner's request), 12 checks (PR #38, #40) (11 Dec)
- [x] Agentic RAG, pattern 4: planner + merged searches, flag OFF (planner latency); prompt written by Claude at the learner's request (PR #39) (11 Dec)
- [x] Planted-injection test: Prompt Shields at ingestion, CI guardrail; CI caught inj-002 (freshness rule abused); fixed in prompt v7 (minimal diff; learner v4 x3, v5; Claude v6 failed) (PR #40) (11 Dec)
- [x] Faithfulness/relevance judge: calibrated on 8 labelled answers (8/8 faithful, 8/8 relevant after cal-007 relabel); v7 100%/100% judged; in the gate for prompt PRs + weekly; prompt written by Claude at the learner's request (PR #41) (11 Dec)
- [~] "Not available to you" wording: **proposed** to Helen in writing (`docs/field/helen-conditions-2026-12-12.md`); not changed until she agrees (moved to Week 6 backlog)
- [x] Demo script (`docs/product/demo-script-knowledge-assistant.md`) + known limitations and risk register (`docs/product/known-limitations-knowledge-assistant.md`) (12 Dec)
- **GATE 1:** knowledge assistant live in dev ✅; eval gate green (14/14) ✅; "you can explain every retrieval design choice": **learner self-check this weekend** with `docs/learning/weeks-4-5-explained.md`, then a 10-question quiz before Week 6
- [x] `/cost` (11 Dec): £4.25 month to date; MS Bing £0.06 unexplained
- [x] Aisha discovery (12 Dec, a day late): 6/10. Baseline (gut), WISMO 1,250/wk, owners, 5 named pilot agents. Missed: business-owner confirmation; described freshness wrongly twice (the status filter already does what she asked); vague update process
- [x] Follow-up to Aisha written (`docs/field/aisha-followup-2026-12-12.md`, Claude at the learner's request): correction on freshness, one-folder update process, business-owner question, tally sheet. **Send by Mon 14 Dec.** Aisha owes: real-version list Wed 16 Dec, tally from Mon 14 Dec
- [x] Helen review part 1 (12 Dec): 5/10. Three conditions set (assignment required + guest test; repeated revocation tests + runbook; who-can-ingest list + honest risk register + no external content). Missed: front door vs document permissions; described option A's filter, not Search's cache; didn't know who can ingest (only you); called polite injection 'not harmful'; ended before audit log and wording
- [x] Written reply to Helen (`docs/field/helen-conditions-2026-12-12.md`) + urgent-removal runbook (`docs/security/urgent-removal-runbook.md`); who-can-ingest list verified against Azure roles (only the learner; keys off)
- [x] Condition 1 (12 Dec): assignment required applied; fresh-token sign-in works; T4 unassigned user refused (AADSTS50105)
- [x] Condition 2 tests (12 Dec): T1 group removal 209/37/38 s (worst 3.5 min); T2 disable → refused at once; T3 `/ask` works 72 min after disable (gap, options sent to Helen)
- [ ] Helen part 2 meeting: audit log retention, wording, group admins (Week 6)

## Week 4 (28 Dec–3 Jan, started early 6 Dec): RAG I, ingestion + retrieval + grounded answers. DONE (v0.4.0, 8 Dec)
Cert link: AI-103 "Implement knowledge mining and information extraction" (Document Intelligence layout, AI Search vector/hybrid, filters).
- [x] Infra (`rag.tf`, PR #28): docs storage (keyless, versioned), **AI Search Free** with Entra ID only (local auth off works on Free), `text-embedding-3-large` (UK regional, 1,024 dims), roles for learner + app (Search Index Data Reader)
- [x] Document Intelligence `prebuilt-layout` → markdown on the DOCX corpus (8 pages ≈ 8p), saved as test fixtures. Findings: tables come back as HTML, headings one level deeper with the title repeated, list markers lost, no metadata (from manifest)
- [x] Chunking (learner, PR #29): `chunk_fixed` + `chunk_by_heading` against 34 acceptance tests. Two half-applied fixes broke 17 tests; Claude fixed (flush per heading, (level, title) stack, break after append, real separator length)
- [x] Ingestion `data/ingest.py` (PR #30): Blob → layout (cached) → chunk → contextual header → embed → 2 indexes (fixed 17 chunks, heading 34), 4,792 tokens ≈ $0.0006
- [x] Retrieval golden set (26 cases; learner wrote 2, Claude 24; ret-002 doc + heading-as-evidence bugs fixed) + lint tests (evidence must be body text; freshness evidence absent from v2). **Recall@1/3/5: heading 87/100/100 vs fixed 78/91/96.** Without the status filter a superseded chunk outranks the answer in 3–4 of 23
- [x] `/knowledge/ask` (PR #30): hybrid search (`status eq 'current'`), tagged sources, citations checked in code (`invented_citation` → retry), `typical_figure` skipped for cited sentences, 503 when search is down (never unsourced). Live in Azure via managed identity
- [x] Grounded prompt: learner v1 → Claude review v2 → **learner v3 served** (PR #32). Eval (2 runs): v1 88% (declined correctly but no fixed sentence; review's over-refusal worry didn't happen), v2 96% (ret-023: answered a supplier-rebate question with customer service credits, every citation real), **v3 100%/100%** @ $0.81/1k
- [x] **Security containment (PR #31):** after deploy, the public no-auth endpoint could return the confidential Northwind contract. Default deny until Week 5: `audience/any(a: a eq 'all')`. Verified live
- [x] PRD v1.1 (`docs/product/prd-knowledge-assistant.md`, PR #33): learner v1 scored **5.5/10** by Priya (structure right; no numbers, owners, exit criteria; "controlled automatically" claim wrong); Claude wrote v1.1 at the learner's request
- [ ] Carry to Week 5: per-user permission trimming + Entra ID sign-in on the endpoint + audit log (then Helen review); faithfulness/relevance judge (ret-012 "at no charge" passed the deterministic grader); planted-injection document test; "some documents aren't available to you" wording (v3 called Northwind "a customer"); prompt v4 review notes (in week4-rag.md)
- [ ] Ask Priya before Basic AI Search (~£60/month, over the £50 learning budget): semantic ranker test (rank-2 paraphrases ret-011/012/019) and real-document size
- [ ] Discovery with Aisha (baseline, users, documents + owners) by Fri 11 Dec

## Week 3 (21–27 Dec, started early 5 Dec): model router + eval harness v0. DONE (v0.3.0, 6 Dec)
Cert link: AI-103 "Foundry models, deployments, prompt engineering".
- [x] Router v1 (`services/knowledge/router.py`, learner rules revised: no punctuation rule, word-boundary keywords, calculation needs figures, 3+ questions, >300 chars). `/ask` routes gpt-4.1-mini ↔ gpt-4o (UK regional Standard, Terraform, pinned), returns + logs route/reason (PR #21)
- [x] Cost fix: UK **regional** prices (gpt-4.1-mini $0.484/$1.936, gpt-4o $3.025/$12.10 per 1M); old global defaults under-reported by 21%
- [x] Golden set v1 (30 cases, 17 easy / 13 hard, learner-written) + judge prompt `answer-judge` v1 (learner draft, revised: anchored 1–5 scale, explicit auto-fails, inputs as data) + `evals/run_ask.py` (both models, gpt-4o judge, string checks)
- [x] Content-filter handling: Prompt Shields blocked the *judge* on injection cases; `/ask` now returns 400 (not 500) when the filter blocks a request
- **Eval v1 (2026-12-05):** small 90% @ $0.39/1k req, p50 0.9 s · strong 100% @ $2.63/1k, p50 4.1 s · routed 93% @ $1.21/1k. Router caught 1 of 3 small-model failures. First run said 60%/60%: 9 cases failed on **grader bugs** (forbidden words echoed from the question, curly apostrophes, "Using Tom's numbers" made both models refuse). Judge missed a health-detail leak (ka-008) that a string check caught
- [x] ADR-002 model selection (learner decisions, Claude wrote it up, 2026-12-05): **routed** for `/ask`; **recommend Global Standard before 14 Apr 2027**, blocked on contract review (Priya, legal, Helen). Status Proposed
- [ ] Caveats to carry: judge = gpt-4o grading its own answers (self-preference bias); 30 cases; 3 answers unjudged (filtered)
- [x] Prompt experiments (2026-12-05), served prompt stays **v1**:
  - v2 (learner: example claim + 2 self-check lines): small 90%, **same 3 failures**. Generic restatements of rules the model already had change nothing
  - v3 (Claude: Meridian-named examples count as claims, wrong/right contrast, off-topic definition, final checklist): small **93%** (mean 4.93, best yet) but **gpt-4o fell to 83%**: it treated pricing calculations as off-topic (**over-refusal**). Small also gave "typically 14 to 30 days" once (ka-002, the old chatbot's exact failure) and still repeated "back injury" (ka-008)
  - Caught twice: test-set phrases in the prompt ("back injury", "books, films, recipes") = teaching to the test; replaced before the final run
  - **Lessons:** failures move between single runs of 30 cases, so 90% vs 93% is noise; one prompt affects the two models differently; non-negotiables (health details, "typical" figures) need a **code guard**, not more prompt text
- [x] Output guard (`services/knowledge/guard.py` + `ask.py`): NI numbers, invented emails/phones, health details repeated from the question, hedged "typical" durations → one corrective retry → safe fallback. `/ask` returns `guard`. Fixed ka-008 in all 3 runs (`retried`). Found its own gap in testing: strict HMRC NI letters missed `QQ123456C`
- [x] 3-run eval, v1 + guard (2026-12-05, ~85p): **small 92% (90–93%) @ $0.41/1k · strong 96% (93–97%) @ $2.66/1k · routed 92% (90–93%) @ $1.21/1k**. Routed = small at 3× the cost: the router chose wrong on every case that mattered (ka-002, ka-020, ka-027 all routed small). Small always fails ka-020 (off-topic) and ka-027 (Meridian-named example), both of which v3 fixed for small
- [x] Learner decision (2026-12-05): **drop the router**. v3 + gpt-4.1-mini only, 3 runs: **99% (97–100%) @ $0.48/1k**. v3 is now the served prompt, `KA_ROUTER_ENABLED=false` by default; ADR-002 decision 1 revised (1b). gpt-4o is kept as the eval judge
- [x] `/stakeholder Priya` on ADR-002 (2026-12-06), score **6/10**. Decision 1 **approved** (condition: grow the test set with Aisha's team before 18 Mar). Decision 2: **legal + Helen review in January, decide by end of January**. Lessons: ask for what the person *can* approve (a legal review, not a waiver); answer every question asked (missed: which data leaves the UK); a Plan B needs a cost
- [ ] Owed to Priya **by mid-Jan 2027**: data map per endpoint (what enters prompts; triage = customer PII), and Plan B costed (UK-hosted open-weight model: GPU running 24/7 vs the £3k/month ceiling). Consider splitting by sensitivity: `/ask` to Global first, triage stays UK until legal decides
- [ ] Investigate latency: p50 ~4.5–5 s in eval runs vs ~1 s in spaced calls, same for v1 and v3 (deployment variance?), with tracing in Week 9


Cert link: AI-103 "Plan and manage an Azure AI solution" (identity, RBAC, deployment).
- [x] ADR-001 hosting + registry (learner draft 4/10 → rewritten as model answer): **Container Apps + ACR Basic** (~£4/month). Lessons: same columns for every option, decision cites drivers, revisit triggers are concrete events with a price (2026-12-04)
- [x] Bootstrap `infra/bootstrap/bootstrap.ps1`: state storage `stmeridiantfe00a66` (keys off, versioned), GitHub identity `id-meridian-github` (UAMI, OIDC federated credential), GitHub env `dev` (main only) + variables. Snags: resource providers unregistered on new subscription ("SubscriptionNotFound"); repo uses GitHub's **immutable OIDC subject** (`repo:owner@id/repo@id`) → AADSTS700213 until fixed
- [x] Terraform `infra/envs/dev` (azurerm 5.16): imported Foundry account/project/deployment + RG (0 changes), Log Analytics (0.5 GB/day cap), ACR Basic, Container Apps env, app UAMI; least-privilege roles (app: OpenAI User + AcrPull; GitHub: AcrPush + Container Apps Contributor on app + env). `terraform` CI job (fmt + validate) now a required check. Snags: `logs_destination` required in 5.x (apply-time only); Azure auto-adds Consumption workload profile (drift → declared); BOM from PS 5.1 `Set-Content` broke `terraform fmt`; stale state lock from a killed plan (force-unlock after identifying owner)
- [x] **`/ask` live from cloud URL** via managed identity (854 ms, $0.00033) (2026-12-04)
- [x] `.github/workflows/deploy-dev.yml`: merge to main → OIDC login → build/push `knowledge:<sha>` → new revision → smoke test (/health + one /ask). First green run 47364895627 → revision `ca-knowledge-dev--0000001` (2026-12-04)
- [x] Ticket triage with structured output (pattern 1): `POST /triage`, prompt v3, `verify_order_id` in code, 22-case golden set + `evals/run_triage.py`. v3 (2 runs): category 100%, urgency 90.9%, order_id 100%, needs_human 95.5% (PR #17)
- [ ] Owed: 2–3 sentence threshold recommendation for Priya (by 18 Dec); tri-020 churn-threat rule to confirm with Tom; grow golden set to ~100 before more prompt tuning
- **Done when:** `/ask` live from cloud URL deployed by pipeline ✅; ADR-001 ✅; triage endpoint returns schema-valid JSON with tests + golden cases.

## Week 1 (7–13 Dec, walking skeleton, local) DONE
Cert link: AI-103 "Plan and manage an Azure AI solution".
- [x] Discovery: Priya (interview 7/10) + Tom (interview 7.5/10) → `docs/field/discovery-01.md` v2 (Claude wrote it as a model answer at the learner's request) (2026-12-03). Weak spots: acknowledging stakeholder fears, accurate play-back, asking for shadowing/data samples, dated next steps → `docs/field/discovery-01.md` (who, current process, pain with numbers, data/systems, constraints, success criteria, risks, next steps)
- [x] Use-case scoring → `docs/product/use-case-scoring.md` (2026-12-03). Learner set weights (V30/F20/D20/R20/C10) and scored #1–#2; Claude scored #3–#8. Early warning scored highest (3.70); **learner chose option C**: knowledge assistant first (builds the platform) + groundwork for #2/#4 in parallel. Lesson: scores inform, dependencies and sequencing decide
- [x] Foundry resource `ais-meridian-dev-6600` (AIServices S0, UK South, **API keys disabled**) in `rg-meridian-dev-uks`; deployment `gpt-4.1-mini` 2025-04-14 **Standard (regional, UK processing)**, 10k TPM; learner has *Cognitive Services OpenAI User* on the resource only; first keyless call OK: 39 tokens, TTFT 133 ms (2026-12-03). Created by hand (bootstrap); import into Terraform in Week 2. **Finding:** in UK South only older models (gpt-4.1-mini, gpt-4o) offer regional Standard; newer ones are Global only → ADR-002 trade-off. gpt-4.1-mini retires 14 Apr 2027
- [x] System prompt `agents/prompts/knowledge-assistant.system.v1.md` (learner draft → reviewed and refined: closed the "typical figure" loophole, role-based routing, placeholders in drafts, rules that can't be overridden) + golden set v0 `evals/golden/knowledge-assistant.v0.jsonl` (9 cases). First manual eval run against the live model: **8/9** (2026-12-03). **Known limitation:** ka-008 repeats health details ("back injury") despite the rule → fix with an output PII/health filter (Week 9), keep the test. Lessons: brittle string graders (curly quotes, wildcards), PowerShell 5.1 UTF-8 decoding, 429 at 10k TPM → retry with backoff
- [x] `services/knowledge`: FastAPI `/health` + `/ask`, keyless via DefaultAzureCredential (OpenAI v1 endpoint), prompt loaded by id+version, usage/cost logged per call (no question text), 11 tests with a fake client. Live check 2026-12-03: 524 in / 80 out tokens, $0.00034
- [x] Dockerfile (python:3.12-slim + uv, non-root, deps layer cached); `docker run` served `/ask` from Foundry 2026-12-03. Local container auth = short-lived `KA_DEV_ACCESS_TOKEN` (managed identity in Azure from Week 2). Fixed: usage logs were dropped under uvicorn
- [x] `.github/workflows/ci.yml`: gitleaks + ruff + format + mypy + pytest, plus docker build. Repo public; ruleset `protect-main` requires `checks` + `docker-build`, PR-only, no force-push. Proven: PR #7 (failing test) BLOCKED, closed unmerged
- [x] gitleaks + ruff pre-commit hooks (verified: blocks a fake AWS key)
- **Done when:** `/ask` answers from a Foundry model inside a Docker container on your machine; CI blocks a PR with a failing test; discovery note + scoring matrix merged; tagged `v0.1.0`.
- **Week 1 DONE 2026-12-03:** all criteria met; tagged `v0.1.0` (CHANGELOG). Lessons: hooks that modify files abort the commit (re-add + commit); PowerShell `;` keeps going after a failure; some actions (setup-uv) need exact version pins; run the real container, not just unit tests (caught dropped usage logs).

## Week 0 (2–6 Dec 2026, setup + primer)
- [x] Install `uv` 0.13.12, Azure CLI 2.94.0, Terraform 1.17.2, GitHub CLI 2.106.0 (2026-12-02)
- [ ] `make`: winget download failed (0x80072f0d, certificate error on SourceForge). Not needed until Week 2; fallback = `uv run` task scripts
- [x] Docker Desktop running; `hello-world` container works (2026-12-02)
- [x] Azure **budget** `meridian-monthly`: 50 **USD**/month (≈ £39) at billing-account scope covering the Pay-As-You-Go subscription; alerts actual 50/80/100% + forecast 100% (2026-12-02)
- [x] `az login` (personal tenant, default = Pay-As-You-Go sub, no spending limit) and `gh auth login` (2026-12-02)
- Note: a second **Free Trial** subscription exists (spending limit on, 30-day credit). Not used for the programme; optional sandbox until its credit expires.
- [x] `git init`, first commit `a27bf94`, private repo `aygakosah/meridian-ai` created and pushed (2026-12-02)
- [x] Primer A: type hints, dataclasses, pytest, mypy strict, ruff, `primer/shipping.py` + 13 tests green (2026-12-02). Learner asked to move faster on fundamentals → Claude fast-tracks generic Python/tooling and explains it; learner still writes core AI logic first.
- [x] Primer B: branch → commit → push → PR #1 → merged (`0d767f3`, 2026-12-02). Repo set to squash-merge + auto-delete branches.
- [x] Primer C+D (fast mode): `primer/api.py` FastAPI app (`/health`, `/shipments/late`, `/shipments/status` with asyncio.gather) + 4 API tests; 17 tests green. Merged as PR #2

## Done
- 2026-12-02: Session 0 — level check, machine check, CLAUDE.md, PROGRESS.md, repo skeleton

## Shorter plan (learner, 22 Dec 2026): the current plan
Why: the learner wants the foundations of agentic AI quickly, and starts inference engineering and AI platform engineering on 1 January. Until January, Claude writes everything; the learner studies the end-of-week guides and answers their "check yourself" questions out loud.

| When | What | Patterns |
|---|---|---|
| Done 22 Dec | Week 7: AP automation | 8, 9 |
| Done 22 Dec | Week 8: multi-agent, simple memory. **GATE 2** met for code and evals, not deployment | 10, 11 |
| Done 22 Dec | Week 9: tracing, cost per task, prompt-injection tests, threat model | |
| 4–10 Jan | Kubernetes: write a small Python service and run it on a laptop cluster, with health checks, limits and autoscaling | |
| 11–17 Jan | Model serving: vLLM on a rented GPU, measured under load. Priya's costed Plan B (UK-hosted open model) | |
| 18–24 Jan | Safe releases: canary, load test, automatic rollback, Prometheus and Grafana. Covers Week 11 and the rollback part of **GATE 3** | |
| 25–31 Jan | Own model against gpt-4.1-mini on ticket triage: quality, speed, cost. Case study and demo | |
| February | Short autonomous late-shipment monitor with a kill switch; teardown | 13 |

**Working mode from 4 January (learner, 23 Dec): teach mode.** The learner writes the code. Claude explains, sets small tasks and reviews. Hints first, answers last. Speed run applies until then.

**Cut:** Copilot Studio and M365 agents (pattern 12), PR-review agent (14), governance pack, FDE speed run, AB-100. AI-103 is prepared separately. Dates are targets: about 15 hours of guides to read before January. The table below is the original plan, kept for reference.

## Original adjusted plan (from Session 0, replaced 22 Dec)
Learner profile: Python beginner, no API/Docker/CI/IaC experience, LLMs via chat only, some customer-facing experience, 15–20 h/week, UK + remote.

**What changed vs MASTER_PROMPT and why**
1. **Week 0 primer added** (2–6 Dec). The original Week 1 assumes Python, Docker, CI and IaC fluency at once.
2. **Week 1 split across Weeks 1–2.** Week 1 = local FastAPI + first Foundry model call + Docker + CI (lint/test). Week 2 = Terraform + OIDC deploy pipeline (Claude scaffolds more of the infra; you read and explain every block). Original Week 2 LLM-engineering items move into Week 2's second half and Week 3.
3. **Weeks 3–4 (holidays) = RAG at a gentler pace + catch-up buffer.** Agentic RAG moves to the start of Week 5 if needed.
4. **Fewer stretch goals.** Each week keeps its core pattern; extras are marked (S) and are **dropped by default** unless you are ahead.
5. **AI-103 decision gate in Week 6:** sit in Week 7 if the official practice assessment is ≥ 75%, otherwise move the exam to Week 8–9 (it does not block the build).
6. **AB-100 depends on AI-103.** AB-100 (expert) needs one associate cert. A Microsoft Q&A answer (Aug 2026) lists AI-103 as qualifying. **Verify on the official certification page before booking.**
7. **Cost guard:** AI Search (Basic ≈ £60+/month) and API Management (non-Consumption tiers) can bust a £50 budget on their own. Use the free/Consumption tiers or create→use→destroy the same day. Confirm prices with the Azure pricing calculator before each one.

8. **2026-12-05 decision: keep this adjusted plan** (option B) rather than going back to the original order, although Week 2 finished 9 days early. Week 3 stays the model router at a relaxed pace. The time gained goes to a buffer and to growing the triage test set to ~100 emails (owed to Priya by 18 Dec). RAG stays in Weeks 4–5, because RAG is the most demanding part of Phase 1. OTel GenAI tracing stays in Week 9; Week 3 has token and cost logging only.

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
| 1 | Prompt and response (structured output) | Ticket triage | 2 | ☑ | ☑ | ☐ |
| 2 | Prompt chaining and routing | Model router | 3 | ☑ | ☑ | ☑ |
| 3 | RAG knowledge agent | Policy assistant | 4 | ☑ | ☑ | ☐ |
| 4 | Agentic RAG | Multi-hop questions | 5 | ☐ | ☐ | ☐ |
| 5 | Tool-calling (ReAct) agent | Ops analyst | 6 | ☐ | ☐ | ☐ |
| 6 | MCP server and client | ERP tools | 6 | ☐ | ☐ | ☐ |
| 7 | Text-to-SQL data agent | Supplier analytics | 6 | ☐ | ☐ | ☐ |
| 8 | Orchestrator-workers, evaluator-optimizer | Invoice validation | 7 | ☐ | ☐ | ☐ |
| 9 | Human-in-the-loop durable workflow | AP approvals | 7 | ☐ | ☐ | ☐ |
| 10 | Multi-agent orchestration (3 core styles; 5 is S) | Disruption team | 8 | ☑ | ☑ | ☑ |
| 11 | Memory (A2A is S) | Cross-runtime collaboration | 8 | ☑ | ☑ | ☐ |
| 12 | Low-code / M365 agents | Teams staff assistant | 10 | ☐ | ☐ | ☐ |
| 13 | Autonomous event-triggered agent | Late-shipment monitor | 10 | ☐ | ☐ | ☐ |
| 14 | Coding agent (computer-use, voice are S) | PR review | 11 | ☐ | ☐ | ☐ |

## Quiz log
| Date | Topic | Score | Weak spots |
|---|---|---|---|
| 2026-12-02 | Primer A check (DI, exception handling, batch failure) | 2.5/3 | Bare `except` risks: hides real bugs, catches BaseException (Ctrl+C). Strong: dependency injection |
| 2026-12-03 | Use-case prioritisation (PM interview, AB-100 readiness) | 2.5/3 | Interview answers stop at the fact; add the stakeholder framing (principle → evidence → reframe for them). Strong: AI readiness (data + org) |
| 2026-12-03 | Knowledge service check (error codes, LLM testing, keyless auth) | 1.5/3 | Q1 missed: temporary vs permanent failure (503 retry later vs 500 fix config). Q2 half: fake client is layer 1 only; add golden-set evals against the real model + thresholds. Strong: AI-103 keyless (MI + role) |
| 2026-12-04 | Week 2 platform check (env join role, OIDC interview, user-assigned MI) | n/a (model answers given, not attempted) | Revisit in next /quiz: linked-resource join check; OIDC answer framed for Helen (what leaks, blast radius, audit); user-assigned MI needs AZURE_CLIENT_ID |
| 2026-12-05 | Ticket triage check (code vs prompt enforcement, ship-at-95% interview, strict structured output) | 2/3 | Q1 half: the reason to use code is that order_id is *checkable against the input* (substring); needs_human is a judgement with no ground truth in the text (and code could only safely *raise* it). Q2 half: good on coverage + user sign-off; add the cost of each error type, sample size (22 cases = ±~10%), human baseline, and mitigations (needs_human fallback, shadow mode, monitoring). Strong: AI-103 strict json_schema. Process: relabelled golden cases to match model output (labelling to the model) |
| 2026-12-06 | Chunking check (split tables, tiny chunks interview, DI layout AI-103) | 2.5/3 | Q1 good: headerless half-table; add that the usual failure is a confident *wrong* answer (model guesses the column), not 'not found'. Q2 half: right that context is lost, also tiny chunks give vague vectors that crowd the top-k; 'pad from bigger chunks' too vague: name merge-small-sections (min_chars), contextual chunk header (title + heading path before embedding), small-to-big retrieval. Strong: AI-103 prebuilt-layout + markdown. Process: chunking needed a full fix after two half-applied changes (flush per heading, break after append) |
| 2026-12-08 | Grounded answers check (503 vs unsourced answer, 100%-eval interview, AI Search filter AI-103) | 2.5/3 | Q1 good: add that without sources the model answers from general knowledge (the 2025 incident), and a 503 is honest UX. Q2 half: strong on self-written questions, small set and staff questions; missing grader blind spots (ret-012 'at no charge' passed), untested risks (injection in documents, conflicting sources, restricted leak) and production evidence (multiple runs, shadow/pilot, monitoring). Strong: AI-103 filter vs prompt/ranker/scoring profile |
| 2026-12-10 | Permission trimming check (post-filtering, ADR-003 defence, Search RBAC AI-103) | 2.25/3 | Q1 0.75: right two reasons; name that allowed chunks ranked 6-10 existed but were never fetched. Q2 0.5: did not address lock-in (portable: option A fallback, same groups, ACLs in our index); testing answer was manual (needs automated P1-P5 with Entra test users in CI); switch trigger only cost (Free tier costs £0), missed latency vs p95, API/SDK changes, OBO needing a secret. 4th interview half-score: same risk/ops gap. Strong: AI-103 Reader vs Contributor (elevated read) |
| 2026-12-10 | Access token claims (aud, scp, signature) | 1/3 | Q1 wrong: named scp; the claim that says *who the token is for* is aud (our client id). Q2 right: scp. Q3 did not know: anyone can build a token with any claims; only the signature (Entra private key, checked with public keys) proves Entra issued it and nothing was changed. Revisit: aud vs scp vs signature, before the token-checking PR |
| 2026-12-13 | **Gate 1 self-check: weeks 4–5** (RAG pipeline, chunking, freshness, CI gate, judge, permissions, injection, readiness, AI-103 ×2) | 7.25/10 | Strong: why filters beat prompts (Q3), the four-part frame now used unprompted (Q8), both AI-103 Qs. Misses: **who does what** (Q1 our app does the OBO swap, not Search); **fixes described from memory, not what shipped** (Q7 fix was the one-line v7 prompt change; the attacker used a *different* document, not a new version); no numbers (Q2, Q4); judge vs code checks too vague (Q5: code checks form, judge checks meaning) |
| 2026-12-15 | ERP MCP server (SET ROLE defence in depth, group_by allow-list, not_found vs invented answers) | 2.75/3 | Q1 partly: right idea (read-only even for admin); missing the point that it limits damage from OUR bugs and the coming text-to-SQL tool, independent of the code. Q2 and Q3 correct |
| 2026-12-19 | **Week 6 self-check** (RAG vs agent, loop limits, user token, tool overlap, SQL layers, aud claim, count bug, sql-002, MCP AI-103, write-action interview) | 4/10 | Strong: Q2 deterministic limits in code (0.75), Q9 MCP (1). Partly: Q1 missing that the model decides and loops; Q3 audit yes, missed that the agent can only do what the user may (permissions, revocation); Q5 parser layers right but missed prompt, row cap, read-only transaction + timeout, order wrong; Q8 SQL rewriting is fragile, stronger fix is a view/semantic layer excluding cancelled by default. 0: Q4, Q7 (did not know); Q6 confused token claims with database roles (rejected claim is aud). Q10 0.25: write access to the read role, missing human approval, a narrow cancel tool, its own scope, audit, evals. **Recurring gap: aud (also 10 Dec).** Re-read guide sections 5, 6, 11. |

## Weak spots to revisit
- Data handling under pressure: said yes to 50 real supplier invoices (synthetic-only rule, Helen's condition 3). Stakeholder habits still: no opening agenda, vague phrases ("and stuff", "has authentication"), no summary or agreed next steps (22 Dec)
- (Baseline from Session 0) Python typing/async/testing, HTTP APIs, Docker, CI/CD, IaC, LLM APIs.
- Interview answers (3 quizzes running, 2026-12-05/06/08): strong on the data/user angle, consistently miss the risk + operations angle (what could go wrong, grader blind spots, monitoring, rollout). Practise a fixed frame: quality evidence, risks, rollout, monitoring.

## Cost log
| Date | Est. monthly spend | Actions |
|---|---|---|
| 2026-12-02 | £0 (nothing deployed, 0 resource groups) | Budget set: $50/month, alerts 50/80/100% + forecast 100% |
| 2026-12-03 | < £3 expected for Week 1 | Created `rg-meridian-dev-uks`: Foundry resource (no standing cost), gpt-4.1-mini Standard (pay per token, ~$0.44–0.53/M in, ~$1.76–2.11/M out, third-party figures). Nothing idles at a cost |
| 2026-12-04 | **£0.008 actual** (1 Nov–4 Dec, all Azure OpenAI tokens in `rg-meridian-dev-uks`) | Weekly /cost. PAYG: Foundry resource + 1 deployment (gpt-4.1-mini Standard, 10k TPM), no idle cost. Free Trial sub: learner's AI-103 practice resource (Foundry + Log Analytics + App Insights, no model deployments, £0). Nothing to tear down. ⚠ az default subscription had switched to Free Trial: fix before Terraform (Week 2) |
| 2026-12-08 | < £1 for Week 4 (estimate; no Cost Management check this week) | New: docs storage (pennies), AI Search **Free** (£0), text-embedding-3-large (pay per token, ~$0.0006 per full ingest). Document Intelligence ~16p (two layout runs), evals ~20p. Nothing idles at a cost. Basic AI Search (~£60/month) **not** created: needs Priya's approval |
| 2026-12-11 | **£4.25 actual, month to date** (1–11 Dec; Cost Management lags up to a day, so today's eval runs are not all in) | Weekly /cost. Foundry Models £3.19 (evals: CI gate ~13p/PR, judge ~12p when on), Container Registry Basic £0.86 (fixed ~£4/month), Foundry Tools £0.12 (Document Intelligence, Prompt Shields), **MS Bing Services £0.06 (unexplained: no Bing resource; check before next week)**, AI Search Free £0.01, storage <1p, Container Apps £0 (scale to zero). Projection ~£12–15 for December vs $50 (≈£39) budget. Nothing to tear down |
| 2026-12-22 | **£11.74 actual, month to date** (budget £50; Cost Management lags up to a day) | Foundry Models £6.52 (evals), Container Registry £2.27 (fixed), Foundry Tools £1.87 (Document Intelligence), PostgreSQL £1.00 (stopped when idle). New: Application Insights, no fixed price. 6p of Bing not explained |

## Cert readiness
- AI-103: 0% (not started). Target: Week 7, with a decision gate in Week 6.
- AB-100: 0% (not started). Plan 0% · Design 0% · Deploy 0%. Target: Week 13 (needs AI-103 first).
