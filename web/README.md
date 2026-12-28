# The web page

One React page over the four Meridian services.

| Screen | What a person does there | Service |
|---|---|---|
| Today | Sees only what needs a person now | late deliveries, invoices |
| Late deliveries | Enters a supplier's new date, checks the plan and messages, approves or dismisses | `services/disruption` |
| Invoices | Adds a PDF, reads what was found, approves or rejects | `services/ap` |
| Ask about orders | Asks a question, and sees which site and dates were looked up | `services/ops_agent` |
| Ask about policy | Asks a question, and sees the documents behind the answer | `services/knowledge` |

## Run it

You need `az login` and access to the dev Terraform state. The page then uses the real dev services as you.

```bash
cd web
npm ci
npm run dev      # http://127.0.0.1:5173
npm test
```

## Give a demo

Run this on the day, from the repo folder. It deletes every invoice, plan and note in dev, dates the data today, refills the screens through the live services, and checks the result. It takes about two minutes.

```bash
uv run python -m data.demo.reset --yes
```

Then, in about ten minutes:

1. **Today:** this is all a person has to look at.
2. **Late deliveries, Copper pipe 15mm 3m:** enter a date two weeks away. Read who gets the spare stock. Change a message to a wrong date and approve: it is refused, with the reason. Put the date right and approve.
3. **Invoices:** add the four PDFs from `data/demo/out/` in order. One is posted without anyone touching it, one needs your approval, one is priced above the order, and one is an invoice already sent under a different number.
4. **Ask about orders:** "Which Leeds orders might be late this week, and why?" Show what was looked up.
5. **Ask about policy:** "How soon must a customer report damaged goods?" Show the source.

An upload limit of 20 an hour for each person allows about two resets and demos in an hour.

## Decisions

- **No server and no secrets.** The page is static files. Each service checks the person's own token, so the page can't give anyone more access than they already have.
- **Whole-page sign-in, no pop-ups or hidden frames.** Tokens are kept for the browser tab only.
- **It talks to five addresses.** The content security policy, written at build time from the real addresses (`dev/siteConfig.ts`), blocks everything else. Each service accepts browser calls from this page only (`WEB_ORIGINS`).
- **The local server adds your token itself**, so it accepts requests from its own page only (`dev/realServices.ts`).
- **The page's files are hosted in the US (East US 2), and the data is not.** Static Web Apps is not offered in the UK, and West Europe refuses new customers. The browser calls the services in UK South directly.
- **Services sleep when idle.** The page wakes all four at sign-in and says so when one is slow to start.
- **Reading confidence is not shown.** In Week 7, wrong dates scored 0.98. A high score would make a mistake look safe.

## What it can't do

- Send a message or move stock. Approving a plan records the decision.
- Clear an invoice that has a problem. The service has no rule yet for who may override a failed check.
- Load another company's orders.

## First deployment (done for dev on 28 December 2026)

1. `az provider register --namespace Microsoft.Web` (once per subscription)
2. `terraform apply` in `infra/envs/dev`
3. `gh variable set WEB_CONFIG --body "$(terraform output -raw web_config)"`
4. Run the `deploy-web` workflow. Later merges deploy on their own.

Two things went wrong the first time. Azure refused new customers in West Europe, and a custom role can't be stored on a single website, only on a resource group or higher. `terraform plan` shows neither. `az deployment group validate` caught the region refusal without creating anything.

Cost: £0 (Static Web Apps Free plan).
