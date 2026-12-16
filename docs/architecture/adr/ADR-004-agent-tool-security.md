# ADR-004: How the ops agent's tools are secured

- Status: Proposed (awaiting Priya Shah, CTO; Helen Marsh, CISO, signs off before any real ERP connection)
- Date: 2026-12-16
- Deciders: Gideon Akosah (proposer), Priya Shah (approver), Helen Marsh (security sign-off)
- Written by Claude at the learner's request (Week 6 plan said "learner writes")
- Related: `docs/architecture/week6-agents.md` (concept, build log, test results), ADR-003 (same principle for documents), `services/erp_mcp/`, `services/ops_agent/`

## Context
Tom Okafor's operations team wants answers from the ERP ("which Leeds orders might be late this week, and why?") without writing reports. We built an agent (Microsoft Agent Framework, gpt-4.1-mini) that calls tools over MCP to read a synthetic ERP in Postgres.

An agent is a model that **chooses actions**. Anything it can reach, a confused model, a prompt injection hidden in data, or a bug can reach too. So the question isn't "will the model behave?" but **"what is the worst it could do, and what stops it?"**

Two kinds of tool:
- **Fixed tools** (`get_order`, `list_at_risk_orders`, `get_delivery_performance`): our SQL, typed and checked inputs. Safe and predictable, but they only answer questions we foresaw.
- **Text-to-SQL** (`query_erp`): the model writes the SQL. It answers anything about the reporting views, so everything around it must assume the SQL is hostile.

## Decision drivers
1. **Fails safe under a bug:** a mistake in our code must still not allow a write or a read of data outside the reporting views.
2. **Least privilege everywhere:** the agent, the server and the database login can each do only what they need.
3. **Auditable:** Helen can see who asked what, which tool ran, with which arguments or SQL, and the outcome.
4. **Cheap and simple:** fits the £50/month budget; no new paid services.
5. **Useful:** Tom's questions get correct figures, including ones the fixed tools don't cover.

## Options considered

### Where the tools live
- **A. Tools as Python functions inside the agent.** Simplest, but the guards then live in the same process as the model's loop, and every new agent (Copilot Studio in Week 10) would copy them.
- **B. An MCP server in front of the database (chosen).** One place for validation, permissions and the audit log; any MCP client can use the same tools; the server's identity, not the agent's, holds database access.

### Who writes the SQL for text-to-SQL
- **A. The MCP server calls a model** (`query_erp(question)`). Keeps SQL-writing away from the agent, but the server then needs model access, an extra model call and another prompt to secure.
- **B. The agent's model writes SQL; the server only checks and runs it (chosen)** (`query_erp(sql)`). No new infrastructure or permissions; the guards sit on the server, where the model can't skip them. Trade-off: the schema description travels in the tool description (about 1,000 extra input tokens per question).

### Whose identity reaches the ERP
- **A. The agent's own identity.** Simple, but the audit log can't say which person asked.
- **B. The signed-in user's token to the MCP server (chosen); the server's managed identity to the database.** The audit log records the user's Entra object id; database rights stay with one tightly scoped identity. The deployed agent will need on-behalf-of for this (as the knowledge service does), and it is not built yet.

## Decision
B, B, B. The controls, from the outside in, with **where each is enforced**:

| # | Control | Enforced in | Holds even if… |
|---|---|---|---|
| 1 | Sign-in: Entra token with `Erp.Read`, correct audience, assignment required | MCP server (`EntraMcpVerifier`) and Entra | the agent is compromised |
| 2 | Tool allow-list: only the 4 known tools | Agent code (`allowed_tools`) | the server adds a tool later |
| 3 | Loop limits: ≤ 6 tool calls, ≤ 60 s, unknown tool ⇒ stop | Agent code (`FunctionInvocationConfiguration`) | the prompt is ignored |
| 4 | Input checks: order id format, site list, date window, `group_by` allow-list | MCP server (Pydantic + `check_period`) | the model sends anything |
| 5 | SQL guard: one SELECT, reporting views only, function allow-list, no locks or SELECT INTO | MCP server (`sql_guard.py`, sqlglot) | the model writes hostile SQL |
| 6 | Row cap: `LIMIT 201`, at most 200 rows returned | MCP server | a query would return the whole table |
| 7 | Read-only transaction + 5 s statement timeout | Every connection (`db.py`) **and** the login role | the SQL guard has a bug |
| 8 | `SET ROLE erp_reader`: SELECT on the reporting views only | Database | everything above fails |
| 9 | Managed-identity login that is a member of `erp_reader` only | Database (`grant_app.py`) | someone sends `SET ROLE` to escape #8 |
| 10 | Audit: caller, tool, arguments or SQL, outcome, rows, ms | MCP server log (Log Analytics) | (detection, not prevention) |
| 11 | Safe errors: database errors replaced by a short message | MCP server | an error would leak schema or SQL |

**No write tools exist.** If one is ever added (for example "expedite order"), it must require human approval (`approval_mode` "always_require") and a new ADR.

## Consequences
**Good**
- **Tested:** 25 hostile SQL statements are rejected by the guard (`tests/unit/test_sql_guard.py`). Writes sent *straight past the guard* are refused by the database (read-only transaction, view not updatable, no rights on `erp`), and a long query is killed by the timeout (live test, 16 Dec, in week6-agents.md).
- **One audit trail** for every tool call, including the exact SQL the model wrote.
- **No new paid resources:** about 0.1–0.3p per question.

**Bad / risks**
- **Layer 9 is only as strong as the login.** On a laptop the server logs in as the learner, a database admin, so a `SET ROLE` sent in a stacked statement *could* undo layer 8. Layer 5 blocks `SET` and stacked statements, and in Azure the login is the identity, which can't become admin. Never point a locally run server at production data with an admin login.
- **Text-to-SQL can still be *wrong* without being unsafe:** for example it includes cancelled orders when it shouldn't. The eval measures correctness separately.
- **The agent reports data; it can misread it.** On 16 Dec it said 10 at-risk orders when the tool returned 9. Fix: tools return computed totals (`count`), and the eval checks figures.
- **Tool results go into the model's context.** Text inside ERP data (customer names, product descriptions) could carry an injection. The prompt says tool results are data, and the worst case is a misleading answer, because there are no write tools. A planted-injection test is backlog for Week 7.
- **The deployed agent doesn't exist yet:** today it runs from a laptop as the user. Deploying it needs on-behalf-of to the MCP server (backlog).

## Compliance with the drivers
1 fails safe: layers 7–9 hold without layers 1–6 (tested). 2 least privilege: four identities, each scoped. 3 auditable: layer 10. 4 cheap: £0 new spend. 5 useful: see the eval results in week6-agents.md.

## Revisit when
A write tool is proposed; the agent is deployed (on-behalf-of); a second customer's data shares the server (Week 12); or real ERP data replaces the synthetic data (Helen's sign-off first).
