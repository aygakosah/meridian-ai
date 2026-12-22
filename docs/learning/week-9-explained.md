# Week 9, explained plainly: seeing what your AI does, and attacking it yourself

*For Gideon. Sections 1–6 hold the ideas. The rest is evidence and links. Every result came from a real run.*

---

## 1. The whole thing in one paragraph

Until now, if Priya had asked "what does one answer cost?" or Helen had asked "what happens if a supplier sends us something hostile?", we could only guess. This week we built two things. **Tracing** records every step the AI takes, with its time and cost, so one question or one invoice gets one total. **Red teaming** means attacking your own system before somebody else does. We hid hostile text in emails, invoices and ERP records, and one of our four assistants fell for it.

**The two ideas to take away: you can't run what you can't see, and you can't trust what you haven't attacked.**

---

## 2. Tracing: the parcel-tracking of software

A trace is like parcel tracking. You don't only learn "delivered". You see each stop, and how long the parcel sat there.

```
 task late_delivery              3.3 s   $0.0013   2 model calls        ← one TASK
 └─ invoke_agent words           3.3 s                                  ← spans inside it
    ├─ chat gpt-4.1-mini         1.9 s   735 tokens in, 131 out
    ├─ execute_tool save_brief   0.001 s
    ├─ execute_tool save_message 0.001 s
    └─ chat gpt-4.1-mini         1.2 s   883 tokens in, 95 out
```

- A **span** is one timed step: a model call, a tool call, a search.
- A **trace** is all the spans from one request, as a tree.
- A **task** is our word for the thing a person asked for. It carries the totals.

**OpenTelemetry** is the shared standard for this. Because everyone uses the same names, our own code, Microsoft's agent framework and Azure's dashboard all understand each other. You'll meet it again in platform engineering.

---

## 3. Cost per task, not cost per call

A model call costs a tenth of a penny. That tells nobody anything. **"An invoice costs about a penny" is something Ruth can use.**

Three traps we had to avoid:
1. **Counting twice.** The agent's outer span repeats the tokens of the calls inside it. Add everything up and every agent costs double.
2. **Costs that aren't tokens.** Reading an invoice PDF costs $0.01. The model calls after it often cost far less.
3. **Guessing.** If a model has no price in our list, the report says so. It doesn't pretend the call was free.

We checked the totals against a separate counter from Week 8. They matched exactly.

**What tracing can't tell you:** whether the answer was *right*. In our first check it marked two wrong plans as "ok", because they had finished. **Traces tell you cost, speed and failures. Evals tell you quality. You need both.**

---

## 4. Privacy in traces

The easy mistake is to record everything, including questions and answers. Then your monitoring system holds staff questions, customer names and prices, and anyone who can open a dashboard can read them.

Ours records **counts, names and types, never text**. Even an error keeps only its type, because error messages often quote the thing that caused them.
