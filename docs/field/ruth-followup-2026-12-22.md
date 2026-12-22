# Follow-up: supplier invoice automation with Ruth Adeyemi

| | |
|---|---|
| **To** | Ruth Adeyemi, Financial Controller |
| **From** | Gideon Akosah |
| **Meeting** | Tuesday 22 December 2026, Teams, 30 minutes |
| **Send by** | Thursday 24 December 2026 |

Hi Ruth,

Thank you for your time today. **One thing first: please don't send the 50 real invoices.** I said yes in the meeting, and I shouldn't have. They hold bank details and, for sole traders, personal data, and I agreed with Helen Marsh that no supplier documents go into the system until she has reviewed it. If Dev has already pulled them together, please ask him not to email them. If any have arrived, I'll delete them and tell you and Helen.

I'll keep testing on made-up invoices and ask Helen what she needs before we use real ones. Meanwhile, a description of the scruffy ones would help me copy them: are they scans, phone photos, handwritten, stamped?

Below are your rules as I understood them. Please correct anything that's wrong, because they become the system's rules.

## 1. The rules

| Situation | What the system will do |
|---|---|
| Everything matches, £5,000 net or less | Post it, with nobody involved |
| Price differs from the PO by no more than 0.5% or £2.00 on the line, whichever is lower | Accept it |
| Price is further out than that | Hold it for the buyer who raised the PO. Clerks can't approve a price change |
| Billed for more than we received | Hold the whole invoice. No part-payment |
| Not booked in yet | Wait up to 5 working days and keep checking, then ask a clerk to chase |
| Billed for less than we received | Pay what's billed |
| A line has no PO number, and one PO clearly fits | Suggest that PO and say why. A clerk confirms it |
| A line has no PO number, and two or more POs could fit | Back to the supplier to reissue |
| Same supplier and invoice number as an earlier one | Stop it, link it to the original, and let a person decide |
| Same supplier and amount within 30 days, different number | Hold it for a clerk to check |

Nothing is ever deleted. These rules are fixed steps, not AI judgement. The AI reads the invoice, suggests a PO when one is missing, and drafts the note for your clerk. It never decides that money moves.

## 2. Approvals

| Net amount | Approver |
|---|---|
| Over £5,000, up to £25,000 | Site manager for the site it was delivered to |
| Over £25,000, up to £50,000 | You |
| Over £50,000 | Daniel Reeves |

- The person who raised the PO can't approve the invoice.
- Each approver has a named deputy. After 3 working days with no decision, it comes to you.
- It never approves itself because time ran out.

**How sign-in will work.** I told you the system has authentication. To be exact: the sign-in exists on our other tools, but the approval screen isn't built yet. This is what I'm building:

- Approvers sign in with their own Meridian account. A reply to an email, or a link clicked without signing in, approves nothing.
- The system checks that this person may approve this invoice: the right site, the right amount, and not the person who raised the PO.
- Every decision is recorded with who made it, when, and what they saw.

I'll show you a refused approval as well as a successful one.

## 3. The note your clerks will see

Five parts, in your order: what's wrong, the figures, how sure the system is, what to do and who to ask, and the deadline. Based on your example, with a made-up due date:

> **Line 2, PO-500095, Nitrile gloves: price above PO.**
> Invoiced £49.67 a unit, agreed £45.20: £4.47 over (9.9%). On 6 units, £26.82 over. The limit for this line is £1.36.
> PO number was printed on the invoice, so the match is certain.
> Query with buyer J. Patel. Invoice on hold.
> Due 21 January.

## 4. Your numbers

I'll use these to work out what this is worth. Please don't quote the estimates to anyone as facts yet.

| | Number | How solid |
|---|---|---|
| Invoices | 2,380 last month, normally 2,200–2,600 | AP system |
| Team | 2.6 full-time equivalent, about £37,000 each | Solid |
| Duplicates paid last year | £18,400, about £12,000 recovered | Solid |
| Month-end overtime | About 40 hours a month | Timesheets |
| Early-payment discounts missed | About £9,000 a year | Fairly solid |
| Routine invoice | About 4 minutes | Your estimate |
| Invoice with a problem | About 25 minutes | Your estimate |
| Share with a problem | About 1 in 5 | Your estimate |

## 5. Your team

What I'd like to tell them: *"This handles the routine invoices, so you can spend your time on the ones that need a person."* I won't speak to them about it without you in the room, and I'd like us to do that before they hear it from someone else.

## 6. Questions for you

1. **Is it really the lower of 0.5% and £2.00?** Your example was a penny a unit on 200 units, which is £2.00. On a £200 line, 0.5% is only £1.00, so that invoice would be held. If you want it to pass, the rule should be the higher of the two, or a flat £2.00.
2. **What if a site manager raised the PO?** They can't approve it. Does it go to their deputy, or to you?
3. **When do the 5 working days start:** the invoice date, or the day we receive it?
4. **Could Dev time about 20 invoices,** some routine and some with problems? That would replace the three estimates with real figures.

## 7. What happens next

| Who | What | When |
|---|---|---|
| You | Correct the rules and answer the questions above | When you can; question 1 is the one holding up the matching rules |
| Me | Ask Helen what she needs before we use real invoices | This week |
| Me | Demo on 10 made-up invoices, to you before anyone else | January; I'll offer dates once it runs end to end |
| Both | Talk to your team | You choose the date |

Thanks again,
Gideon
