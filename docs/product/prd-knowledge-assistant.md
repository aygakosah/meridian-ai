# PRD: Meridian knowledge assistant

| | |
|---|---|
| **Version** | v1.2 (12 Dec 2026): baseline estimates and pilot names from Aisha Khan's discovery; security conditions from Helen Marsh. v1.1 (8 Dec) added numbers, owners, exit criteria and cost |
| **Author** | Gideon Akosah (AI engineering) |
| **Exec sponsor** | Priya Shah, CTO |
| **Business owner** | Aisha Khan, Head of Customer Service: **proposed, not yet confirmed** (asked in writing, 14 Dec) |
| **Sign-off before go-live** | Helen Marsh, CISO |
| **Decision needed** | Approval to start a staff pilot in late January 2027, with the exit criteria below |

## 1. Problem
Customer service staff answer policy questions all day: returns windows, delivery cut-offs, damaged goods, invoice disputes. The answers live in SharePoint documents that are hard to search. New starters take weeks to learn where things are, and customers get inconsistent answers.

In 2025 a vendor chatbot (about £38k, live for six weeks) quoted a returns window from a year-old FAQ: 30 days for clearance items, when the policy had changed to 14. It cited no sources and had no owner. A customer found the error before we did, on LinkedIn. **Any new assistant has to prove it answers from current documents only, shows where each answer came from, and says "I don't know" when it doesn't.**

**Baseline: estimated, being measured.** Aisha Khan's estimates (12 Dec); a one-week tally sheet with 5 agents from 14 Dec replaces them with measured numbers.
- Agents in the team: **22 agents + 2 team leaders** (solid)
- Policy lookups per agent per day: **10–15** (estimate)
- Minutes per lookup today: **1 if known, 3–5 if searching SharePoint** (estimate); new starters take ~3 months to be confident
- Team leaders interrupted ~**30 times a day each** with policy questions (estimate)
- Rough size of the prize: 22 × 12 lookups × ~3 min ≈ **13 agent-hours a day** spent finding policy (estimate, to be replaced by the tally)

## 2. What we're building (v1)
A staff-only assistant that answers questions **from Meridian's current documents**. Every factual sentence cites its source: document, section and effective date. When the documents don't cover a question, it says exactly that and suggests which team to ask. It drafts customer replies for staff to check. **It never sends anything itself.**

Built and tested in dev (Week 4):
- it searches eight synthetic policy documents;
- superseded versions are excluded by code, not by the prompt;
- its own made-up citations are caught and corrected.

## 3. Users
| In v1 | Why |
|---|---|
| **Customer service agents** (primary) | Most policy questions; the team that felt the 2025 failure |
| Customer service team leaders | Approve escalations and credits over £500; check pilot answers |

| Not users in v1 | Why |
|---|---|
| **Customers** | Nothing goes to a customer without a member of staff checking it (Tom's and Priya's condition) |
| AP clerk / Finance | The invoice use case is separate; it may join after the pilot |
| Procurement, Finance (restricted documents) | Restricted documents are blocked for everyone until per-user permissions exist |
| HR | HR documents are out of scope |

## 4. Success metrics (pilot)
| Metric | Target | Measured by |
|---|---|---|
| Answers judged correct, with a correct citation | **≥ 90%** | Pilot agents mark every answer correct or wrong (thumbs + reason); team leaders review a sample |
| Time to answer a policy question | From **3–5 minutes** (estimate; tally from 14 Dec) to **< 1 minute** | Timed sample before and during the pilot |
| Weekly active pilot users | **≥ 70%** of the pilot group | Usage logs |
| Engineering test set, grown with Aisha's team | **≥ 100 real-looking questions** before 18 March (26 today, all synthetic) | Automated evaluation in every release |

## 5. Guardrail metrics (must hold, or we stop)
| Guardrail | Limit | How it's enforced and checked |
|---|---|---|
| Restricted content shown to someone not allowed to see it | **0**: any one is an incident | Blocked in code today; evaluation cases; audit log |
| Answers citing a superseded document | **0** | Search filter in code; evaluation cases |
| Citations to a source the assistant wasn't given | **0** reaching users | Checked in code; one automatic retry, then a safe fallback |
| "I couldn't find this" on in-scope questions | **< 20%** | Logs (a fixed sentence, so it can be counted). Above this, staff stop using it |
| Cost per question | **< £0.001** (now about £0.0007) | Token logs |
| Response time (95th percentile) | **< 5 seconds** | Logs; detailed tracing from Week 9 |

## 6. Risks
| Risk | Status | What's left |
|---|---|---|
| **Out-of-date policy** quoted (the 2025 failure) | Tested: without a filter, the old returns policy ranked first in 3–4 of 23 test questions. With the filter, 0 | Content owners must mark documents superseded when they change (section 9) |
| **Restricted documents leaking** (e.g. the Northwind haulage contract) | Found after the first dev deploy, contained the same day: restricted documents are never retrieved by anyone | **Not solved, only contained.** Per-user permissions need sign-in on the endpoint, a filter per user, and an audit log. Next engineering step (Week 5), then Helen's review |
| **Public dev endpoint with no sign-in** | Open. Exposure reduced: it can no longer return restricted content | Entra ID sign-in (SSO + MFA) before any pilot user touches it |
| **Answering a neighbouring question** (customer service credits given as the answer to a supplier rebate question; every citation real, answer wrong) | Found in evaluation; fixed in prompt v3 (100% over two runs) | Automated checks can't catch this type; add a judge that checks the answer fits the question |
| **Embellishment** (adding a detail the source doesn't say) | Seen once in testing (v1 prompt) | Faithfulness judge; pilot agents check every answer |
| **Instructions hidden in a document** | Partly mitigated (sources are tagged as data; tag tricks are stripped) | Not yet tested with a planted document |
| **Model retirement** (gpt-4.1-mini, 14 Apr 2027) | Under review with legal and Helen (ADR-002) | Decision by end of January 2027 |

## 7. Out of scope (v1)
- Answering customers directly, or sending anything.
- HR documents; supplier contracts and pricing (until per-user permissions exist).
- Live data from the ERP (order status, stock): that's the operations use case.
- Documents other than the policy set agreed with Aisha.
- Languages other than English.

## 8. Rollout
1. **Before the pilot (by mid-January 2027):**
   - ✅ Entra ID sign-in on the endpoint; ✅ per-user permissions and an audit log (Week 5, dev);
   - Helen's three conditions ([reply](../field/helen-conditions-2026-12-12.md)): assignment required + guest test; repeated revocation tests + [runbook](../security/urgent-removal-runbook.md); who-can-ingest list + honest risk register + no external content;
   - the baseline measured (tally sheet, from 14 Dec);
   - real documents agreed with Aisha, each with a named owner, in one folder ([update process](../field/aisha-followup-2026-12-12.md));
   - known limitations shared ([list](known-limitations-knowledge-assistant.md)).
2. **Pilot (late January, 2 weeks, not the first week of January):** Ravi Patel, Chloe Bennett, Liam Doyle, Megan Hughes and Sam Whitfield, overseen by team leader Jade Morris (chosen by Aisha: expert, new starter, email queue, hybrid, sceptic). No more than ~10 minutes a day of extra work. Every answer is checked by the agent before use; Jade reviews a sample daily.
3. **Exit criteria at the end of the pilot:**
   - **Go** (widen to the whole customer service team): ≥ 90% judged correct, 0 guardrail breaches, ≥ 70% weekly active.
   - **Extend** (2 more weeks, after fixes): 80–90% correct, 0 guardrail breaches.
   - **Stop and rethink:** < 80% correct, or **any** restricted-content or superseded-policy breach.
4. **Board, 18 March 2027:** pilot numbers on accuracy, usage and cost, plus a recommendation.

## 9. Ownership and dependencies
| What | Owner |
|---|---|
| Product decisions, pilot group, success criteria | Aisha Khan |
| **Document content**: accurate, current, superseded versions marked | A named owner per document (the policy's owner role), agreed with Aisha. **Open gap**: nobody owns this today |
| Re-indexing when a document changes | Engineering (manual script now; automatic on upload later) |
| Platform and support | Marcus Bell (IT), L2; office hours |
| Security sign-off | Helen Marsh |

## 10. Monitoring after launch
| Signal | Action |
|---|---|
| Any guardrail breach (restricted content, superseded document) | **Incident: roll back** to the previous version, investigate, tell Helen |
| Accuracy (thumbs) below 90% over a week | Review failed answers, fix forward (prompt, documents or search), re-run the evaluation |
| "Couldn't find" rate above 20% | Check for missing documents with Aisha's team |
| Cost or response time over the limit | Investigate before the next release |

**Roll back or fix forward:** roll back when an answer could cause harm (legal exposure, lost revenue, confidential data shown, a wrong policy given to a customer). Fix forward when an answer is unhelpful but not harmful. Every release runs the evaluation set first; a drop in any guardrail blocks the release.

## 11. Cost
- **Now:** about **$0.81 per 1,000 questions** (about £0.65), for model and search together. Search is on the free tier; document processing is about 1p a page, paid once per document version.
- **Pilot:** 5 agents × ~15 questions a day ≈ 1,500 questions a month ≈ £1 a month. Even 50 agents asking 100 questions a day would be about £70 a month, well inside the £3,000 a month ceiling for all AI running costs.
- **Expected step up:** before the pilot, search moves to a paid tier for real documents and security features: **about £60 a month** (to confirm in Week 5, with approval first).
