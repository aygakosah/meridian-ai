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
| 3 | **Remove them from `knowledge-assistant-users` and every `sg-meridian-*` group** | Belt and braces, and it's what the audit expects to see | Measured: document access ends **about 4 minutes** later (one test, 10 Dec) |
| 4 | **Record it:** ticket number, time of each step, who did it | Audit trail | |
| 5 | **Tell Gideon or Marcus**, who check the assistant's audit log for that user ID from the time of the incident | Shows whether anything was read after the removal | |

## What the person can still do after step 1, and for how long

| Endpoint | Expected after the account is disabled | Tested? |
|---|---|---|
| Document questions (`/knowledge/ask`) | **Refused at once** (*expected*): every question makes a fresh "on behalf of" token request to Entra, which should fail for a disabled account; the assistant then refuses rather than searching without them (fail closed) | **No.** Test T2 below |
| General questions and email triage (`/ask`, `/triage`) | Keep working until their existing token expires: **up to about 90 minutes**. These endpoints read no Meridian documents | **No.** Test T3 below |

## Tests still owed to Helen (condition 2)

Run each **three times**, with a dedicated test account (not a real person), and record the worst case.

| Test | Steps | Pass |
|---|---|---|
| T1 group removal | Test user in `sg-meridian-procurement` asks the Northwind question every 30 s; remove them from the group | Record minutes until "not found". Worst case reported to Helen |
| T2 disable account | Same user, signed in, asks a document question every 30 s; disable the account | Refused within one question (expected). Record the actual time |
| T3 existing token | Same, on `/ask` | Record how long it keeps working (expected: until the token expires) |
| T4 not assigned | A tenant user who is not assigned to the app tries to get a token | Refused at sign-in (error AADSTS50105) |

The test account and the test script (`live_permissions.py`) are set up by Gideon; creating the account needs the tenant owner's approval.
