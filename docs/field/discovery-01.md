# Discovery 01: Meridian AI platform

| | |
|---|---|
| **Date** | 3 December 2026 |
| **Interviewees** | Priya Shah, CTO (executive sponsor) · Tom Okafor, Operations Director |
| **Interviewer** | Gideon Akosah |
| **Status** | Draft v2. Sections for Aisha Khan (Customer Service) and Helen Marsh (Security) to follow |
| **Distribution** | Priya Shah, Tom Okafor |

---

## Summary

Meridian wants a **reusable AI platform**, not one-off tools. The first use case should be **staff-facing** (not customer-facing) and in people's hands within about **eight weeks**, with a working pilot and real numbers ready for the **board on 18 March**.

The previous AI attempt (a vendor chatbot, about £38k, withdrawn after six weeks) failed for operational reasons rather than technical ones: stale content, no testing, no visibility, no hand-off to a person and no owner. **Each of these is now a requirement.**

**Operations has the clearest measurable problem.** On-time delivery is **91%** against a **95%** contractual target, which cost **£14k in service credits** last quarter and lost a **£400k-a-year customer**. Six coordinators spend about **half their day chasing information** instead of fixing problems, and customers usually hear about delays only after their goods fail to arrive. Tom wants to **know early, have the chasing done for him and have customer messages drafted**, with **a person approving anything that is sent**.

**The knowledge assistant has no baseline yet.** Nobody knows how much time customer service staff spend finding answers. That needs measuring before its value can be shown.

---

## Who

| Person | Role in this programme | Notes |
|---|---|---|
| Priya Shah, CTO | Executive sponsor; accountable to the board | Wants a platform, predictable cost, reuse |
| Tom Okafor, Operations Director | Business owner for orders and shipments use cases | Judges success on on-time delivery (91% → 95%) and service credits |
| Daniel Reeves, CFO | Approves any single commitment over £50k | Will ask for payback and a baseline first |
| Helen Marsh, CISO | **Must sign off before go-live** | Expected to probe prompt injection, data leakage and audit |
| Marcus Bell, Lead Engineer + 2 data engineers (part-time) | Will own and run the platform after handover | No AI experience yet. Can describe ERP and carrier data feeds |
| Aisha Khan, Head of Customer Service | Likely business owner of the knowledge assistant | Can give the baseline, user numbers and "where's my order" call volumes |
| Ops coordinators (6: two per site) | **Main users** of any shipment tool | Know the real process; worried about their jobs (see Risks) |
| Site managers (Leeds, Daventry, Bristol) | Receive the daily late-shipment report | Tom briefs them on Fridays |
| Account managers | Know which customers matter most and the right contacts | Customer tier and contacts in the ERP are out of date |
| Financial Controller | Business owner for invoice use cases | Name to be confirmed |
| Content owners (HR, Legal, Ops, Finance) | Should own the accuracy of the documents the AI quotes | **No clear owner today** (see Risks) |

## Current process

### Operations: a typical day (Leeds; Daventry and Bristol are similar)
1. **06:00** Picking starts from pick lists the ERP produces overnight.
2. **About 07:00** Coordinators export a report from the ERP (orders due out today, supplier deliveries due in) into a **spreadsheet**, then check it against stock on the shelves and goods arrived at the dock.
3. **Chasing:** for anything that looks wrong, coordinators phone and email suppliers and carriers. Two carriers have tracking websites; the third has an old portal where **each consignment has to be looked up by hand**.
4. **Telling customers:** coordinators *should* email customers about delays, but it depends who is on shift. Usually the customer finds out when goods don't arrive, rings customer service, and customer service rings the coordinators.
5. **Afternoon:** second picking wave, carrier collections at about 16:00, more firefighting.
6. **End of day:** coordinators update the spreadsheet and email it to Tom and the site managers.

A Power BI dashboard exists but **isn't trusted**: its data is a day behind.

### Finding information (all staff)
- Staff search SharePoint (policies, product manuals, supplier contracts) or ask colleagues. New customer service starters take "weeks" to learn where things are, and answers to customers are inconsistent.
- **Unofficial AI use:** staff paste contracts, customer emails and other material into free public chatbots. A ban was tried and didn't work.

### Support model
IT service desk (first line), Marcus Bell's team (second line), office hours only.

## History: the previous AI attempt

| | |
|---|---|
| What | Customer-facing vendor chatbot, bought by Marketing and integrated by IT (2025) |
| Outcome | Live for six weeks, then withdrawn after it gave a customer an incorrect returns policy (it said 30 days; the policy for clearance items had changed to 14) |
| How it was found | The customer complained publicly on LinkedIn |
| Direct cost | About **£38,000** (licence and integration), plus goodwill refunds |
| Real cost | **Lost trust**: the board now wants evidence before launch, and the customer service team is sceptical |

**Causes and the requirement each one creates:**

| Cause | Requirement for this programme |
|---|---|
| Answered from a year-old FAQ export | Answers come from **current source documents**, with **citations** |
| Never tested with our own questions | **Test set of real questions** and an agreed accuracy bar **before** launch |
| No logs and no visible sources | Full **audit trail** (question, answer, sources, user) |
| Answered everything confidently | **Says when it is unsure** and routes to a person |
| No owner after go-live | Named **business owner** and **content owners** before launch |

## Pain

Source key: **Hard** = from the ERP or contracts · **Estimate** = the interviewee's own judgement · **UNKNOWN** = still to find out.

### Operations (Tom)
| Pain | Number | Source |
|---|---|---|
| Orders delivered late | On-time **~91%** (about **3,500–3,600 late orders a month** out of ~40,000) | Hard |
| Missing contractual targets | Key trade contracts require **95%** on-time | Hard |
| Service credits paid | **~£14,000 last quarter** | Hard |
| Lost customers | One regional builders' merchant, **~£400k a year**, left last year: *"It's not that you're late. It's that we never hear from you until it's too late."* | Hard (one known case) |
| Coordinator time spent chasing | **~3 hours a day per coordinator × 6 ≈ 18 hours a day** (~half their job); ~200 chases a day | Estimate |
| Old carrier portal | **3–4 minutes per consignment**, up to **1 hour a day** | Estimate |
| Slow supplier responses | Email: hours to next day. Phone: ~10 minutes a call | Estimate |
| Causes of lateness | ~**50%** suppliers late inbound, ~**25%** carriers, ~**25%** internal (stock location, picking) | Estimate. **Not measured** |
| Customers not told about delays | "Most of the time"; depends who is on shift | Estimate |
| "Where's my order" calls to customer service | **Over 1,000 a week** | Estimate. **Ask Aisha** for the real figure |
| Stock location accuracy | ~**96%** (1 in 25 picks not where the system says) | Hard (last stock count) |

### Knowledge and security (Priya)
| Pain | Number | Source |
|---|---|---|
| Customer service time spent searching for answers | **UNKNOWN**: number of agents, searches per day, minutes per search | Ask Aisha |
| Confidential data pasted into public AI tools | **UNKNOWN** | Ask Helen (any monitoring or incident data?) |
| Manual invoice processing | **UNKNOWN** | Ask the Financial Controller |
| Duplicated AI tools across teams (risk rather than current pain) | — | Priya: "I don't want five teams buying their own AI tool" |

## Data and systems

| Source | Contents | Access and quality |
|---|---|---|
| SharePoint: policies and product manuals | Company policies, product documentation | **All staff** |
| SharePoint: supplier contracts and pricing | Contract terms, rates | **Procurement and finance only** |
| SharePoint: HR documents | HR policies and records | **Out of scope** for now |
| ERP (reporting replica) | Orders, promised dates, stock, purchase orders, customers, invoices | **Read-only** replica; personal data under UK GDPR. **Supplier expected dates are often wrong** (the date we asked for, not the real one). Customer tier field not maintained. Customer contacts often out of date |
| Supplier emails | Real delivery dates, in the email body, as PDF attachments or by phone | **One shared mailbox per site** plus coordinators' own inboxes. Unstructured |
| Carrier tracking (2 carriers) | Consignment status | Websites; IT believes **data feeds (APIs)** exist. Confirm with Marcus |
| Carrier tracking (legacy carrier) | Consignment status | **Web portal only**: log in, look up one consignment at a time. **No export, no API** |
| Coordinators' spreadsheets | Daily at-risk tracking | Shared drive; **a different format at each site** |
| Account managers' Outlook | Correct customer contacts; which customers matter most | Not in any system |
| Coordinators' experience | Which suppliers and carriers are unreliable, and when | **Not written down anywhere** |
| Power BI dashboard | Operations reporting | A day behind; not trusted |
| Microsoft 365 / Entra ID | Collaboration, identity, groups, Teams | Single sign-on and MFA for all access |

Note: the old FAQ export the chatbot used should **not** be a source.

## Constraints

**Security and compliance**
- **UK data residency:** UK South as the main region, UK West for disaster recovery. This is required by customer contracts. If a service or model isn't available in the UK, raise it with Priya; don't work around it.
- **Identity:** Entra ID with single sign-on and MFA. No shared accounts. **No API keys** in configuration or on laptops.
- **Permission-aware answers:** the AI must respect existing document permissions. A single account that reads everything is not acceptable.
- **ERP:** read-only replica only. **Any write needs human approval.**
- **Audit:** log who asked what, what the AI answered and which sources it used.
- **Training:** written confirmation (the actual terms) that Meridian's data isn't used to train models.
- **Go-live:** requires **Helen Marsh's sign-off**.

**Operations (Tom)**
- **A person approves anything sent outside Meridian**, to customers *and* to suppliers. Automatic *lookups* (carrier sites, reading supplier emails) are fine. Fully automatic sending may be reconsidered later, once trust is earned.
- **Deliver into existing tools: email inbox or Teams. Not a new dashboard.**
- **The at-risk list must be ready by about 07:00**, when coordinators start.
- **Not a headcount reduction.** The aim is to move coordinators from chasing to fixing.

**Commercial and timeline**
- **Budget:** £180k for the first six months (cloud, licences, contractors). Could reach about £400k in year one if value is shown.
- **Approval:** any single commitment over £50k needs the CFO's sign-off and a business case with payback.
- **Run cost:** production AI cloud spend under about **£3,000 a month** across all use cases, with **cost per question** visible.
- **Timeline:** staff-facing pilot in about **8 weeks** (end of January); **board demo on 18 March**.
- **Scope:** **internal first**. Nothing customer-facing until it has proven itself.
- **Support:** office hours only. No 24/7 cover this year.

## What the operations team asked for

In Tom's priority order. Requirements, not solutions yet.

1. **Early warning:** a ranked list of at-risk orders waiting at 07:00, with the reason (supplier not confirmed, carrier delay, stock short), the most important customers first.
2. **Automatic lookups:** carrier status, especially the legacy portal, and supplier dates read from emails.
3. **Drafted customer messages** with the new date, reviewed and sent by a coordinator.
4. **Suggested fixes:** ship from another site, split the order, or use a faster carrier. The coordinator decides.

## Success criteria

Targets marked *draft* need agreement with the owner named.

### Operations (owner: Tom)
| Measure | Target | How measured |
|---|---|---|
| On-time delivery | **91% → 95%** | ERP. **Confirm how the 91% is calculated today** |
| Service credits | **£14k a quarter → near zero** | Finance records |
| Customers told before the delivery date | *Draft:* ≥ 90% of late orders | Log of approved and sent customer messages |
| Warning time | *Draft:* at-risk orders flagged ≥ 24 hours before the promised date | Compare flag time with the promised date |
| Coordinator time spent chasing | **~3 h/day → *draft* ≤ 1 h/day** | Time study before and during the pilot |
| "Where's my order" calls | *Draft:* −30% | Customer service call data (Aisha) |
| Accuracy of at-risk flags | *Draft:* most flagged orders really are at risk, and few late orders are missed | Compare flags with actual outcomes |

### Knowledge assistant (owner: Aisha, to confirm)
| Measure | Target | How measured |
|---|---|---|
| Accuracy | *Draft:* ≥ X% correct on a test set of N real customer service questions (X and N to be recommended by 18 Dec) | Automated evaluation against an approved question-and-answer set |
| No invented policy | **0** made-up policy answers in testing | Same test set, including trick questions |
| Knows its limits | Says "I don't know" and routes to a person when sources don't cover the question | Test questions it *shouldn't* answer |
| Adoption | *Draft:* ≥ 50% of the customer service team active weekly by 18 March | Usage logs (team size to be confirmed by Aisha) |
| Time saved | Minutes saved per agent per day compared with the baseline | Measure the baseline before the pilot, then again during it |

### Platform (owner: Priya)
| Measure | Target | How measured |
|---|---|---|
| Cost | Cost per question or task reported; total under £3k/month in production | Cost tracking per request |
| Reuse | The second use case is delivered faster and cheaper than the first | Compare effort and cost of use cases 1 and 2 |

## Risks

| Risk | Likelihood | Impact | Mitigation |
|---|---|---|---|
| Wrong answers from out-of-date content (a repeat of the chatbot) | Medium | High | Answer only from current sources with citations; named content owners; test set gate before launch |
| **No content owners**, so documents go stale | High | High | Ownership model recommended to Priya; every indexed document set has an owner and a review date |
| **No baseline** for the knowledge assistant, so value can't be proven and funding stalls | High | High | Measure the baseline with Aisha's team before the pilot starts |
| **Coordinators see the tool as a threat to their jobs** and don't support it | High | High | Tom states publicly it's about fixing, not headcount; coordinators help design and test it; measure time moved to fixing problems, not jobs removed |
| **Wrong delay date sent to a key customer** | Medium | High | A person approves every message; message shows its sources; start with the lowest-risk customers |
| **Poor data quality** (supplier dates in the ERP, stock location, customer tier, contacts) leads to wrong flags | High | Medium | Use supplier emails as the source of real dates; have account managers confirm customer tiers; measure flag accuracy from week one |
| **Lateness causes and the 91% figure aren't reliably measured**, so improvement can't be proven | Medium | High | Agree the measurement method with Tom before the pilot; record a cause for each flag |
| **Legacy carrier portal** has no API; automating it is fragile | High | Medium | Start with the two carriers that have feeds; treat the portal as a later, separately tested step; ask the carrier for an export |
| Confidential data exposed to the wrong staff | Medium | High | Permission-aware retrieval using Entra ID groups; tests that try to access restricted content |
| Customer data reaching a model outside the UK, or used for training | Low | High | UK region and deployment type confirmed in writing; Microsoft data terms reviewed with Helen |
| Prompt injection (for example malicious text in a supplier email or document) | Medium | High | Treat email and document content as untrusted; content safety controls; red-team tests before Helen's review |
| Low adoption because of scepticism after the chatbot | Medium | High | Involve users early; internal-first rollout; visible citations and sources to build trust |
| Cloud cost overrun | Low | Medium | Budgets and alerts; cost per task tracked; smaller models where good enough |
| IT team can't run it after handover (no AI skills) | Medium | Medium | Pair with Marcus's team throughout; runbooks; training plan |
| 18 March deadline slips | Medium | Medium | Narrow first scope; demo with real numbers even if the feature set is small |

## Open questions

| # | Question | Who can answer |
|---|---|---|
| 1 | What accuracy threshold and test-set size should we commit to for the knowledge assistant? | **Gideon to recommend** (by 18 Dec) |
| 2 | What ownership model: platform, use case and **content**? | **Gideon to recommend** (by 18 Dec) |
| 3 | **Which use case comes first?** Operations has the clearest numbers; the knowledge assistant was Priya's starting point | **Gideon** (use-case scoring) **→ Priya to decide** |
| 4 | How is the 91% on-time figure calculated, and by whom? | Tom, then Marcus |
| 5 | Do the two carriers really offer data feeds (APIs)? Can the legacy carrier provide an export? | Marcus; the carrier account manager |
| 6 | Can we have read access to the site shared mailboxes for supplier emails? What does Helen require? | Marcus, Helen |
| 7 | How many "where's my order" calls a week, really? | Aisha Khan |
| 8 | How many customer service agents, how many searches a day and how long each? | Aisha Khan |
| 9 | Which document sets are current, and who owns each one? | Aisha Khan, then the content owners |
| 10 | Which customers are "key"? Can the account managers maintain the tier field? | Account managers, via Tom |
| 11 | Are the models we need available with data processed in the UK? | **Answered 3 Dec:** only partly. In UK South, regional "Standard" deployments (processing in the UK) exist only for older models (gpt-4.1-mini, gpt-4o, embedding models). Newer models are "Global Standard" only (processing may be outside the UK). gpt-4.1-mini retires 14 Apr 2027. **Decision for Priya: residency vs model currency** (ADR-002) |
| 12 | Where are Microsoft's written terms on not training on customer data? | Gideon to provide, Helen to review |
| 13 | Is there any data on how much staff use public AI tools today? | Helen Marsh |
| 14 | What does the board want to see on 18 March: format and length? | Priya Shah |

## Next steps

| Action | Owner | Due |
|---|---|---|
| Send this summary to Priya and Tom for corrections | Gideon | **Thu 3 Dec, end of day** (before Tom's site managers' meeting on Fri 4 Dec) |
| Shadow a coordinator at Leeds from 07:00, and collect a sample spreadsheet, supplier email and portal screenshots | Gideon (Tom to arrange) | Mon 7 Dec |
| Technical session on the ERP replica, carrier feeds and shared mailboxes | Gideon, Marcus | by Wed 9 Dec |
| Discovery meeting with Aisha Khan (baseline, users, call volumes, content) | Gideon | by Fri 11 Dec |
| Introductory security meeting with Helen Marsh | Gideon | by Fri 11 Dec |
| Check model availability and data processing in UK regions | Gideon | by Fri 11 Dec |
| Introductions to Aisha, Helen and Marcus | Priya | Mon 7 Dec |
| Use-case scoring and recommendation on which to build first | Gideon | Fri 11 Dec |
| Recommendation: accuracy threshold and ownership model | Gideon | Fri 18 Dec |
