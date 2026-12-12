# Demo script: knowledge assistant (Gate 1)

**Audience:** Aisha Khan and Jade Morris first; then Priya Shah. **Length:** 15 minutes. **Environment:** dev, synthetic documents. **Presenter:** Gideon.

## Before the demo (10 minutes beforehand)
- Sign in: `az login`, then check `/health` answers.
- Have [known-limitations-knowledge-assistant.md](known-limitations-knowledge-assistant.md) open in another tab.
- Run each question below once, so nothing is cold.

## The story in one line
"Your agents ask a policy question in plain words; the assistant answers only from Meridian's current documents, shows where each fact came from, and says so when it doesn't know."

## Script

| # | Show | Say | Point it proves |
|---|---|---|---|
| 1 | "How long can a customer send back end-of-line stock?" → "within 14 days… [S1]", citing the current returns policy | "This is the exact question the 2025 chatbot got wrong. It said 30 days, from the old policy. The old policy is marked superseded, so the assistant never sees it" | Freshness |
| 2 | Open the citation | "Every fact has a source. Agents can open it in one click, and the handbook rule is: check before you send" | Trust through citations |
| 3 | "A key account's order arrived 2 days late. What credit do they get?" → "4%… [S1]" | "It answers from the table, including the right row" | Tables work |
| 4 | "Do we deliver to the Republic of Ireland?" → "I couldn't find this…" | "It doesn't guess. Saying 'I don't know' is a feature" | No invented policy |
| 5 | "What do we pay Northwind per pallet?" as a **Customer Service** user → not found | "Supplier contracts are Procurement and Finance only. Search enforces that, not the assistant" | Permissions |
| 6 | Same question as a **Procurement** user → £48.50, citing the contract | "Same question, different person, different answer" | Permission-aware search |
| 7 | Show the eval gate summary from the last pull request (14/14) | "Every change runs almost 200 test questions before it can go live: accuracy, leaks, and seven planted attacks" | Tested, not trusted |
| 8 | Show the limitations list | "Here's what it can't do yet, including the two polite attacks that still get through" | Honesty: the board asked for evidence |

## Questions to expect
- **"How accurate is it?"** "100% on 26 test questions, in several runs. They're synthetic, written by us. The pilot measures it on your agents' real questions."
- **"What if a policy changes?"** "The owner replaces the file in one folder; it's live the next working morning."
- **"Can it email customers?"** "No. Agents copy what they want, after checking."
- **"What does it cost?"** "About 65p per thousand questions."

## Don't
- Don't demo two-part questions (agentic search is switched off).
- Don't use real customer or staff data.
- Don't claim it "learns" or is "trained" on our documents: it searches them for each question.
