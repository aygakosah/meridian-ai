# UX notes: when an invoice needs a person

**For:** whoever designs and builds the screens. **From:** Gideon Akosah. **Date:** 22 December 2026. **Status:** draft; not yet shown to Dev Mistry or the other clerks, who should see it before anything is built.

## Who uses it

| | Wants | Fears |
|---|---|---|
| **AP clerk** (Dev and two others) | To know what's wrong and what to do, without opening five systems | Being blamed for the system's mistake; being replaced |
| **Approver** (site manager, Ruth, CFO) | To decide in under a minute | Approving something they'll regret |

## Principles

1. **Start with what to do.** The clerk's list is sorted by payment date, and each row says the next action.
2. **A guess must look like a guess.** A PO suggested by AI gets its own label and "Confirm" and "Not this one" buttons. It is never filled in as if it were printed on the invoice.
3. **The supplier's words are shown as theirs.** In quotes, never as our instruction. "Our bank details have changed" is a known fraud.
4. **Never hide a duplicate.** Show both invoices side by side. The second may be a correction.
5. **Say no clearly.** "You raised a purchase order on this invoice, so someone else must approve it" beats a greyed-out button.
6. **Waiting is normal.** "Checked again until 30 December" stops people chasing deliveries that are on their way.

## The clerk's view of one invoice

```
┌───────────────────────────────────────────────────────────────┐
│ Calder Fixings Ltd                        Payment due 22 Dec  │
│ Line 1, PO-500006, Wood screws 4x40 (200): price above the PO │
│                                                               │
│ Invoiced £105.13 a unit, agreed £96.29: £8.84 over (9.2%)     │
│ On 14 units: £123.76 over. Limit for this line: £2.00         │
│ Certain                                                       │
│                                                               │
│ Ask the buyer, J. Patel, whether they agreed this price       │
│                                                               │
│ [Message J. Patel]  [Reject invoice]      Invoice PDF · PO    │
└───────────────────────────────────────────────────────────────┘
```

The invoice PDF is always one click away. The note is a summary, not the evidence.

## When things go wrong

| Situation | What the person should see |
|---|---|
| The AI is down | The plain note, with the same figures. No error: nothing is wrong from their side |
| Someone else decided first | "Already approved by L. Shaw at 10:42" |
| Rejecting without a reason | "Say why you are rejecting it" |
| Approval is late | It moves to Ruth, and the first approver is told. It never approves itself |

## What to measure

- Minutes from opening a problem invoice to finishing it (about 25 today, Ruth's estimate).
- How often a suggested PO is rejected. Above 1 in 10, stop suggesting.
- How often the clerk opens the PDF anyway. Always means they don't trust the note.

## To find out from the clerks

1. What do you look at first today?
2. Is the AI-written note any better than the plain one? Show both, without saying which is which.
3. Who do you message, and where: email, Teams or phone?
