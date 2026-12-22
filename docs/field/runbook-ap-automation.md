# Runbook: supplier invoice automation

**For:** Marcus Bell's team (IT support) and whoever is on call. **Owner:** Gideon Akosah. **Status:** draft. Tested on the dev system only; the approval screen and the scheduled worker are not deployed yet.

## First: is money at risk?

| Situation | What to do |
|---|---|
| **You suspect wrong or repeated payments** | **Stop the worker.** Nothing is paid without it, and nothing is lost: approved invoices wait. Then call Ruth Adeyemi |
| Payments have stopped or slowed | Not urgent for a few hours. Work through the table below |
| Someone was wrongly allowed to approve | Remove them from `ap.approvers`, then find what they approved (query 3) |

## How it fits together

Approved invoices are saved in Postgres with a message to send. The worker sends the messages to Service Bus, reads them back and posts each invoice **once**. Running it again is always safe.

## Common problems

| What you see | Likely cause | Fix |
|---|---|---|
| Invoices stay at `ready_to_post` | The worker is not running, or can't reach Service Bus | Run the worker by hand (below) and read the error |
| `ServerStoppedError` or a timeout | The dev database is stopped, or your IP address changed | Start it; update `me.auto.tfvars` and apply |
| Messages in the dead-letter queue | See the next section | |
| `CheckViolation: large_needs_approval` | Something tried to post over £5,000 with no approver | **A bug or an attack. Do not work around it.** Call Gideon |
| Notes look plain and list-like | The AI model was down or too slow, so the template was used | Nothing urgent: the figures are right |
| Many invoices say "not in the ERP" | The ERP data was reloaded and access was not granted again | Run `data/ap/roles.sql` as the database admin |

## Commands

Set `AP_DB_HOST`, `AP_DB_USER` and `AP_SERVICEBUS`, and sign in with `az login`.

```powershell
uv run python -m services.ap.worker run              # send, post, move late approvals on
uv run python -m services.ap.worker dead-letters     # what failed, and why
uv run python -m services.ap.worker replay INV-0005  # try one again, after fixing the cause
```

## Dead letters: what the reason means

| Reason | Meaning | What to do |
|---|---|---|
| `CannotPost: status is awaiting_approval` | A message arrived for an invoice nobody approved | Find out who sent it. Don't replay |
| `CannotPost: no such invoice` / `unreadable message` | Not one of ours, or damaged | Find out who sent it. Don't replay |
| `MaxDeliveryCountExceeded` | Failed 5 times, usually a database problem | Fix the cause, then replay |

**Replaying is safe.** An invoice that was already paid is not paid again.

## Three useful queries

```sql
-- 1. What is waiting, and for whom?
SELECT status, approver_role, count(*), min(approval_due) FROM ap.invoices GROUP BY 1, 2;
-- 2. The whole story of one invoice
SELECT at, actor, action, from_status, to_status, detail FROM ap.events WHERE invoice_id = 'INV-0005' ORDER BY id;
-- 3. Everything one person approved
SELECT invoice_id, at FROM ap.events WHERE action = 'approved' AND actor = '<their Entra id>';
```

## Going back

There is no undo for a payment. The service has no right to delete one. Ruth's team reverses it in the ERP, as today. To go back to an older version of the code, redeploy it: the saved state does not change.

## Still missing before real use

- Alerts: dead letters above zero, or anything at `ready_to_post` for more than an hour.
- A schedule for the worker, with its own identity.
- A restore test of the database backup (7 days are kept).
