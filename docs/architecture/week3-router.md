# Week 3: Model router (pattern 2)

## Why
Most staff questions are easy ("what does OTIF mean?"). A few are hard: drafting a delicate customer reply, or reasoning over several facts at once. If every question goes to the strongest model, we pay strong-model prices for easy work. If every question goes to the small model, the hard ones get weak answers. A **router** sends each request to the cheapest model that can answer it well. Priya cares because her target is a predictable cost per question (< ~£3k/month in production). The AI Engineer builds the router, the Solutions Architect chooses the models and records the trade-off in ADR-002, and the PM decides how much quality loss is acceptable for the saving.

## Concept

```mermaid
flowchart LR
  Q[POST /ask question] --> R{router.py<br/>rules v1}
  R -->|easy| S[small: gpt-4.1-mini<br/>UK Standard]
  R -->|hard| L[strong: ?<br/>see constraint below]
  S --> A[answer + route + cost logged]
  L --> A
```

| Router type | How it decides | Cost per request | Explainable? | When to use |
|---|---|---|---|---|
| **Rules** (length, keywords, task type) | Code | £0, ~0 ms | Fully | **Start here.** Measure before adding anything cleverer |
| Small-model classifier | A cheap LLM call labels the difficulty | One extra small call (~+300 ms) | Partly (it can give a reason) | Rules miss too many hard cases |
| Cascade | Try small first; escalate if a check fails (e.g. low confidence, schema error) | Pays twice on escalations | Yes | Hard cases are rare and detectable after the fact |
| **Managed router** (Foundry `model-router`) | Microsoft's trained model picks from ~18 models | Per input token, on top of the model | No (black box) | You can use Global deployments |

**Routing is only worth building if the eval says the strong model is meaningfully better on the hard questions.** If it isn't, the right answer is one model and no router. That's a valid, and cheaper, result.

## The constraint (found 2026-12-05, `az cognitiveservices account list-models`)
Meridian's customer contracts require UK data processing (discovery-01).

| Model | UK regional Standard? | Retires |
|---|---|---|
| gpt-4.1-mini (2025-04-14) | ✅ | 14 Apr 2027 |
| gpt-4o (2024-11-20) | ✅ | 14 Apr 2027 |
| gpt-4.1, gpt-5.x, gpt-6.x, Foundry `model-router` | ❌ Global Standard only (processing may be outside the UK) | |

The "strong" model that's allowed is **gpt-4o**. It's older, and roughly 6× the price per token of gpt-4.1-mini (check the pricing page), but not clearly better on many tasks. Both UK-processed models retire on the **same day (14 Apr 2027)**. After that, unless Microsoft adds newer regional models, Meridian has no UK-processed chat model at all. That is the real ADR-002 decision for Priya: **data residency vs model currency**.

## Plan for the week (light)
1. Learner: routing rules v1 in `services/knowledge/router.py` (tests in `tests/unit/test_router.py`).
2. Claude: deploy gpt-4o in Terraform (pay per token, no idle cost), wire the router into `/ask`, log the route.
3. Learner: grow the `/ask` golden set to ~30 cases with a `difficulty` label, and write the LLM-judge grader prompt.
4. Run every case through both models, giving a quality / cost / latency table. If the router's choices were right, show the cost per 1,000 requests with and without routing.
5. Learner: ADR-002 (model selection: residency vs currency), using your own numbers.
