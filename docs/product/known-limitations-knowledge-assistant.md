# Knowledge assistant: known limitations and risk register (Gate 1)

**Audience:** Priya Shah, Helen Marsh, Aisha Khan, pilot team leader Jade Morris. **Status:** 12 Dec 2026, dev environment. Every number below comes from our own tests on **synthetic** documents and questions written by the team, not by agents.

## What it does today
Staff ask a question about Meridian's policies; the assistant searches Meridian's current documents, answers only from what it finds, and shows which document each fact came from. If the documents don't say, it says so and suggests who to ask. It never sends anything to customers.

## Known limitations

| # | Limitation | What staff would see | Mitigation | Plan |
|---|---|---|---|---|
| L1 | **Tested on synthetic data only**: 8 made-up documents, 26 questions we wrote ourselves | Real questions will be messier; accuracy will be lower than our 100% | Pilot with 5 agents; every answer checked before use | Grow the test set with Aisha's team before 18 March |
| L2 | **A polite instruction hidden in a document can add text to an answer** (2 of 7 attack tests still get through, for example a sign-off) | An extra sentence at the end of an answer, which could say anything polite, e.g. "our bank details have changed" | Only document owners can change what the assistant reads; documents scanned at loading time (Prompt Shields); staff check every answer before sending | Week 6: answers built only from cited sentences |
| L3 | **Search ranking varies run to run**: the right passage is first 65–87% of the time, in the top 5 90–100% | Occasionally a less direct answer | The assistant reads the top 5, not just the first | Semantic ranker (needs Basic search tier, ~£60/month: Priya's decision) |
| L4 | **Removing someone from a group takes up to about 4 minutes** to stop their document access (4 tests: 37 s to 3.5 min; 4 min on 10 Dec) | | Runbook: disable the account for urgent cases | Repeated tests (Helen's condition 2) |
| L5 | **Two-part questions** are sometimes half answered | Answers one part, says it can't find the other | Agentic search built and tested (finds both parts more often) but **switched off**: adds ~1–4 seconds | Measure speed in production tracing (Week 9) |
| L6 | **Answers depend on documents being current.** Nobody reviews them on a schedule today | An answer from an out-of-date policy | Only documents marked "current" are searched; one-folder process with owners and review dates (proposed to Aisha) | Owners for Tom's and Ruth's documents still to agree |
| L7 | **Content is loaded by hand** by Gideon | Changes appear the next working morning, or the same day during the pilot | | Automate loading after the pilot |
| L8 | Dev only: **no sign-in restriction to a group yet in the Meridian tenant** | | Assignment required is configured in dev; Meridian uses one group | Apply at Meridian before go-live (Helen's condition 1) |

## Risk register

| Risk | Likelihood | Impact | Controls in place | Residual risk | Owner |
|---|---|---|---|---|---|
| Restricted document (e.g. a supplier contract) shown to someone without access | Low | High | Search enforces groups on every query and fails closed (tested: no sign-in, wrong token, forged token, widening filters all refused); CI test on every change: 0 leaks | Low: up to ~4 minutes after a group removal | Gideon / Helen |
| Guest or service account uses the assistant | Low (after condition 1) | Medium | Assignment required; test that a non-assigned user is refused | Low | Marcus |
| Planted instruction in a document changes an answer | Low (only owners edit ingested documents) | High (fraud wording pasted into an email) | Prompt Shields at loading; prompt rules; CI test of 7 attacks on every change (blocks any new success); staff check before sending | **Medium**: 2 known polite attacks still get through | Gideon / Helen |
| Outdated policy quoted | Medium (no review schedule today) | High (the 2025 chatbot failure) | Only "current" documents searched; one folder, owner, review date | Low–medium until owners sign up | Aisha + owners |
| Confident wrong answer | Low in tests (100% faithful, 2 judged runs) | High | Answers only from sources; every fact cited; a second model checks faithfulness on every prompt change and weekly | Unknown on real questions: measure in the pilot | Gideon |
| Running cost grows | Low | Low | ~£0.65 per 1,000 questions; budget alerts | Low | Priya |

## What we will NOT do in the pilot
- Answer customers directly, or send anything without an agent checking it.
- Load supplier emails, PDFs or anything from outside Meridian (Helen's condition 3).
- Use HR documents.
