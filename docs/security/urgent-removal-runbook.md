# Runbook: urgent removal of a user's access to the knowledge assistant

**Audience:** IT service desk (L1) and Marcus Bell (L2). **Owner:** Gideon Akosah. **Status:** draft for Helen Marsh's condition 2 (12 Dec 2026). Times marked *expected* are not yet tested.

## When to use it
Someone must lose access **now**: gross misconduct, suspected compromise, a leaver walked out of the building. For normal leavers and role changes, the HR leaver process (group removal) is enough.

## What controls access (in one line each)
- **Getting in:** only people assigned to the app ("assignment required") can get a sign-in token. At Meridian this will be one group, `knowledge-assistant-users`.
- **What they can read:** Azure AI Search checks their groups (for example `sg-meridian-procurement`) on every search, and caches the answer for a few minutes.
- **A token they already have:** valid for about 60–90 minutes after they signed in. Disabling the account doesn't cancel it.

## Steps (in this order, all in the Microsoft Entra admin centre)

| # | Step | Why | Effect |
|---|---|---|---|
| 1 | **Disable the account** (Users → the user → Edit properties → Account enabled: No) | Stops new sign-ins everywhere | Immediate for new sign-ins |
| 2 | **Revoke sessions** (Users → the user → Revoke sessions) | Cancels their refresh tokens, so apps can't quietly sign them in again | Immediate for refresh tokens |
| 3 | **Remove them from `knowledge-assistant-users` and every `sg-meridian-*` group** | Belt and braces, and it's what the audit expects to see | Measured: document access ends **37 s to 3.5 min** later (4 tests, 10 and 12 Dec; worst 3 min 29 s) |
| 4 | **Record it:** ticket number, time of each step, who did it | Audit trail | |
| 5 | **Tell Gideon or Marcus**, who check the assistant's audit log for that user ID from the time of the incident | Shows whether anything was read after the removal | |

## What the person can still do after step 1, and for how long

| Endpoint | Expected after the account is disabled | Tested? |
|---|---|---|
| Document questions (`/knowledge/ask`) | **Refused at once**: every question makes a fresh "on behalf of" token request to Entra, which fails for a disabled account; the assistant refuses rather than searching without them (fail closed) | **Yes, T2 (12 Dec):** the first question after disabling got 503 "Could not check your document access" |
| General questions and email triage (`/ask`, `/triage`) | **Keep working until their existing token expires.** These endpoints read no Meridian documents | **Yes, T3 (12 Dec):** `/ask` kept answering for **72 minutes** after the account was disabled, until the token expired (then 401) |

## Tests for Helen (condition 2): run 12 Dec

Run with a dedicated, unlicensed test account ("KA Test User"), not a real person, against the deployed dev app. Script: polls every 30 s.

| Test | Steps | Result |
|---|---|---|
| T1 group removal (×3) | Test user in `sg-meridian-procurement` asks the Northwind question; remove them from the group | Cut off after **209 s, 37 s, 38 s**. Worst case **3 min 29 s** (and about 4 min in the 10 Dec test). Access came back 39 s after being re-added, each time |
| T2 disable account | Same user, signed in, asks a document question; disable the account | **Refused at the first question** (0 s): 503, fail closed ✅ |
| T3 existing token | Same, on `/ask` | **Kept working 72 min**, until the token expired. Gap: see below |
| T4 not assigned | A tenant user who is not assigned to the app tries to get a token | **Refused at sign-in**, AADSTS50105 ✅ |

**Open gap from T3.** A disabled user keeps `/ask` and `/triage` for up to about 75 minutes. Those endpoints read no Meridian documents, so nothing confidential is exposed, but it is still a disabled person using a company system. Options for Helen to choose from: (a) accept it, documented; (b) make `/ask` and `/triage` also exchange the token on each request, so they fail like `/knowledge/ask` (adds about 0.2 s and one Entra call per request); (c) shorten access-token lifetime with a token lifetime policy (needs checking against current Entra licensing).

The test account was created with the tenant owner's approval on 12 Dec and is removed after the tests.
