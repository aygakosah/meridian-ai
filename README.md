# Meridian AI

AI assistants for **Meridian Supply Co.**, a fictional UK wholesale distributor. The project shows what it takes to run LLM features safely: permissions, evaluation, human approval, tracing, cost and security testing.

All data is synthetic. The company and its people (Priya, Tom, Helen, Ruth and Aisha) are invented, and the requirements came from simulated meetings with them.

## What it does

| Workflow | How it works | Status |
|---|---|---|
| **Knowledge assistant** | Answers staff questions from company documents, with citations. Search returns only what the person's security groups allow | Deployed to Azure (dev) |
| **Operations agent** | Answers questions about orders through an MCP server. It can also write its own SQL, which is checked first and runs read-only | Deployed to Azure (dev), using each person's own ERP access |
| **Supplier invoices** | Reads PDFs, matches them to purchase orders, asks a person about problems, and needs approval above £5,000 | Live in dev |
| **Late deliveries** | Plans what to do with each affected order and drafts customer messages | Live in dev |

## How it fits together

```mermaid
flowchart LR
    staff[Staff] -->|Entra ID sign-in| KA[Knowledge assistant]
    staff --> OA[Operations agent]
    KA -->|as the signed-in user| S[Azure AI Search]
    OA -->|as the signed-in user| MCP[ERP MCP server]
    MCP -->|read-only role| DB[(PostgreSQL)]
    pdf[Invoice PDFs] --> AP[Invoice workflow]
    AP --> DB
    AP -->|outbox| Q[Service Bus] --> W[Posting worker] --> DB
    approver[Approver] --> AP
    KA & OA & AP -.->|cost and timing, no text| T[Application Insights]
```

## What I measured

| Question | Result |
|---|---|
| Are invoices routed correctly? | 100 of 100 synthetic invoices. 62 needed no human step, and none was paid wrongly |
| Do we need several agents? | Not for this job. Rules in code plus one writing agent were right in 29 of 31 completed runs, the best of five designs and the cheapest |
| Does hidden text in emails and records steer the agents? | On the weakest one, 12 of 36 attempts worked with no defence, and 3 of 36 with all of them. Cleaning the text did nearly all the work |
| What does a task cost? | About $0.01 for an invoice, and $0.002 for a question to the operations agent |

These are small, synthetic tests, not production results. Each linked document below says what the numbers leave out.

## Worth reading first

- **Design decisions:** [permission trimming](docs/architecture/adr/ADR-003-permission-trimming.md) · [agent tool security](docs/architecture/adr/ADR-004-agent-tool-security.md) · [when to use several agents](docs/architecture/adr/ADR-005-when-to-use-multi-agent.md)
- **Security:** [threat model](docs/security/threat-model.md) · [red-team results](docs/security/red-team-2026-12-22.md)
- **Business side:** [discovery notes](docs/field/discovery-01.md) · [invoice ROI](docs/product/roi-ap-automation.md) · [product requirements](docs/product/prd-knowledge-assistant.md)
- **Code:** [invoice workflow](services/ap/workflow.py) · [SQL guard](services/erp_mcp/sql_guard.py) · [tracing](services/telemetry.py) · [CI eval gate](evals/gate.py)

## Known gaps

- "Status: cancelled" typed into an ERP text field still misleads the operations agent.
- The knowledge assistant has no limit per person. Python packages are not scanned automatically, and there is no alerting yet.
- An invoice with a problem can be read but not cleared in the system: who may override a failed check has not been decided.
- Only the dev environment exists. The agent and invoice evals run by hand, not in CI.

The full list is in the [threat model](docs/security/threat-model.md#open-gaps).

## Run the tests

You need Python 3.12 and [uv](https://docs.astral.sh/uv/). The unit tests need no Azure account.

```bash
uv sync
uv run pytest tests/unit
uv run ruff check . && uv run mypy .
```

## Layout

| Folder | What is in it |
|---|---|
| `services/` | The four workflows, order import, the MCP server and tracing |
| `agents/prompts/` | Every prompt, as a versioned file |
| `evals/` | Test sets, graders, the CI gate and the red team |
| `data/` | Seeded generators for documents, orders and invoices |
| `web/` | The React page over all four services: [how it works](web/README.md) |
| `infra/` | Terraform |
| `docs/` | Decisions, results, security and stakeholder documents |

Changes by week are in the [changelog](CHANGELOG.md).

## How it was built

I built this with [Claude Code](https://claude.com/claude-code), which wrote most of the code and much of the documentation. I set the direction and made the design decisions, such as enforcing permissions in the search service, keeping approval state in PostgreSQL, and dropping a model router once the numbers showed it wasn't worth it.
