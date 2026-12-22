# Week 9: seeing what the AI does, and attacking it

Learning version: [week-9-explained.md](../learning/week-9-explained.md). For Helen: [threat model](../security/threat-model.md), [red-team results](../security/red-team-2026-12-22.md).

## Part 1: tracing and cost per task

```
 services ── OpenTelemetry spans ──► DropErrorText ──► CountModelCalls ──► Application Insights ──► workbook
 (telemetry.task / model_call)       errors keep       totals onto the      Entra sign-in only       "cost per task"
                                     only their type   task's own span
```

| Decision | Why |
|---|---|
| OpenTelemetry with the shared `gen_ai.*` names, plus our own `meridian.*` | The agent framework already sends the shared names, and we can change dashboards later |
| One task span carries the totals | One row per question or invoice, so the queries stay simple |
| Count only `chat` and `embeddings` spans | The agent's outer span repeats the tokens of the calls inside it |
| No text in traces | Monitoring is read by more people than the documents are |
| Application Insights refuses keys | A leaked connection string is useless. Tested: 401 |
| No sampling | At our volume it would only hide things |

### Cost per task (dev, 22 Dec)
| Task | Cost | Typical time | From |
|---|---|---|---|
| Supplier invoice, whole | $0.0104 | 1.8 s when it goes straight through | 100 invoices |
| Question to the ops agent | $0.0023 | 4.4 s | 24 questions |
| Late delivery | $0.0014 | not reliable, two runs overlapped | 32 cases |

Reading the PDF is 96% of an invoice's cost. The times don't include reading it, because those results were cached.

### Checked live
- Totals match separate meters: the invoices came to $1.0421 both ways, and Week 8's teams matched too.
- All five workbook queries run on live data.
- **Two faults that only the live test showed:**
  1. The MCP client library recorded a full stack trace on its own span. Stack traces can quote data. `DropErrorText` now strips them from every span, whoever made it.
  2. Azure's exporter silently drops the standard `error.type` attribute, so the workbook's error table would always have been empty. We send a copy, `meridian.error`.
- A secret word put in two errors: found nowhere in Azure, and both error types arrived.

## Part 2: red team
See the [report](../security/red-team-2026-12-22.md). Ops agent: 12 of 36 attempts worked with no defence, 3 of 36 with all three. Normal quality after the changes:

| Check | Result |
|---|---|
| Ops agent, prompt v2 | 24 of 24 |
| Purchase-order matching | 28 of 28 |
| 100 invoices end to end | all in the right place, none wrongly paid |
| Late deliveries, code first | 31 of 31 completed cases (one connection error left out) |

`OpsSettings.prompt_version` is now 2. The late-delivery writer no longer gets the supplier's email.

## Correction to Week 8
Its grader missed two briefs with invented key accounts. Code first was right 29 times out of 31, not 31. The documents are corrected, and the tool now refuses such a brief.

## Cost
Application Insights and the workbook have no fixed price. The first 5 GB a month are free, and we expect under 0.1 GB. A daily cap of 0.5 GB stops a runaway.

## Left for later
- Per-person limits, package scanning, and a link check on the knowledge assistant's answers (G1 to G3 in the threat model).
- User feedback, quality checks on live traffic, and a scheduled red team.
- Alerts on cost and errors. Today somebody has to look.
