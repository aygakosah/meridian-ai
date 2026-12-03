# Use-case scoring: Meridian AI programme

| | |
|---|---|
| **Date** | December 2026 |
| **Author** | Gideon Akosah |
| **Inputs** | [Discovery 01](../field/discovery-01.md) (Priya Shah, Tom Okafor) |
| **Decision owner** | Priya Shah, CTO |
| **Status** | Draft: scores and weights to be agreed |

## Criteria (score 1–5; higher is always better)

| Criterion | Weight | 1 = | 3 = | 5 = |
|---|---|---|---|---|
| **Value** | 30% | Nice to have; no measurable gain | Clear benefit, rough numbers | Large, **measured** gain (money, time, customers) |
| **Feasibility** | 20% | New ground for us; many moving parts | Known patterns, some integration work | Proven pattern, few systems involved |
| **Data readiness** | 20% | Data missing, unstructured or untrustworthy | Exists but needs cleaning or access approval | Available, accurate, accessible now |
| **Risk** (5 = lowest) | 20% | Customer-facing, or acts on its own; errors are costly | Internal; errors caught by a person | Internal, read-only, low harm if wrong |
| **Cost** (5 = cheapest) | 10% | High build and run cost | Moderate | Low build and run cost |

Weights must add up to 100%. **Set them before scoring.**

**Why these weights:** Value is highest because the board wants evidence with real numbers on 18 March. Feasibility, Data and Risk are equal: the 8-week deadline with a team new to AI, the stale-data lesson from the chatbot, and "no more incidents" matter about the same. Cost is lowest because none of the candidates strains the £180k budget, and run cost is controlled by design.

## Candidates

| # | Use case | Users | Notes from discovery |
|---|---|---|---|
| 1 | **Knowledge assistant**: answers staff questions from policies and manuals, with citations | Customer service, all staff | Priya's starting point; no baseline yet; content ownership unclear |
| 2 | **Late-shipment early warning**: ranked at-risk list in Teams/inbox by 07:00 | Coordinators | Tom's #1; 91% vs 95%; supplier dates in the ERP unreliable |
| 3 | **Delay message drafting**: draft customer emails with the new date; coordinator approves and sends | Coordinators | Tom's #3; needs #2 to know what's late |
| 4 | **Supplier email date extraction**: read supplier emails/PDFs, extract the real delivery date | Coordinators | Unstructured; shared mailboxes; source of truth for #2 |
| 5 | **Invoice automation**: extract invoices, match to purchase orders, approval over £5k | Finance | Financial Controller not interviewed yet; no numbers |
| 6 | **Ops analyst Q&A**: ask questions about orders, stock and suppliers in plain English | Managers, coordinators | ERP read-only replica; text-to-SQL |
| 7 | **Legacy carrier portal automation**: an agent logs in and checks consignments | Coordinators | Saves up to 1 h/day; no API, so fragile |
| 8 | **Customer-facing "where's my order" chatbot** | External customers | >1,000 calls/week; the last chatbot failed |

## Scores

| # | Use case | Value | Feasibility | Data | Risk | Cost | **Weighted total** |
|---|---|---|---|---|---|---|---|
| 2 | Late-shipment early warning | 5 | 3 | 3 | 3 | 4 | **3.70** |
| 1 | Knowledge assistant | 3 | 4 | 4 | 3 | 3 | **3.40** |
| 4 | Supplier email date extraction | 4 | 3 | 2 | 4 | 3 | **3.30** |
| 3 | Delay message drafting | 4 | 3 | 2 | 2 | 4 | **3.00** |
| 6 | Ops analyst Q&A | 2 | 3 | 3 | 4 | 4 | **3.00** |
| 5 | Invoice automation | 3 | 3 | 2 | 2 | 3 | **2.60** |
| 8 | Customer-facing chatbot | 4 | 2 | 2 | 1 | 3 | **2.50** |
| 7 | Legacy portal automation | 2 | 1 | 3 | 3 | 3 | **2.30** |

Weighted total = 0.3·V + 0.2·F + 0.2·D + 0.2·R + 0.1·C. Sorted highest first.

### Reasons
- **#2 Early warning:** *V5*: the hardest numbers we have (91% vs 95%, £14k a quarter in credits, a lost £400k customer). *F3*: combines several sources and needs ranking logic. *D3*: ERP supplier dates are unreliable, customer tier isn't maintained, carrier feeds unconfirmed. *R3*: internal, and a person decides what to do. *C4*: one daily batch run, cheap.
- **#1 Knowledge assistant:** *V3*: real pain, but **no baseline**. *F4*: retrieval with citations is a well-established pattern. *D4*: documents exist and are accessible, but content ownership and staleness are open issues (a case can be made for 3). *R3*: internal, and an agent reads the answer before passing it on; the board's sensitivity about the chatbot is handled in the recommendation, not here. *C3*: per-question model cost plus a search index.
- **#4 Supplier email dates:** *V4*: suppliers cause ~50% of lateness, and this supplies the real dates #2 needs. *F3*: document extraction is an established pattern, but formats vary and mailbox access needs approval. *D2*: unstructured emails, PDFs and phone calls. *R4*: internal and read-only; emails are untrusted input (prompt-injection risk). *C3*: extraction cost per email.
- **#3 Delay message drafting:** *V4*: addresses the reason the £400k customer left. *F3*: drafting is easy; the approval workflow and sending are the work. *D2*: needs correct new dates **and** correct contacts, and both are unreliable today. *R2*: goes to customers, although a person approves every message. *C4*: short drafts, cheap. **Depends on #2.**
- **#6 Ops analyst Q&A:** *V2*: nobody asked for it, so the value is speculative. *F3*: answering questions by generating database queries is hard to make accurate. *D3*: the read-only replica is accessible, but data quality issues remain. *R4*: internal and read-only; the main risks are wrong numbers and showing data to people who shouldn't see it. *C4*: low volume.
- **#5 Invoice automation:** *V3*: **capped at 3 because nobody in finance has been interviewed**, so there are no numbers. *F3*: established pattern, but matching to purchase orders and posting to the ERP is real work. *D2*: unknown. *R2*: writes to the ERP and involves money. *C3*. **Re-score after the Financial Controller discovery.**
- **#8 Customer-facing chatbot:** see the calibration example above. Ruled out for now by Priya (internal first).
- **#7 Legacy portal automation:** *V2*: up to an hour a day saved, but only for one carrier. *F1*: an agent operating a website screen by screen breaks whenever the page changes. *D3*: the portal's data is accurate but only reachable through its screens. *R3*: sandboxed and read-only, but needs stored login credentials, and the carrier's terms of use may prohibit it. *C3*. **First ask the carrier for an export or data feed.**

### Sensitivity check
- If #2's Data drops to 2 (no reliable dates until #4 exists), #2 scores **3.50** and still ranks first.
- If #1's Data drops to 3 (content ownership unresolved), #1 scores **3.20** and falls just below #4 (3.30).
- If Risk goes to 25% and Value to 25%, #2 still ranks first.

**Conclusion:** #2 is top under every reasonable variation. The gap between #1, #4 and #3 is small, so **sequencing and dependencies decide their order, not the scores.**

**Calibration example, #8:** *Value 4*: it could absorb many of the 1,000+ weekly calls, but the volume is an estimate. *Feasibility 2*: needs live order data, customer identity checks and a public channel. *Data 2*: order status depends on the same unreliable dates as #2. *Risk 1*: customer-facing and answering on its own, which is exactly what failed last time; Priya ruled it out for now. *Cost 3*: moderate.

## Dependencies and sequencing

```
                    ┌──────────────────────────────────────────────────┐
  PLATFORM          │ Entra ID sign-in · model access · citations ·    │  built once,
  (built with #1)   │ evaluation gate · audit log · cost tracking · CI/CD │  reused by all
                    └──────────────────────────────────────────────────┘
                          │                │                │
   #1 Knowledge assistant │    #4 Supplier email dates     │
                          │          │ (real dates)        │
                          │          ▼                     │
                          │    #2 Early warning ──────► #3 Delay messages
                          │          ▲                (person approves)
                          │          │ carrier status
                          │    carrier feeds (#7 only if no feed exists)
```

| Use case | Needs first | Reuses from the platform |
|---|---|---|
| #1 Knowledge assistant | Nothing (builds the platform) | — |
| #4 Supplier email dates | Mailbox access approved (Marcus, Helen) | Sign-in, model access, document extraction, evaluation gate, audit |
| #2 Early warning | Accurate dates (#4), confirmed carrier feeds, agreed definition of "on time" | All of the above + Teams delivery |
| #3 Delay messages | #2, a person-approval step, up-to-date customer contacts | All of the above |
| #6 Ops analyst Q&A | Read-only ERP replica access | Sign-in, model access, evaluation, audit |
| #5 Invoice automation | Finance discovery (not done) | All of the above |

## Recommendation

**Build the knowledge assistant (#1) first as a short, staff-only pilot, and prepare early warning (#2) and supplier date extraction (#4) in parallel, so they become the second use case.**

1. **#1 is the safest way to build the shared platform.** It is the most established pattern, and it directly applies every lesson from the 2025 chatbot: answers only from current documents, with citations; a test set and accuracy bar before launch; a full audit trail; "I don't know" with routing to a person; and named owners. The sign-in, model access, evaluation, logging and cost tracking it needs are exactly what #2, #3 and #4 reuse. That is how the second use case becomes faster and cheaper than the first.
2. **#2 scores highest (3.70) but isn't ready to build.** Its value is the best evidenced (91% vs 95% on-time, £14k a quarter in credits, a lost £400k customer), but the supplier dates it depends on are unreliable, carrier feeds are unconfirmed and mailbox access needs approval. Starting it now would mean starting on bad data.
3. **The parallel groundwork for #2 and #4 over the next 6–8 weeks:** shadow the coordinators; measure how wrong the ERP supplier dates really are; confirm carrier feeds (and ask the legacy carrier for an export); agree mailbox access with Marcus and Helen; agree with Tom how on-time is measured; measure the knowledge assistant's baseline with Aisha.
4. **For the board on 18 March:** a live knowledge assistant with measured accuracy, usage and cost per question; measured baselines for operations; and #2 + #4 in build on the same platform.

**Deliberately not doing yet:**
- **#8 Customer-facing chatbot:** not until internal use has proven itself.
- **#7 Legacy portal automation:** ask the carrier for a data feed first.
- **#5 Invoice automation:** re-score after finance discovery.
- **#6 Ops analyst Q&A:** no one has asked for it; revisit once #2 exists, because coordinators may want to ask questions about the flags.

**Decision needed from Priya:** agree the sequence, and confirm Aisha Khan as the business owner for #1.
