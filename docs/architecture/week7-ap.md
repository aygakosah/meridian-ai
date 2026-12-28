# Week 7: Accounts payable automation (patterns 8 and 9)

Status: in progress, step 1 done 21 Dec 2026. Business owner: the Financial Controller (Priya's canon). End users: the AP clerks.

## Why

Meridian's AP clerks key supplier invoices into the ERP by hand and check each one against the purchase
order (PO) and what the warehouse actually received. Most invoices are routine; the clerks' time goes on
the few that are not (wrong price, short delivery, no PO number, a duplicate). The business case is
**straight-through processing (STP)**: routine invoices post without a person touching them, and people
spend their time on exceptions, with a clear note saying what is wrong. Large invoices (over £5,000)
always need a person's approval, which can take days, so the workflow must survive restarts while it
waits. Roles: AI engineer (extraction, agents, evals), FDE (runbook, exception UX), architect (durable
design, idempotency), PM (ROI model, STP rate as the success metric).

## Concept

```
 invoice PDF
     │
     ▼
 1 Extract ── Document Intelligence prebuilt-invoice → Invoice (Pydantic), per-field confidence
     │
     ▼
 2 Orchestrator ── splits the invoice into lines ──► workers, one per line, in parallel
     │                                               (match line → PO: price, qty, received?)
     │◄────────────── line results ──────────────────┘
     ▼
 3 Decide (code, not the model): every line matches and total ≤ £5,000 ─► POST
     │ exception                                     total > £5,000 ─► AWAIT APPROVAL
     ▼
 4 Evaluator-optimizer: a writer drafts the exception note for the clerk; an evaluator checks it
     (correct figures, says what to do); rewrite until it passes, at most 3 rounds
     ▼
 5 Human in the loop: clerk/approver approves or rejects; state lives in Postgres, so a wait of
     days survives restarts
     ▼
 6 Post to ERP: idempotent (one posting per supplier + invoice number, however often it is retried)

 Between stages: Service Bus queues; a message that fails 5 times goes to the dead-letter queue (DLQ)
```

**Pattern 8, orchestrator-workers:** one coordinator splits a job into independent pieces, workers do
them in parallel, the coordinator combines the results. Here: one worker per invoice line. Most lines are
matched by code (the line carries a PO number); a model is used only when a line has no PO reference and
must be matched by its description.

**Pattern 8, evaluator-optimizer:** one model writes, another checks against a rubric and sends it back
with feedback; loop with a hard limit. Here: the exception note a clerk will act on.

**Pattern 9, human-in-the-loop durable workflow:** the process stops, waits for a person (minutes or
days), then continues exactly where it stopped, even if every server restarted meanwhile.

**The rule that matters most: the model never decides whether money moves.** Matching, tolerances, the
£5,000 threshold and posting are code. Models extract text and write notes.

## Goal

**Done when:** 100 synthetic invoices processed end to end with a measured STP rate (50 is fine).

## Cost (UK South, Azure retail prices, 21 Dec 2026)

| Resource | Price | Expected this week |
|---|---|---|
| Document Intelligence prebuilt (existing AI Services resource) | £7.63 per 1,000 pages | 100 one-page invoices ≈ 76p per full run |
| Service Bus **Basic** namespace (queues + dead-lettering; no topics, no duplicate detection) | £0.038 per million operations, no fixed charge | well under 1p |
| Model calls (gpt-4.1-mini) for notes and description matching | as Weeks 3–6 | a few pence per run |
| Postgres (existing), Container Apps (scale to zero) | unchanged | unchanged |

## Decision (21 Dec): option C, state in Postgres + Service Bus

| Option | How the wait for approval works | For | Against |
|---|---|---|---|
| **A. Agent Framework workflow + checkpoints** | `ctx.request_info()` pauses; the checkpoint is saved; an approval resumes from it | Same framework as Week 6; built-in request/response | Checkpoints need durable storage we provide; "which invoices await approval?" means reading checkpoints, not a query |
| **B. Azure Durable Functions** | the orchestrator waits for an external event, with a timer for escalation | The textbook pattern; timers and replay built in | A new compute platform (Functions) and programming model in one week |
| **C. State in Postgres + Service Bus** (recommended) | the invoice row's status is `awaiting_approval`; approving it puts a "post" message on the queue | Simplest; every state is a SQL query, so audit and "what's waiting?" are free; restarts can't lose it | We write the state transitions ourselves (tests needed); escalation timers are a scheduled job |

Under C, the Agent Framework workflow still runs steps 2–4 for each invoice (patterns 8); it simply
ends when a person is needed, instead of staying paused for days.

## Step 2 results: extraction (21 Dec)

`services/ap/extract.py` maps prebuilt-invoice (API 2024-11-30) onto `ExtractedInvoice`; money is
`Decimal`, every field keeps its confidence. Eval: `evals/run_ap_extraction.py` (results cached in
`data/ap/out/di/`, so re-runs are free).

| Run | Invoices with every field right | What was wrong |
|---|---|---|
| 1 | 94/100 | 5 invoices: day and month swapped (05/12/2026 read as 12 May), **confidence 0.98**; 2: address run into the supplier name (confidence 0.31) |
| 2: `locale="en-GB"`, supplier name = first line | **100/100** | none |

**Confidence does not predict errors here.** The date swaps scored 0.98; flagging fields below 0.8
would have caught 2 of 12 errors and wrongly flagged 329 correct fields. So confidence is recorded,
not used to route invoices. Cross-checks in code are the safety net (step 4): line total = qty × unit
price, net + VAT = total, due date after invoice date (the swapped dates would fail that one).

**Honest limit:** these are clean, computer-made PDFs. Scans, photos and handwriting would score
lower; a real pilot needs a sample of the Financial Controller's actual supplier invoices.
Cost: 100 pages at £7.63 per 1,000, about 76p per uncached run.

## Step 3 results: business rules from the Financial Controller (Ruth Adeyemi, 22 Dec)

These become code in step 4. Hard = from the AP system; gut = Ruth's estimate.

| Rule | Value |
|---|---|
| Agreed price | the PO price (not the price list) |
| Price tolerance | **0.5% or £2.00 per line, whichever is lower**; above it → the buyer who raised the PO |
| Billed more than received | hold the **whole** invoice; never part-pay |
| Not received yet | **hold up to 5 working days**, re-check; then a clerk chases |
| Under-billed | pay what is billed |
| Approval threshold | **£5,000 net (excluding VAT)**. (generator fixed in step 4) |
| Approvers (net) | £5k–£25k site manager of the delivery site; £25k–£50k Financial Controller; > £50k CFO |
| Separation of duties | the person who raised the PO cannot approve the invoice |
| How approval happens | signed in to a system (Entra), never an email reply |
| Away / no decision | named deputy; **3 working days without a decision → Financial Controller**; never approves itself |
| Line with no PO number | the system may **suggest** a match (same supplier, product, qty, received, not invoiced) with its reason; a clerk confirms; two candidates → supplier reissues |
| Duplicate (hard) | same supplier + invoice number → stop |
| Duplicate (soft) | same supplier + same amount within 30 days, different number → clerk checks |
| Duplicates | never deleted: flagged and linked to the original (it may be a correction) |

**Exception note, five parts in order:** what is wrong (line, PO, product) · the figures per unit and
per line, %, how far outside tolerance · how sure the system is (and why, if it guessed) · what to do
and who to ask · the deadline or payment run at risk. Nothing else.

**Baseline for the ROI model:** 2,380 invoices last month (2,200–2,600 normal, hard); 2.6 FTE at about
£37k each (hard); routine about 4 min, problem invoice about 25 min (gut); about 1 in 5 has a problem
(gut); duplicates paid £18,400 last year, £12,000 recovered (hard); early-payment discounts missed
about £9,000 a year; month-end overtime about 40 h a month (timesheets).

**Not accepted:** real supplier invoices. Synthetic data only, and Helen's condition 3 says no supplier
PDFs without her review. The real-invoice pilot needs her sign-off and a data-sharing note first.

## Step 4 results: matching (22 Dec)

| Piece | File | What it does |
|---|---|---|
| Rules | `services/ap/rules.py` | Ruth's values as settings: a changed answer is a changed value |
| Orchestrator + workers | `services/ap/matching.py` | invoice-level checks, one worker per line at the same time, one decision |
| Lookups | `services/ap/erp.py` | POs, and invoices already seen (in memory now, Postgres in step 6) |
| PO suggestion | `services/ap/suggest.py` | code shortlists, the model judges "same product", code decides |

Four outcomes: **post**, **approve** (matches, over £5,000 net), **hold** (not booked in yet; checked
again for 5 working days), **exception** (a clerk). Every finding carries its figures and who can fix
it, which is what step 5 writes the note from.

**Result on the 100 invoices, from what was actually extracted: 100/100 in the right place.** 62 post
(STP rate **62%**), 10 approve, 4 hold, 24 exception. Posted but needed a person: **0**.

**What that does not prove.** The same person wrote the invoices and the rules. So: one test per rule
and boundary (`tests/unit/test_ap_matching.py`), and 4,000 invoices from 40 other random seeds. Wrongly
posted there: 0. But 57 of 2,880 good invoices (2%) were flagged as possible duplicates, because
genuine repeat orders can have the same amount. That is Ruth's 30-day rule working as stated. Our
catalogue is tiny, so the real rate is unknown.

**PO suggestion** (`agents/prompts/po-suggest.system.v1.md`, gpt-4.1-mini). Bar: two runs with no wrong
match and at least 12 of 14 right.

| Check | Result |
|---|---|
| 14 golden cases (look-alikes, two that fit, none that fit, an injected instruction) | 14/14, twice |
| Every catalogue product in the supplier's wording, against that supplier's whole range | 24/24, twice |
| The 5 real cases in the 100 invoices, as extracted (`run_ap_matching --suggest`) | 4 right, 1 "several", 0 wrong |

The "several" (INV-0049) is correct: two unbilled POs have the same product and quantity, so under
Ruth's rule the supplier reissues. Cost: about $0.0005 per line.

*Weaker evidence than it looks:* Claude wrote the prompt, the golden cases and the supplier wording,
and the catalogue has 24 products. A real supplier's wording is the test that counts. A unit test
stops golden cases being copied into the prompt.

**When the model is down** (rate limit, outage, content filter) the line goes to a clerk with no
suggestion. The invoice is not failed, and the supplier is not asked to reissue it.

**Decisions**
- **Plain `asyncio.gather`, not an Agent Framework workflow** (a change from the plan). Every step is
  fixed and in code, so a workflow engine would add a dependency and no behaviour.
- **This is the simple form of orchestrator-workers.** In the full pattern a *model* decides how to
  split the work. Here the split is one worker per line, so code does it. The exam term for this
  form is parallelisation (sectioning).
- **The model only judges wording.** Lines without a PO number now carry the supplier's own wording
  in the test data; with identical wording a string comparison would be enough.
- **Added beyond Ruth's rules:** quantity already billed by earlier invoices counts against the PO;
  a PO quoted for a different product goes to a clerk; credit notes (negative lines) go to a clerk.

**Open questions for Ruth**, besides those in the 22 Dec follow-up:
- Suppliers often word a product differently even when they quote the PO number. Today that goes to
  a clerk; is a matching number, quantity and price enough?
- Should a same-amount invoice still be flagged when it bills different, unbilled POs?
- Which site manager approves an invoice covering POs from two sites?

## Step 5 results: exception notes, evaluator-optimizer (22 Dec)

```
 facts (code) ─► writer (model) ─► code check ─► evaluator (model) ─► clerk
                    ▲                  │ problems      │ problems
                    └──────────────────┴───────────────┘   at most 3 drafts, then the plain template
```

| Piece | File | What it does |
|---|---|---|
| Facts, code check, template, loop | `services/ap/note.py` | does every sum, decides the action and who to ask, checks figures |
| Writer prompt | `agents/prompts/exception-writer.system.v1.md` | five parts, copy figures, one cause told once |
| Evaluator prompt | `agents/prompts/exception-evaluator.system.v1.md` | seven faults that code cannot see, and what not to fail |
| Evals | `evals/run_exception_notes.py` | `evaluator` (14 labelled notes), then `writer` |

**Who checks what.** Code checks what it can prove: every number is in the facts; required figures, PO
numbers, names and the due date are present. The evaluator judges meaning: swapped prices, a guess
called certain, an instruction Ruth does not allow, padding. All 9 bad notes in the labelled set pass
the code check, so only the evaluator can stop them.

**Bars.** Evaluator, two runs: 0 bad notes passed, at most 1 of 5 good notes failed. Writer: no note
falls back to the template, at least 6 of the 7 kinds pass on the first draft.

**Baseline, one run with one-line throwaway prompts:** the evaluator caught 6 of 9 bad notes and passed
5 of 5 good ones. It missed a possible duplicate called proven, a planted "bank details have changed"
instruction, and padding.

**Results**

| Check | Result |
|---|---|
| Evaluator, 14 labelled notes, two runs | bad notes caught **9/9** twice; good notes passed 4/5 twice (the same one, over wording) |
| Writer, all 24 exceptions | **24/24** passed on the first draft, 0 fell back to the template |
| Length | 56 words on average, template 62; the five-problem invoice 134 against 199 |
| Cost | about $0.0015 a note |

**What went wrong on the way**
- **Cut-off notes.** The shared output limit (300 tokens, sized for ticket triage) truncated the
  five-problem note. Notes now use 600.
- **The evaluator misled the writer.** On that invoice it rejected a correct draft, then rejected the
  "fix" it had asked for: it applied one problem's uncertainty to all of them. A loop is only as good
  as its evaluator.
- **24/24 was not perfect.** Reading the notes by hand showed 3 that suggested a PO without naming the
  product. Both checks had passed them. The code check now requires it.
- **The quota is the speed limit.** 10,000 tokens a minute is about 5 of these calls, so 24 notes took
  about 10 minutes. The CI gate is slow for the same reason.

*Weaker evidence than it looks:* Claude wrote the prompts, the labels and the invoices.

**Decisions**
- **The model does no sums and picks no actions.** It copies figures, and code supplies what to do.
- **The clerk always gets a note.** After 3 drafts, or if the model is down, a template is used. It
  passes the code check on every exception in 8 generated sets.
- **Is the model worth it here?** 23 of our 24 exceptions have one problem, and the template already
  covers those. The model should help most with several problems at once (INV-0081: 199 words from the
  template). Step 7 compares the two; if clerks see no difference, use the template.

**Open question for Ruth:** the deadline shown is the invoice's due date. She also asked for the payment
run at risk, and we do not have the payment-run calendar.

## Step 6 results: approval, queue and posting (22 Dec)

```
 intake ─► on hold / exception ─► checked again ─┐
    │                                            ▼
    ├─► awaiting approval ── approve ──► ready to post ─► outbox ─► Service Bus ─► worker ─► posted
    │          └── reject ─► rejected         ▲                        │ 5 failures
    └── matches, £5,000 or less ──────────────┘                        ▼
                                                               dead-letter queue
```

| Piece | File | What it does |
|---|---|---|
| State, constraints, audit trail | `data/ap/schema.sql`, `roles.sql` | own schema `ap`, so reloading the ERP cannot wipe an approval |
| Approval and posting rules | `services/ap/workflow.py` | intake, decide, escalate, post |
| Postgres lookups | `services/ap/store.py` | the same answers as the in-memory versions, on all 100 invoices |
| Queue and worker | `services/ap/queue.py`, `worker.py` | outbox, Service Bus, dead letters, replay |
| Approval API | `services/ap/app.py` | see what waits for you, approve, reject |

**Five ideas**
1. **Waiting is a row, not a running program.** An approval can take days and survives any restart.
2. **Idempotent posting.** A queue may deliver a message twice. `ap.postings` allows one payment per
   supplier and invoice number, so a repeat does nothing.
3. **Outbox.** "Approved" and "send a message" are saved together. A crash can repeat a message, which
   is harmless, but cannot lose one.
4. **Dead letters.** A message that can never work, or fails 5 times, is set aside with its reason and
   can be replayed after the cause is fixed.
5. **The database is the last guard.** It refuses to post an invoice over £5,000 with no approver,
   whatever our code says. The service cannot edit the audit trail, undo a payment or add an approver.

**Tests: real Postgres, in CI too.** Five copies arriving at once: one passes. Six deliveries of one
message: one payment. Two people deciding at once: one decision. All 100 invoices from arrival to
payment: 62 posted straight through, 10 after approval, none paid beyond what was received. Breaking
11 safety rules one at a time: every break was caught.

**Live test on Azure** (`python -m data.ap.live_check`, real Postgres and Service Bus): all 13 checks
passed. 62 paid straight through and 10 after approval. A paid invoice's message sent three more times:
no extra payment. A message for an unapproved invoice: dead-lettered with its reason, then replayed
safely after approval. A worker that always breaks: Service Bus gave up after exactly 5 tries.

**Only the live test showed this:** the first version opened a new Service Bus connection for every
message, and the run timed out while sending 62 messages. Connections are now kept open and
messages go in batches. A fake queue has no connection cost, so the unit tests could not see it.

**Found on the way:** Postgres returned "6.000 already billed" where memory gave "6". Quantities are now
formatted in one place.

**Our choices, for Ruth to confirm**
- An invoice covering two sites goes to the Financial Controller, not to a site manager.
- A late CFO approval stays with the CFO, because it is above the Controller's £50,000 limit.
- A rejected invoice gives its quantity back to the PO.

**Not done yet**
- Reminders to approvers, and the clerk's buttons for exceptions.

## As a service (28 Dec)

```
 PDF ─► API (ca-ap-dev) ─► read ─► check ─► Postgres + outbox ─► Service Bus ─► job: post it
        signs you in                                   job every working morning: re-check, escalate
```

| Piece | File |
|---|---|
| Upload, list, detail, approve, reject | `services/ap/app.py` |
| Read to decided, shared by the API, the worker and the eval | `services/ap/pipeline.py` |
| Identity, sign-in, API and two jobs | `infra/envs/dev/ap-service.tf` |
| Database login, run once | `data/ap/grant_app.py` |

**What had to be added before it could run on its own**
- **A way in.** Nothing accepted a PDF; only the evals loaded invoices.
- **What was read is now saved.** Held invoices could not be checked again without it.
- **Limits.** Five pages, 4 MB, and 20 uploads an hour per person. The reader charges per page, so one
  2,000-page upload would otherwise cost about £15.

**The same file twice is one invoice.** Its id comes from the file's contents, so it is not read again
or paid for again.

**If the queue is down, an approval is still saved.** The message stays in the outbox for the worker.

**Tested on a laptop (28 Dec)** with the real reader, model, database and queue; only sign-in was faked.
Two invoices were posted, one waited for its delivery, and one went to a clerk with a note. The wrong
approver was refused, and the refusal was recorded. An upload takes 9 to 14 s once warm, 7 to 8 s of it
reading the PDF. The first four, sent together from cold, took 28 s each.

**First deploy (28 Dec): it did not start.** The PDF reader package was listed as a development tool, so
it was on the laptop and missing from the image. Tests could not see that, because they run with the
development tools installed. CI now imports every service inside the image it builds.

**A stopped database and a waiting message do not mix.** The job fails before it takes the message, so
Service Bus starts it again every minute until the database is back. Nothing is lost, but it uses compute.

**In dev, one person holds every approver role**, so that one person can show the whole flow. In real
use each role is a different person.

## Step 7 results: 100 invoices end to end (22 Dec)

`uv run python -m evals.run_ap_pipeline`: what Document Intelligence read, matched with live PO
suggestions, notes written and saved, posted through Service Bus on Azure.

| Measure | Result |
|---|---|
| Straight-through rate | **62%** (62 posted; 10 waiting for approval; 4 on hold; 24 with a clerk) |
| In the right place | 100/100 |
| Posted but needed a person (guardrail) | **0** |
| Notes | 24 saved, all written by the model, 23 on the first draft |
| Cost per invoice | £0.0076 to read, $0.0004 for the models: **under 1p** |
| Time | 90 s for all 100 (51 s to check and write notes, the rest to post) |

Reading was cached from step 2, so its time is not included. Its cost is.

**62% is a test result, not a forecast.** The share of problem invoices was chosen by us (28 of 100 are
not clean), and the PDFs are clean.

Business documents: [ROI](../product/roi-ap-automation.md), [runbook](../field/runbook-ap-automation.md),
[UX notes](../product/ux-notes-ap-exceptions.md).
