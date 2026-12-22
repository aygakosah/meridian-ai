# Week 7, explained plainly: automating a process that moves money

*For Gideon. Read sections 1–5 first: they hold the ideas. The rest is evidence and links. Every result here came from a test or a live run.*

---

## 1. The whole thing in one paragraph

Ruth Adeyemi's team receives about 2,400 supplier invoices a month. Someone reads each one, checks it against what was ordered and delivered, and pays it or chases the problem. We built a **pipeline** that does the routine part: it **reads** the PDF, **matches** each line to its purchase order, **decides** by Ruth's rules, **writes a note** when a person is needed, **waits** for approval over £5,000, and **pays once**. On 100 made-up invoices, 62 went straight through, 10 needed only an approval, and 28 were held or sent to a clerk. None was paid that shouldn't have been.

**The idea to take away: AI reads and writes; code decides.** A model never chooses whether money moves.

---

## 2. Workflow or agent?

This is the most useful distinction in agentic AI, and interviewers ask about it.

| | Workflow (Week 7) | Agent (Week 6) |
|---|---|---|
| Who picks the next step | **Code**, fixed in advance | **The model**, as it goes |
| Good for | Known processes: invoices, claims, onboarding | Open questions: "why are Leeds orders late?" |
| Predictable? | Yes, so it can be tested step by step | Less so |
| Our example | Read → match → decide → note → approve → pay | Tom's question → the model picks a tool |

**Rule of thumb: use the simplest thing that works.** A plain function, then one model call, then a workflow, then an agent. Each step up costs money, time and predictability. Most "agents" in real companies are workflows with a few model calls inside, and that is a good thing.

---

## 3. The journey of one invoice

```
 PDF
  │  1 READ     Document Intelligence turns the PDF into fields            AI
  ▼
 fields
  │  2 MATCH    one check per line, all at the same time                   code
  │             (no PO number? a model suggests one, a clerk confirms)     AI, advice only
  ▼
  │  3 DECIDE   Ruth's rules                                               code
  ├──► matches, £5,000 or less ─────────────────────────────┐
  ├──► matches, over £5,000 ──► 5 WAIT for a named person ──┤
  ├──► not delivered yet ─────► hold, look again later      │
  └──► something is wrong ────► 4 NOTE for the clerk   AI   │
                                                            ▼
                                             6 PAY, exactly once           code
```

---

## 4. The three patterns

### Orchestrator-workers: split, work in parallel, combine
**Analogy:** a head chef splits an order, the cooks work at the same time, and the chef checks the plate.

Here one worker checks each invoice line, and the orchestrator combines the results. In the full pattern a *model* decides how to split the work. Ours always splits by line, so code does it. That simpler form is called **parallelisation**.

*Where:* [matching.py](../../services/ap/matching.py), `check_invoice`.

### Evaluator-optimizer: one writes, another checks, repeat
**Analogy:** a junior drafts a letter and a senior sends it back with comments. After three drafts, you use the standard letter.

```
 facts (code) → writer (AI) → code check → evaluator (AI) → clerk
                   ▲               │              │
                   └── what to fix ┴──────────────┘    3 drafts at most, then a plain template
```

Use it when you can say clearly what "good" means and when feedback really improves the draft. Four rules make it work:
1. **Test the checker first.** A one-line checker missed 3 of 9 bad notes. One of those told the clerk to use new bank details.
2. **Code checks what code can prove.** Is every figure real? That is free and exact.
3. **Limit the rounds.** Otherwise two models can argue for ever.
4. **Have a fallback that is always right.**

*Where:* [note.py](../../services/ap/note.py), `write_note`.

### Human in the loop, durably
**Analogy:** a form in someone's in-tray. The office can close, the lights can go off, and the form is still there on Monday.

An approval may take three days. A program that sits waiting would lose everything in a restart. So **waiting is a row in a table**, `awaiting_approval`, and nothing is running. When the person decides, the row changes and the process goes on.

*Where:* [workflow.py](../../services/ap/workflow.py), `decide`.

---

## 5. Seven principles worth memorising

These apply to any AI system that *does* something, not just to invoices.

**1. The model never makes the decision that matters.** It reads, suggests and writes. If the model is wrong, tricked or down, no money moves.

**2. Idempotency: doing it twice is the same as doing it once.** Networks repeat messages. Pressing a lift button five times still calls one lift. Our database allows one payment per supplier and invoice number, so six copies of a message made one payment.

**3. At-least-once delivery is the normal promise.** A queue promises a message *arrives*, not that it arrives *once*. "Exactly once" comes from at-least-once delivery **plus** an idempotent receiver.

**4. The outbox: save the decision and the message together.** If you save "approved" and then crash before sending "pay this", the invoice is stuck for ever. So we save both in one step and send later. The worst case is a repeat, and principle 2 makes that harmless.

**5. Dead-letter queue: put failures aside, don't lose them.** A message that fails 5 times moves to a separate queue with its reason. One bad message can't block the rest, and nobody loses an invoice.

**6. Defence in depth: assume your own code has a bug.** The database itself refuses to post over £5,000 without an approver. The service has no permission to edit the audit trail, delete a payment or add an approver.

**7. A high score is a question, not an answer.** All 24 notes passed both checkers. Reading them by hand showed that three left out the product name. Always read real outputs.

---

## 6. How we tested it

| What | How | Result |
|---|---|---|
| Reading | 100 PDFs against the known answers | 94, then **100 of 100** after telling it the documents were British |
| Matching | 100 invoices with planted problems | **100 of 100** in the right place |
| Matching, unseen data | 4,000 invoices from other random seeds | **0** wrongly paid; 2% of good ones flagged as possible duplicates |
| Suggesting a PO | 14 tricky cases, twice | **14 of 14**, no wrong match |
| The checker | 14 labelled notes, twice | **9 of 9** bad notes caught; 4 of 5 good ones passed |
| The writer | All 24 problem invoices | **24 of 24** on the first draft |
| Approval and payment | Real Postgres; 11 safety rules broken on purpose | All **11** breaks caught |
| Live on Azure | 13 checks | **13 of 13** |
| Everything together, live, with the real models | 100 invoices, end to end | **62%** straight through, 0 wrongly paid, **90 seconds**, **under 1p an invoice** |

**The weak point of all this:** the invoices, the rules, the prompts and the right answers came from the same place. That proves the system does what we meant. It does not prove it copes with a crumpled scan from a real supplier. Only a pilot can.

---

## 7. What works, and what doesn't

**Works**
- Reads, matches, decides, explains, waits and pays, end to end on Azure.
- Exact copies, resends under a new number, wrong prices, short deliveries and wrong totals are all caught.
- The wrong approver is refused, and the refusal is recorded.

**Doesn't, or not yet**
- **Not tried on real invoices.** Ours are clean, computer-made PDFs.
- **No screen, and nothing deployed.** The approval service is built and tested, but it runs only in tests.
- **The AI-written note may not be worth it.** 23 of the 24 problem invoices had one problem, and the plain template handles those. The AI helps when there are several: 134 words instead of 199.
- **On cash alone it barely pays back.** See the [ROI paper](../product/roi-ap-automation.md). The case depends on using the time it frees.

---

## 8. The big trade-offs

| Decision | Chosen | Given up | Why |
|---|---|---|---|
| Who decides | Code | Flexibility | Ruth can read the rules, and an auditor can check them |
| Where approvals wait | A row in Postgres | The features of a workflow engine | "What is waiting?" is one query. Simple to explain |
| Queue tier | Basic, under 1p a month | Built-in duplicate detection (£7.63 a month) | It only spots repeats for a limited time. Our database rule is permanent |
| When unsure about a PO | Suggest nothing | Some convenience | A wrong match can pay the wrong order |
| What the message carries | Only the invoice id | One database lookup | An amount in a message could be old or forged |

---

## 9. What went wrong, and what it taught us

| Problem | Lesson |
|---|---|
| 05/12 was read as 12 May, with **98% confidence** | Confidence is not correctness. Check with other facts: due date after invoice date |
| The checker rejected a good note, then rejected the fix it had asked for | A loop is only as good as its checker |
| A long note was cut off by a limit set for a different task | Shared settings hide assumptions |
| Rate limits stopped the evals | **Capacity is part of the design.** 10,000 tokens a minute gave about 5 calls a minute. Raising it to 50,000 was free, and cut the CI gate from 17 minutes to 6 |
| Sending 62 messages was very slow on Azure, though the tests were instant | A fake has no network. Test the real thing at least once |
| A quantity showed as "6.000" from the database and "6" from memory | Compare your fake with the real thing on the same data |

---

## 10. The bridge to inference and platform engineering

You start that in January. You have already met five of its core ideas:

| You saw | It is called | The next question |
|---|---|---|
| 10,000 tokens a minute gave about 5 calls | **Throughput and quota** | How many requests can one GPU serve? |
| The output limit counts towards the quota before a word is written | **Token budgeting** | Why does output cost more than input? |
| At most 8 calls at once, then wait | **Concurrency and back-pressure** | How does a server batch many users together? |
| A template when the model is down | **Graceful degradation** | How do you fail over between models? |
| Queue, retries, dead letters | **Asynchronous processing** | When should inference be a queue instead of a live call? |

Your Java and AWS background fits here: Service Bus is close to SQS, and dead-letter queues work the same way in both.

---

## 11. Words to know

- **Workflow / agent:** code chooses the steps / the model chooses the steps.
- **Orchestrator-workers:** split a job, do the parts, combine the results.
- **Evaluator-optimizer:** one model drafts, another judges, repeat up to a limit.
- **Human in the loop (HITL):** the process stops for a person's decision.
- **Durable:** survives a restart.
- **Straight-through processing (STP):** the share handled with nobody involved.
- **Idempotent:** doing it again changes nothing.
- **At-least-once:** a message will arrive, perhaps more than once.
- **Outbox:** messages saved in the same transaction as the change they describe.
- **Dead-letter queue (DLQ):** where messages go when they can't be handled.
- **Transaction:** several changes that all happen or none do.
- **Separation of duties:** the person who orders can't approve the payment.
- **Three-way match:** order, delivery and invoice must agree.
- **Mutation test:** break the code on purpose to see whether a test notices.

---

## 12. Open these files, in this order (about 3 hours)

1. **(20 min)** [rules.py](../../services/ap/rules.py). Ruth's rules as settings. The easiest file here.
2. **(40 min)** [matching.py](../../services/ap/matching.py). Find the four outcomes and `check_po_line`.
3. **(30 min)** [note.py](../../services/ap/note.py), `write_note` at the bottom, then the two prompts: [writer](../../agents/prompts/exception-writer.system.v1.md) and [evaluator](../../agents/prompts/exception-evaluator.system.v1.md).
4. **(40 min)** [workflow.py](../../services/ap/workflow.py). **The most important file of the week.** Read the comments first.
5. **(20 min)** [schema.sql](../../data/ap/schema.sql). Find the constraint that stops an unapproved payment.
6. **(20 min)** [test_ap_workflow.py](../../tests/integration/test_ap_workflow.py). Read only the test names: they are the list of promises.
7. **(10 min)** The [ROI paper](../product/roi-ap-automation.md), first page.

Skip on a first read: [queue.py](../../services/ap/queue.py), [extract.py](../../services/ap/extract.py), [suggest.py](../../services/ap/suggest.py), and the data generators. The full log is [week7-ap.md](../architecture/week7-ap.md), with the [runbook](../field/runbook-ap-automation.md) and [UX notes](../product/ux-notes-ap-exceptions.md).

---

## 13. Check yourself

Answer out loud, without looking. If you can't explain it, you've only recognised it.

1. What is the difference between a workflow and an agent? Which is this, and why?
2. Why does the model never decide whether an invoice is paid?
3. "Approved" is saved, then the server crashes before the payment message is sent. What happens in our system?
4. A queue delivers the same message six times. Why is there one payment?
5. Someone puts a message on the queue for an invoice nobody approved. What stops it? Name two things.
6. Why test the evaluator before the writer?
7. The reader was 98% confident and wrong. What do you rely on instead?
8. Why can't this system wait for an approval inside a running program?
9. *(Interview)* "How would you let an AI system make payments safely?" Two minutes.
10. *(AI-103 style)* A document process has fixed steps, needs an audit trail and pauses for approval. Do you choose (a) one agent with all the tools, (b) a workflow with model calls inside it, (c) a group chat of agents, or (d) a bigger model?

<details><summary>Short answers</summary>

1. In a workflow, code chooses the steps; in an agent, the model does. This is a workflow, because the steps are always the same.
2. Models can be wrong or tricked. Code can be tested, and an auditor can read it.
3. The message was saved in the outbox together with the approval, so the next run sends it.
4. The first one inserts the payment. The rest find it already there and do nothing.
5. The worker reads the status from the database and refuses. If that failed, the database constraint would refuse for amounts over £5,000.
6. A writer's score means nothing if its judge is wrong.
7. Other facts that must agree: line totals, net plus VAT, due date after invoice date.
8. It could wait for days, and a restart would lose it.
9. Cover: code decides, the model advises; limits and human approval; idempotent payment; least privilege and an audit trail; a fallback; evals before launch and a pilot.
10. (b).

</details>
