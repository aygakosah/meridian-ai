# ADR-002: Model selection for the staff assistant (`/ask`) and data residency

- Status: **Decision 1b accepted** by Priya Shah, 2026-12-06 (condition: grow the test set with Aisha Khan's team before the 18 March board). **Decision 2 under review:** legal + Helen Marsh in January 2027, decision by end of January; data map and costed Plan B due mid-January
- Date: 2026-12-05
- Deciders: Gideon Akosah (proposer), Priya Shah (approver), Helen Marsh (security sign-off)
- Related: `docs/architecture/week3-router.md`, `evals/run_ask.py`, `docs/field/discovery-01.md` (question 11), ADR-001

## Context
`/ask` answers internal staff questions. Two questions need deciding:

1. **Which model answers each question.** We have two chat models that process data in the UK: gpt-4.1-mini (small, cheap) and gpt-4o (stronger, about 6.5× the price per token). A rules-based router (`services/knowledge/router.py`) can send hard questions to gpt-4o and everything else to gpt-4.1-mini.
2. **Where model processing happens after April 2027.** Customer contracts require UK data processing (discovery-01). In UK South, only gpt-4.1-mini and gpt-4o are offered as regional Standard deployments, which process prompts in the UK. **Both retire on 14 April 2027.** Every newer model (gpt-4.1, gpt-5.x, gpt-6.x) and Foundry's managed model router are Global Standard only. With Global Standard, data at rest stays in the UK, but prompts may be processed in any region where the model runs. Data Zone deployments (EU or US) aren't offered for these models on our account, and wouldn't be UK processing anyway.

**Evidence: eval v1 (2026-12-05).** 30 golden cases, judged by gpt-4o, plus string checks for hard facts. Prices are UK South regional list prices.

| Setup | Pass rate | Mean score (1–5) | Cost per 1,000 questions | p50 latency | p95 latency |
|---|---|---|---|---|---|
| gpt-4.1-mini only | 90% | 4.79 | $0.39 | 0.9 s | 1.5 s |
| gpt-4o only | 100% | 4.96 | $2.63 | 4.1 s | 6.3 s |
| **Routed (rules v1)** | **93%** | 4.79 | **$1.21** | 1.3 s | 4.8 s |

The router sent 33% of questions to gpt-4o. The two models disagreed on 3 cases, and the router chose correctly on 1 of them.

## Decision drivers
1. **Answer quality and safety.** Never invent Meridian policy. Never repeat personal data. Priya needs provable accuracy for the 18 March board meeting.
2. **Cost per question:** visible and predictable, within a production run cost of under ~£3k/month.
3. **Latency:** staff use it live, for example on the phone to a customer.
4. **Data residency:** UK processing is a contractual requirement today.
5. **Continuity:** the service must not stop when a model retires.

## Options considered

### 1. Which model answers `/ask`
| Option | Quality (eval v1) | Cost per 1k questions | Latency (p50) | Pros | Cons |
|---|---|---|---|---|---|
| gpt-4.1-mini only | 90% | $0.39 | 0.9 s | Cheapest and fastest; simplest | Failed 3 cases: one repeated a health detail, one invented a Meridian example, one answered an off-topic question |
| gpt-4o only | 100% | $2.63 (6.7×) | 4.1 s | Best quality | 6.7× the cost and 4.7× slower for +10 points; the judge is also gpt-4o, which may flatter it |
| **Routed (rules v1)** | **93%** | **$1.21 (3.1×)** | 1.3 s | Most easy questions stay cheap and fast; hard ones get the stronger model; route and reason are logged per question | Router v1 caught only 1 of the 3 cases where the model mattered; one more component to tune and test |
| Fix the prompt first, then small only | Not measured yet | ~$0.39 | ~0.9 s | All 3 small-model failures look fixable in the prompt | Unproven until eval v2 |

### 2. Where processing happens after 14 April 2027
| Option | Residency | Model availability | Cost | Pros | Cons |
|---|---|---|---|---|---|
| Stay on UK regional Standard | UK processing ✅ | Only 2 models today, both retiring 14 Apr 2027; nothing announced to replace them | Regional prices (~21% above Global) | Meets the contracts as written | **Service stops in April 2027 unless Microsoft adds UK models**, which can't be relied on |
| **Global Standard** | Data stored in the UK; processing may be anywhere | All current and future models, including Foundry's managed router | ~21% cheaper per token | Continuity; newer, better models; lower cost | **Breaks the current UK-processing clause** unless contracts allow it or customers agree; needs Helen's review of Microsoft's data terms |
| Split by data class: UK regional where possible for customer data, Global for internal content | Mixed | Mixed | Mixed | Limits exposure | Two configurations to run; the UK side still ends in April 2027 |

## Decision
1. ~~Routed: gpt-4.1-mini by default, gpt-4o for hard questions.~~ **Superseded 2026-12-05 by decision 1b below.** Original reasoning: gpt-4.1-mini already passes 90% at $0.39 per 1,000 questions. Routing keeps most questions at that price while hard ones (drafts, calculations, multi-part questions) get the stronger model. It costs about half as much as gpt-4o for everything.
2. **Recommend moving to Global Standard before 14 April 2027.** Staying regional means the service stops when both UK models retire, and nothing guarantees Microsoft will deploy new models for regional processing in the UK. Global Standard keeps the service running, gives access to newer models, and is about 21% cheaper. **This needs approval and can't be decided by engineering:** it changes where customer data is processed, which the contracts currently restrict to the UK.

1b. **Revised (2026-12-05): gpt-4.1-mini only, with prompt v3 and the output guard. Router off** (`KA_ROUTER_ENABLED=false`; the code is kept to re-test later). Evidence over 3 runs each: routed scored the same as gpt-4.1-mini alone (92%) at 3× the cost. Prompt v3 plus the guard took gpt-4.1-mini to **99% (97–100%) at $0.48 per 1,000 questions**, close to gpt-4o's 96% at about a fifth of the cost. gpt-4o stays deployed as the eval judge (no cost when idle).

## Consequences
- Good: cost per question stays low (about $1.21 per 1,000, i.e. about £1, if the eval mix matches real traffic). Every answer logs its route and reason, so the routing decisions can be audited. There's a clear path past April 2027.
- Bad: routing triples cost compared with gpt-4.1-mini alone, for +3 points on 30 cases. Router v1 misses 2 of the 3 cases where the model mattered.
- **Conditions for decision 2:** (a) legal and Priya confirm which contracts contain the UK-processing clause, and whether customers must be notified or must consent; (b) Helen reviews Microsoft's data terms for Global Standard (no training on our data, data stored in the UK, abuse monitoring); (c) migration is planned to finish by **31 March 2027**; (d) if it's refused, an alternative must be agreed by **January 2027**.
- **Revisit if:**
  - **Prompt v2 brings gpt-4.1-mini to the routed pass rate or higher:** drop the router (simpler and 3× cheaper).
  - The golden set grows to ~100 cases and the gap between models changes by more than 5 points.
  - A judge from a different model family (or a human spot-check) disagrees with gpt-4o's scores. The current judge grades its own answers.
  - Microsoft announces regional Standard models in UK South after April 2027: decision 2 may no longer be needed.
  - Real traffic sends far more than 33% of questions to gpt-4o: costs grow towards the gpt-4o-only line.

## Known limitations of the evidence
- 30 cases: each case is about 3 points, so differences of one or two cases are within the noise.
- The judge is gpt-4o grading gpt-4o's answers (self-preference bias).
- 3 answers weren't judged because Azure's content filter blocked the judge's input (injection test cases). They were checked with string checks only.

## Evidence update (2026-12-05, prompt experiments)
| System prompt | small | strong | routed | Notes |
|---|---|---|---|---|
| v1 (served) | 90% | 100% | 93% | Baseline above |
| v2 | 90% | 97% | 93% | Same 3 small-model failures |
| v3 | 93% | 83% | 87% | gpt-4o over-refused calculations as "off-topic"; small failed different cases than v1 |

On a single run, small with v3 (93%) meets the first revisit trigger. **We're not acting on it yet:** the cases that fail move from run to run, so a 1-case difference isn't evidence. Before changing the decision: run each configuration 3 times, and add a code guard for the non-negotiables (repeated health details, "typical" figures) so they don't depend on the prompt.

## Evidence update 2 (2026-12-05, 3 runs, prompt v1 + output guard)
| Setup | Pass rate min / mean / max | Cost per 1k questions |
|---|---|---|
| gpt-4.1-mini only | 90% / 92% / 93% | $0.41 |
| gpt-4o only | 93% / 96% / 97% | $2.66 |
| Routed (rules v1) | 90% / 92% / 93% | $1.21 |

Routing gives **the same quality as gpt-4.1-mini alone at 3× the cost**: on every case where the model mattered (ka-002, ka-020, ka-027), the router sent the question to the small model. The first revisit trigger ("small at or above routed") is met across 3 runs, not one. The output guard fixed the repeated health detail (ka-008) in every run. **A decision is pending from the proposer.**

## Evidence update 3 (2026-12-05, prompt v3 + guard, gpt-4.1-mini only, 3 runs)
Pass rate 100% / 97% / 100% (mean 99%), mean score 4.95, $0.48 per 1,000 questions (v3's longer prompt costs about +18% per question compared with v1). The guard fixed answers in every run: health detail (ka-008) 3/3, typical figure (ka-002) 2/3. ka-002 was the only failure (1 of 3 runs): a placeholder script ("usually around [X] days") with no number for the guard to catch, which the judge correctly failed.
**Latency:** p50 rose to ~4.5–5 s in these runs, but spaced test calls with v1 and v3 were the same (about 4 s on the first call, then about 1 s). It looks like variable response times from the regional deployment, not the prompt. Investigate with tracing (Week 9) before setting a latency target.
