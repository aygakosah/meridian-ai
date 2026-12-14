# Week 6: tool-calling agents on Meridian's ERP data

Status: plan (14 Dec 2026). Patterns: 5 (single agent with tools), 6 (MCP server), 7 (safe text-to-SQL).

## Why

Tom's problem is late shipments, and the answers live in the ERP, not in documents. Today an ops coordinator
answers "which Leeds orders will miss their date this week, and why?" by running three ERP screens and a
spreadsheet. RAG (weeks 4–5) can quote a policy but can't look up order 4471. This week the assistant gets
**tools**: small, read-only functions it can call to fetch live facts. The new risk is the one Helen will
ask about first: a model that can run things. Every design choice below is about limiting what a tool can do.

Roles: AI Engineer (agent + tools), Solutions Architect (MCP boundary, ADR-004), FDE (Tom's questions as
test cases), PM (which questions are in scope).

## Concept

```
 Ops coordinator ──sign-in──▶ Ops analyst agent  (Agent Framework 1.0, our prompt)
                                   │  decides which tool to call, reads results, answers
                                   │  calls tools over MCP (HTTP + bearer token)
                                   ▼
                         Meridian ERP MCP server  (our code)
                          ├─ get_order(order_id)            fixed, validated SQL
                          ├─ list_late_shipments(site, days) fixed, validated SQL
                          ├─ carrier_performance(carrier)    fixed, validated SQL
                          └─ query_erp(question)  ──▶ text-to-SQL (pattern 7):
                                 model writes SQL → parser checks it (SELECT only,
                                 allowed views only, LIMIT, timeout) → runs as read-only role
                                   │
                                   ▼
                         Postgres "ERP" (synthetic, seeded)  — role `erp_reader`: SELECT on views only
```

**Why MCP in the middle?** The same tools can later be used by Copilot Studio (Week 10) and any other agent,
without copying code. The server is the single place where validation, permissions and the audit log live.

**Fixed tools vs text-to-SQL.** Fixed tools are safe and predictable but only answer the questions we
foresaw. Text-to-SQL answers anything, so it needs layers that don't trust the model: a SQL parser, an
allow-list of views, a database role that physically can't write, a row limit and a timeout.

| | Fixed tools | Text-to-SQL |
|---|---|---|
| Coverage | Only foreseen questions | Any question about the allowed views |
| Safety | High: our SQL, typed inputs | Needs 5 layers; the DB role is the one that holds if the others fail |
| Testability | Unit tests | Eval set: question → expected rows |
| Cost per question | 1–3 small calls | Extra model call to write SQL |

## Plan

| Step | Who writes it | Output |
|---|---|---|
| 1 Synthetic ERP: schema, seeded generator, Postgres, read-only role | Claude (fundamentals) | `data/erp/`, Terraform or local DB |
| 2 MCP server: 3 fixed read tools, token check, input validation, audit log | Claude scaffolds; **learner writes tool names + descriptions** (the model reads them) | `services/erp_mcp/` |
| 3 Ops analyst agent on Agent Framework | **Learner writes the agent instructions** | `services/ops_agent/`, `agents/prompts/ops-analyst.system.v1.md` |
| 4 Text-to-SQL tool + guards + eval set | **Learner writes the SQL-writing prompt** | `query_erp`, `evals/golden/erp-questions.v1.jsonl` |
| 5 ADR-004: agent tool security | **Learner** | `docs/architecture/adr/ADR-004-agent-tool-security.md` |
| 6 AI-103 official practice assessment → decision gate (≥ 75% → sit in Week 7) | **Learner** | score logged in PROGRESS |

Done when: the agent answers Tom's five questions correctly from live data in dev, every tool call is in the
audit log, and the text-to-SQL eval passes with 0 write attempts reaching the database.

## To verify before building (checked 14 Dec)
- Microsoft Agent Framework 1.0 (Python) is GA, with MCP tool support; Foundry hosted agents may still be
  preview, so the agent runs in our own Container App.
- MCP Python SDK: stable v1.x; Streamable HTTP with OAuth bearer tokens via a `TokenVerifier`. A newer
  protocol revision (2026-07-28) exists; pin the SDK version and re-check before coding.

## The database (step 1)

Azure Database for PostgreSQL Flexible Server, Burstable B1ms, in [erp.tf](../../infra/envs/dev/erp.tf).

| Item | Cost (UK South retail, 14 Dec 2026) |
|---|---|
| Compute B1ms | £0.0145/hour ≈ **£10.60/month** if always on; **£0 while stopped** |
| Storage 32 GB | ≈ £3/month, running or stopped |
| Backups (7 days) | Included up to 32 GB |

Stop it when you're not working on Week 6 (Azure starts a stopped server again after 7 days):

```
az postgres flexible-server stop  -g rg-meridian-dev-uks -n psql-meridian-dev-6600
az postgres flexible-server start -g rg-meridian-dev-uks -n psql-meridian-dev-6600
```

Sign-in is Entra ID only: password authentication is off, so there's no database password anywhere.
