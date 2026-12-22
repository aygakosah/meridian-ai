# Is supplier invoice automation worth it?

**For:** Ruth Adeyemi (Financial Controller) and Daniel Reeves (CFO). **From:** Gideon Akosah. **Date:** 22 December 2026. **Status:** draft for Ruth to check first.

## The short answer

**Yes, if the time it frees is used for something. On cash alone, no.** In the middle case it frees about 116 hours a month. That time is worth about £26,000 a year, but it is not money in the bank unless overtime falls, a vacancy is left unfilled, or the team takes on work we pay for today.

**Recommendation:** don't approve the full build yet. Run a four-week pilot that measures the two numbers this depends on: how many real invoices need nobody, and how long a problem invoice takes with the new note.

## The numbers

| A year, unless stated | Low | Middle | High |
|---|---|---|---|
| Hours freed a month | 51 | 116 | 188 |
| Cash saved (overtime, duplicates, discounts) | £5,900 | £12,400 | £21,000 |
| Value of the other freed time | £11,000 | £25,800 | £40,000 |
| Running cost | £11,000 | £8,600 | £6,200 |
| **Net, cash only** | **−£5,100** | **£3,800** | **£14,800** |
| **Net, including freed time** | **£5,800** | **£29,600** | **£54,800** |
| Build cost (once) | £45,000 | £35,000 | £25,000 |
| Payback, cash only | never | 9 years | 20 months |
| Payback, including freed time | 8 years | 14 months | 5 months |

## What each case assumes

| | Low | Middle | High | Where it comes from |
|---|---|---|---|---|
| Routine invoices nobody touches | 40% | 60% | 86% | 86% is our test result, on clean made-up invoices. Real ones will be lower |
| Minutes on a problem invoice (25 now) | 25 | 20 | 15 | **Not measured.** The note should help; nobody has timed it |
| Overtime removed | 25% | 50% | 100% | Our assumption |
| Duplicate losses avoided | 50% | 75% | 90% | Our assumption. Exact copies are always caught in tests |
| Early-payment discounts won back | 0% | 25% | 50% | Our assumption |
| Hosting and support a month | £900 | £700 | £500 | Our assumption, mostly support time |
| Build and rollout | £45,000 | £35,000 | £25,000 | Our assumption. Priya to confirm |

**From Ruth's records:** 2,380 invoices last month; 2.6 staff at about £37,000 each, all in; £6,400 lost to duplicates after recovery; 40 hours of overtime a month.
**Ruth's estimates:** 4 minutes for a routine invoice, 25 for a problem one, 1 in 5 with a problem, £9,000 of missed discounts.

**A check on the estimates:** they add up to 325 hours a month. The team has about 360, so they are plausible.

**Reading and checking an invoice costs under 1p** (£0.008), so about £19 a month. The cost that matters is people: building it and supporting it.

## What is not in the numbers

- **Fraud.** A forged email approval nearly cost £31,000 two years ago. Signed-in approval closes that route. We left it out because one event is not a yearly rate.
- **Jobs.** This frees time; it does not assume anyone leaves. What the time is for is Ruth's decision.

## What would change our mind

| If the pilot shows | Then |
|---|---|
| Fewer than 40% of routine invoices need nobody | Stop, or fix reading first |
| Problem invoices still take 25 minutes | Drop the AI-written note and keep the plain one |
| Ruth has no use for the freed time | The cash case is too weak. Don't build it |

*The arithmetic: `uv run python -m data.ap.roi`.*
