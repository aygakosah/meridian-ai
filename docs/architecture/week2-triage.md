# Week 2: Ticket triage with structured output (pattern 1)

## Why
Meridian's customer service inbox is sorted by hand. Late-delivery complaints, which are Tom's top concern, sit in the same queue as invoice questions until someone reads them. If a model reads each email and returns a **fixed JSON shape**, code can route the email, count emails per category and flag urgent ones. No one has to parse free text. This is the most common first production LLM use case: it's narrow, measurable and cheap. AI Engineers build it, FDEs tune it with the ops team, SAs decide where it sits in the flow, and PMs own the accuracy target.

## Concept

```mermaid
flowchart LR
  E[Customer email] --> API[POST /triage]
  API -->|system prompt v1 + email| M[gpt-4.1-mini<br/>structured output<br/>JSON schema from Pydantic]
  M -->|JSON guaranteed to match schema| V[Pydantic validates<br/>TicketTriage]
  V --> R[Code: category -> team<br/>routing table]
  R --> Out[JSON response + usage log]
```

**Structured output** means the API is sent a JSON schema, and the model is *constrained* to produce JSON that matches it. Pydantic generates that schema from a Python class, and the SDK's `parse()` turns the reply back into an instance of the class.

| Approach | Valid JSON? | Matches your fields? | Notes |
|---|---|---|---|
| "Reply in JSON" in the prompt | Usually | Often | Breaks occasionally; you write retry and repair code |
| JSON mode | Always | Not guaranteed | Valid JSON, any shape |
| **Structured output (strict schema)** | Always | Always | Use this. Schema rules: every field required, no extra fields |

Structured output guarantees the **shape**, not the **answer**. A well-formed `"category": "invoice_query"` can still be wrong. That's why the next step is a golden set of labelled emails and an accuracy threshold (Priya wants that number by 18 Dec).

**Design rule: the model classifies and code decides.** The model picks a category. A plain Python table maps the category to a team. Routing rules change without touching the prompt, and they're testable without calling the model.

## Contract (what your schema must satisfy)
`TicketTriage` in `services/knowledge/triage_schema.py`:

| Field | Type | Rule |
|---|---|---|
| `category` | one of `late_delivery`, `damaged_goods`, `wrong_item`, `invoice_query`, `return_request`, `other` | Fixed list; nothing else accepted |
| `urgency` | one of `low`, `medium`, `high` | |
| `order_id` | string or null | Format `SO-` + 6 digits (e.g. `SO-104233`); null if the email has none. The model must never invent one |
| `summary` | string, 1–200 chars | One neutral sentence for the agent |
| `needs_human` | bool | True for legal threats, safety issues, abuse, or anything ambiguous |

Strict mode needs every field to be **required** (use `str | None` with *no default*), and the model must **forbid extra fields**. The tests in `tests/unit/test_triage_schema.py` check all of this.

Synthetic order IDs use the format `SO-` + 6 digits.
