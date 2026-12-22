# ADR-005: One agent, several agents, or code?

- Status: Proposed (awaiting Priya Shah, CTO)
- Date: 2026-12-22
- Deciders: Gideon Akosah (proposer), Priya Shah (approver), Tom Okafor (owns the rules for sharing out stock)
- Related: `docs/architecture/week8-multi-agent.md` (method, results, limits), ADR-004 (tool security)

## Context
When a delivery is late, Tom's team briefs a coordinator, decides how to fix each order, and writes to the customers affected. We need to choose how to organise the AI that helps, and to set a default for later work, because "use several agents" is often the first suggestion.

## Decision drivers
1. The result is right: a wrong plan or date costs a customer.
2. A person can see why a decision was made.
3. An outsider's email cannot steer the decision.
4. Cost and speed per case.
5. Simple enough for a small team to run.

## Options, measured on 16 cases, twice each
| | Right | Model calls | $ a case | Seconds |
|---|---|---|---|---|
| A. One agent | 27 of 31 | 4.2 | 0.0033 | 10 |
| B. Sequential: analyst, planner, writer | 23 of 30 | 6.2 | 0.0036 | 16 |
| C. Concurrent: all at once | 5 of 31 | 6.4 | 0.0026 | 8 |
| D. Handoff: a model picks who is next | 19 of 30 | 12.8 | 0.0056 | 24 |
| **E. Code decides, one agent writes** | **29 of 31** | **2.1** | **0.0015** | **4** |

Runs that ended in a network timeout are left out (7 of 160, spread over all five). **Corrected 22 Dec:** E was first published as 31 of 31. The grader had missed two briefs that named ordinary orders as key accounts. Overall, A and E are too close to call on this many cases. E still has every plan right (A: 27 of 31) at under half the cost and time, and those are the reasons for choosing it.

## Decision
**E for late deliveries.** Code shares out the stock by Tom's rules. One agent writes the brief and the messages. A coordinator approves.

**The default for new work: start at the top, and move down only when an eval shows the step above is not good enough.**
1. Code, if the rule can be written down.
2. One model call.
3. A fixed workflow with model calls in it.
4. One agent with tools.
5. Several agents.

## When several agents are worth it
| Pattern | Use it when | Do not use it when |
|---|---|---|
| Sequential | Each step needs different tools or permissions, or must be checked before the next | One prompt does it as well |
| Concurrent | The parts do not depend on each other: invoice lines, documents, second opinions | One part needs another's result |
| Handoff | The right expert depends on the conversation, as in customer support | The order is always the same: then code should fix it |

Good reasons to split are **permissions** (the agent that reads outsiders' text cannot act), **context** that does not fit or distracts, **work that really is parallel**, and **different owners**. "It mirrors our team" is not one of them.

## Consequences
**Good**
- Every plan right, and the cheapest and fastest. The plan can be read, tested and explained.
- The supplier's email cannot change the plan, because no model makes it. With our first prompt, a hidden instruction steered the sequential team in 6 of 6 runs.

**Bad / risks**
- Rules in code must be kept up to date, and an exception outside the rules needs the coordinator.
- **Tom has not confirmed the rules.** They were written for this exercise.
- ~~The email still reaches the agent that writes to customers, and the message checks are only in the eval.~~ Fixed in Week 9: that agent no longer gets the email, and the tool refuses wrong dates, promises and other customers' names.

## Failure modes to watch
| Failure | Guard |
|---|---|
| Agents talk in circles | 30 model calls and 120 s a case, in code |
| One agent starts before its input exists | Fix the order in code, or make the tool say "no plan yet" |
| A wrong early step is carried on by every later one | Check each step's output before the next |
| An impossible action | Tools refuse it (21 attempts to move stock that did not exist) |
| An outsider's text steers a decision | Code decides. Split reading from acting |

## Revisit when
A rule for sharing stock cannot be written down; one agent's prompt grows past what it follows reliably; steps need different permissions; or another company's agent has to take part (A2A).
