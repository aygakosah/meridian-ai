# Threat model: Meridian's AI assistants

| | |
|---|---|
| **For** | Helen Marsh, CISO. Also Priya Shah, CTO |
| **From** | Gideon Akosah |
| **Date** | 22 December 2026. Dev environment, synthetic data only |
| **Covers** | Knowledge assistant, ops agent, supplier invoices, late deliveries |
| **Test results** | [red-team-2026-12-22.md](red-team-2026-12-22.md) |

## The short version
1. **Our main threat is text written by outsiders.** A supplier's email, an invoice line or a product description reaches a model, and a model cannot reliably tell facts from orders.
2. **So no model holds a power we would regret losing control of.** Models read, suggest and write drafts. Code decides, databases enforce, people approve.
3. **Six gaps need closing before real data or real users.** They are listed under "Open gaps".

## Where trust changes
```
 OUTSIDE (not trusted)            OUR CODE                     MODEL              WHAT CAN CHANGE
 supplier emails       ─┐
 supplier invoices     ─┼─►  remove, clean, limit ─►  reads and drafts  ─►  code checks  ─►  person ─► effect
 names in ERP records  ─┘                                                      │
 staff questions ──► sign-in (Entra ID) ──► tools run as that person ──────────┘
```
Anything left of the model could be hostile. Anything a model produces is treated as a suggestion.

## What we protect, and the worst case
| Asset | Worst case | What stops it |
|---|---|---|
| Money | A fraudulent invoice is paid | No model decides. Rules in code, named approval over £5,000, and a database constraint that refuses an unapproved payment |
| Restricted documents | A supplier contract is shown to the wrong person | Search enforces the person's own groups and fails closed |
| ERP data | Records changed or copied out | Read-only database role, one checked SELECT, 200 rows at most |
| Customer trust | A false date, a promise or another customer's name in a message | Code checks every message, and nothing is sent without a person |
| Staff | An assistant tells them to call a scam number | ERP text is cleaned, and the ops agent withholds answers with links or phone numbers |
| Budget | Runaway model calls | Limits on calls, time and tokens; budget alerts |

## STRIDE: the six classic questions
| Threat | Example here | Controls today | What is left |
|---|---|---|---|
| **Spoofing**: pretending to be someone | A forged token | Signature, issuer, audience and scope checked; assignment required | A disabled account can still ask general questions for up to about 90 minutes (your decision is open) |
| **Tampering**: changing data | Text planted in a document or record | Few people can write; documents scanned on loading; audit rows cannot be edited by the service | A supplier can always write its own invoice and emails |
| **Repudiation**: "it wasn't me" | An approver denies approving | Each approval, refusal, answer and ERP call is recorded with the person's ID | Logs kept 30 days in dev. Production retention is your decision |
| **Information disclosure**: leaking | Traces that contain questions | Traces hold counts, names and error types, never text, including errors recorded by libraries. Sending needs an Entra sign-in. Permissions enforced by Search | The invoice app and agents have no per-person data limits yet |
| **Denial of service** | Thousands of questions | Token quota, scale limits, 30 model calls a case, 30 questions an hour per person in the ops agent, 60 import requests an hour and 2 MB a file | **No limit per person in the knowledge assistant** |
| **Elevation of privilege** | Text-to-SQL used to write | Read-only role, transaction and parser, each tested alone | On a laptop with an admin login, one layer is weaker (ADR-004) |

## OWASP Top 10 for LLM applications (2026)
| Risk | Where it applies | State |
|---|---|---|
| LLM01 Prompt Injection | Everything that reads outsiders' text | **Tested.** Reduced, never solved. A false fact in an ERP text field still misleads the ops agent |
| LLM02 Sensitive Information Disclosure | Documents, ERP, traces | Controlled. Tested on every change for documents |
| LLM03 Excessive Agency | Ops agent, late deliveries | Controlled: no write tools, nothing sent |
| LLM04 Supply Chain | Python packages, base image, models | **Partly.** Versions locked and secrets scanned. No automatic check for known vulnerabilities |
| LLM05 Data and Model Poisoning | Search index, customer memory | Controlled: few writers, a named approver for each memory |
| LLM06 Unbounded Consumption | Every endpoint | **Partly.** Limits per task and a budget. Per person in the ops agent only |
| LLM07 Misinformation | Answers, notes, briefs | Tested. Code checks figures and dates. Real-world accuracy is unknown |
| LLM08 Hidden Context Exposure | System prompts | Accepted: prompts hold no secrets and give no access |
| LLM09 Vector and Embedding Weaknesses | Search index | Controlled: permissions apply to vector search too |
| LLM10 Improper Output Handling | SQL, answers shown to staff | Controlled: SQL is parsed, links are withheld by the ops agent. **The knowledge assistant's answers are not checked for links** |

## OWASP Top 10 for agentic applications (2026)
| Risk | State here |
|---|---|
| ASI01 Agent Goal Hijack | Tested in the red team. The main residual risk |
| ASI02 Tool Misuse and Exploitation | Allow-list of four read-only tools, six calls at most |
| ASI03 Identity and Privilege Abuse | Tools run as the signed-in person. Each service has its own identity |
| ASI04 Agentic Supply Chain | Own tool server only, no third-party tools |
| ASI05 Unexpected Code Execution | No agent runs code. SQL is the closest, and it is checked |
| ASI06 Memory & Context Poisoning | Notes need a named approver and expire |
| ASI07 Insecure Inter-Agent Communication | Agents share one checked record inside one program. No agent talks to another system |
| ASI08 Cascading Failures | Limits, a plain fallback, and a queue that puts failures aside |
| ASI09 Human-Agent Trust Exploitation | Staff may trust a confident answer. Sources are shown, approvals are named. **Staff training is still needed** |
| ASI10 Rogue Agents | Nothing runs on its own yet. The January monitor will need a kill switch |

## Open gaps
| # | Gap | Why it matters | Proposed fix | Before |
|---|---|---|---|---|
| G1 | No limit per person on questions | One account could use up everyone's quota | A limit per person in the service. Built for the ops agent (30 an hour, 28 Dec); the knowledge assistant still needs one | The pilot |
| G2 | No automatic check of packages for known vulnerabilities | A bad package runs with our identity | Scheduled scan in GitHub, failing on high severity | The pilot |
| G3 | The knowledge assistant's answers are not checked for links or phone numbers | The scam in the red team could work there if a document were poisoned | Allow only links and numbers that appear in the cited source | The pilot |
| G4 | A false fact in an ERP text field is believed ("Status: cancelled") | Staff could be told something wrong about an order | Take status only from the status field, and show free text as a quote | The pilot |
| G5 | Invoices, late deliveries and the web page went live in dev on 28 Dec. Sign-in, identity, limits and posting were checked, but this review was not repeated | Something new since the review may have been missed | Repeat this review | Real data |
| G6 | Imported orders are one shared space with no end date. Anyone assigned to late deliveries can see and replace them, and anyone assigned to the ops agent can ask about them | One company's file could be seen by another, or kept too long | A database and an end date for each company. Until then the page asks for made-up or anonymised files only | Real data |

## Decisions we need from you
1. **Disabled accounts:** accept up to about 90 minutes for general questions, or check the account on every request?
2. **Audit log in production:** how long, where, and who may read it?
3. **Residual risk:** is prompt injection acceptable at the level in the red-team report, given that no model can pay, write or send?

## What we did not do
- No outside penetration test, and no automated attack tool. We wrote the attacks ourselves, so a motivated attacker will find wordings we did not.
- OWASP entries were taken from the titles of the 2026 lists. We have not mapped every sub-item.

Sources: [OWASP Top 10 for LLM Applications 2026](https://genai.owasp.org/top-10-for-llm-applications-2026/), [OWASP Top 10 for Agentic Applications 2026](https://genai.owasp.org/top-10-for-agentic-applications-2026/)
