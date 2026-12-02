# Meridian AI Platform

An AI platform for **Meridian Supply Co.**, a fictional UK wholesale distributor. It covers four workflows:

1. **Knowledge assistant**: answers questions from policies, manuals and contracts (RAG), with citations and permission-aware retrieval.
2. **Operations analyst agent**: answers questions about orders, inventory and suppliers through an MCP server and safe text-to-SQL.
3. **Accounts payable automation**: extracts invoices, matches them to POs and needs human approval above £5,000.
4. **Supply disruption response**: an event-triggered multi-agent team.

Built on Azure (Microsoft Foundry, Container Apps, AI Search) with Terraform and GitHub Actions. All data is synthetic.

## Layout
| Folder | Purpose |
|---|---|
| `services/` | FastAPI apps |
| `agents/` | Agent definitions, tools, versioned prompts |
| `mcp/` | MCP servers |
| `ingestion/` | Document pipelines |
| `evals/` | Golden datasets, graders, red-team suites, reports |
| `infra/` | Terraform modules and environments |
| `lowcode/` | Copilot Studio / Power Platform exports |
| `data/generate/` | Seeded synthetic data generators |
| `docs/` | ADRs, discovery notes, PRDs, cert notes, glossary |

Status and plan: see [PROGRESS.md](PROGRESS.md).
