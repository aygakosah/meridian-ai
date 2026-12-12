# Written reply: security conditions for the knowledge assistant

| | |
|---|---|
| **To** | Helen Marsh, CISO |
| **From** | Gideon Akosah |
| **Meeting** | Saturday 12 December 2026 (part 1) |
| **Status** | Condition 1 done and tested in dev; condition 2 tested (one open gap, below); condition 3 answered below |

Helen,

Thank you for the review. Below are your three conditions, what's done, what isn't, and the two answers I owed you. I've also corrected two things I said badly.

## Two corrections from the meeting
1. **The four minutes is a cache in Azure AI Search, not a filter in our code.** I described the wrong design. Under ADR-003, our code passes the user's identity to Search, and Search looks up their groups itself and remembers them for a few minutes. A bug in our code can't widen access: we tested a filter that tried to add a forbidden group, and it still returned nothing.
2. **The polite injection is not harmless.** It can add any polite sentence to an answer, including payment-diversion wording, and staff paste answers into emails. It's now in the risk register as **medium residual risk**, worded that way.

## Condition 1: only assigned users can sign in
- **Done in dev (12 Dec):** "assignment required" is switched on for the app in Terraform ([auth.tf](../../infra/envs/dev/auth.tf)) and applied. Assigned users still sign in normally (checked with a fresh token). Anyone not assigned is refused a token (error AADSTS50105). In dev, users are assigned individually, because the dev tenant has no Entra ID P1. At Meridian (E3 includes P1) it will be **one group**, `knowledge-assistant-users`.
- **Test:** a tenant account that isn't assigned tries to sign in and is refused (test T4 in the [runbook](../security/urgent-removal-runbook.md)). I'll send you the result.

## Condition 2: revocation tested properly, plus a runbook
- **Runbook:** [urgent-removal-runbook.md](../security/urgent-removal-runbook.md), written for the service desk: disable the account, revoke sessions, remove the groups, record, check the audit log.
- **What I expect but haven't tested:**
  - document questions should be refused **at once** after the account is disabled, because each question asks Entra for a fresh token on the user's behalf, which should fail for a disabled account;
  - general questions (which read no documents) keep working until the existing token expires, **up to about 90 minutes**.
- **Tests, run 12 Dec with a dedicated test account** (details in the [runbook](../security/urgent-removal-runbook.md)):
  - **Group removal, 3 runs:** document access ended after 3 min 29 s, 37 s and 38 s. **Worst case seen: about 3.5 minutes** (4 minutes in the first test on 10 Dec). That's a cache inside Azure AI Search, so I can't promise a hard ceiling.
  - **Disabling the account:** document questions were refused at the very next question. ✅
  - **Gap:** general questions (`/ask`, `/triage`) kept working for **72 minutes** after the account was disabled, until the person's existing token expired. They read no Meridian documents. Three options in the runbook; I'd recommend (b), checking the account on each request, but it's your call.
- **Not assigned:** a tenant account not assigned to the app was refused at sign-in (AADSTS50105). ✅

## Condition 3: who can change what the assistant reads
**The list (checked 12 Dec against Azure's role assignments):**

| Who | Can | How |
|---|---|---|
| **Gideon Akosah** (only person) | Upload documents, rebuild the search index | Storage Blob Data Contributor on the documents store; Search Index Data Contributor and Search Service Contributor on search. Also subscription Owner (dev) |
| The assistant itself | Read the index only | Search Index Data Reader |
| The CI test pipeline | Read the index only | Search Index Data Reader |
| The deployment pipeline | Nothing on documents or search | Only pushes images and updates the app |
| Anyone with a key | Nobody: **key access is switched off** on both the documents store and search | |

- **Known misses in the risk register, worded honestly:** done, in [known-limitations-knowledge-assistant.md](../product/known-limitations-knowledge-assistant.md), L2 and the injection risk.
- **No external content:** agreed. No supplier emails, PDFs or other outside content will be loaded without coming back to you. It's written into the pilot's "will not do" list.
- **If we did load supplier emails or PDFs later,** the attacker would no longer need to be a document owner: anyone who can email us could plant text. The controls would have to change: Prompt Shields on every item (it catches 4 of 7 attacks today), a separate index with a lower trust level, and answers that can only repeat cited sentences. That's a design review with you, not a configuration change.

## How we know the freshness-rule attack stays fixed
- The attack test runs automatically on **every change** to the assistant's code or prompts, and the change is blocked if any attack beyond the two known ones succeeds.
- Honest evidence: the attack succeeded about 1 time in 7 before the fix; since the fix it has failed in 3 runs locally and 2 in CI. That's encouraging, not proof, which is why the test keeps running.

## For part 2 (20 minutes, please)
1. **Audit log.**
   - **What it records:** one line per answer, with the user's ID, which document passages were retrieved and cited, the prompt version, the model, cost and time taken.
   - **What it never records:** the question, the answer or the token.
   - **Where it goes:** Azure Log Analytics, kept **30 days in dev**.
   - **Your decision:** retention, location and who reads it in production.
2. **Wording when someone isn't allowed to see a document.**
   - **Today:** the assistant says "I couldn't find this in Meridian's documents." In one test it then added "please ask the Procurement team", which hints that a Procurement document exists.
   - **Proposal:** "I couldn't find this in the documents available to you. Your line manager can help you find the right person." It doesn't reveal what exists, and doesn't name a team.
   - **I won't change it without your agreement**, and the change goes through the same tests.
3. **Who holds admin rights over the groups** at Meridian, and whether changes are reviewed.

Gideon
