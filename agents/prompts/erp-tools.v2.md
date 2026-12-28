---
id: erp-tools
version: 2
owner: aygakosah
changelog: "v2: 62 days of history instead of 56, so last month can always be answered (28 Dec); v1: first tool names and descriptions for the ERP MCP server"
---
<!--
The agent reads ONLY these names and descriptions to decide which tool to call and what to pass.
It never sees our code. Write each one for a smart new colleague who has never seen the ERP.

For each tool, fill in:
  name:         verb_noun, lowercase, e.g. get_order
  description:  2-5 sentences. What it returns; WHEN to use it; when NOT to use it (point to the
                right tool instead); any limits (date range, max rows).
  parameters:   each with type, allowed values / format, and a one-line description.
-->

## Tool 1: one order (answers "Where is order SO-104471?")
name: get_order
description: "Returns one customer order by its id: customer, site, order date, promised delivery date, status (open, picking, despatched, delivered or cancelled), order value in GBP, line items, and the shipment (carrier, despatch and delivery dates) if it has shipped. Use it when someone names a specific order. Do not use it to find or list orders (use list_at_risk_orders) or for performance figures (use get_delivery_performance). If the order does not exist, it returns not_found: say so, never guess."
parameters:
- order_id (string, required): "SO-" followed by 6 digits, e.g. SO-104471

## Tool 2: orders at risk of missing their promised date (answers "Which Leeds orders might be late this week, and why?")
name: list_at_risk_orders
description: "Lists open orders that are due in the next few days and are still waiting on stock from a supplier purchase order that has not arrived. For each order it returns: order id, customer, site, promised delivery date, order value in GBP, and the likely reason (the supplier, the purchase order id and its expected date, or 'expected date already passed'). The reason is the likely cause, not a certainty: present it that way. Use it for questions about what might be late NOW or soon, including 'which suppliers are holding up orders right now'. Do not use it for past performance or on-time rates (use get_delivery_performance) or for one named order (use get_order). Returns at most 50 orders, soonest due first; an empty list means nothing is at risk in that window."
parameters:
- site (string, optional): one of LDS (Leeds), DAV (Daventry), BRS (Bristol). Leave it out for all sites
- days_ahead (integer, optional, default 5): how many days ahead to look, 1 to 14. "This week" means 5

## Tool 3: delivery performance (answers "What's our on-time rate this month by site?", "Which carrier caused most late deliveries in the last 4 weeks?", "Which suppliers are holding up the most orders?")
name: get_delivery_performance
description: "Returns delivery performance for orders whose promised date falls in a date range, grouped by site, carrier or supplier. For each group it returns: orders due, orders delivered on time, on-time rate (%), and late orders split by cause (supplier, carrier, internal). Use it for questions about past performance: on-time rates, and which site, carrier or supplier caused the most late deliveries over a period, including 'which suppliers held up the most orders last month'. Do not use it for orders that might be late in the coming days (use list_at_risk_orders) or for one named order (use get_order). Data covers only the last 62 days, up to today; convert phrases like 'this month' or 'the last 4 weeks' into exact dates first."
parameters:
- group_by (string, required): one of site, carrier, supplier
- start_date (string, required): YYYY-MM-DD, no earlier than 62 days before today
- end_date (string, required): YYYY-MM-DD, on or after start_date and no later than today
- site (string, optional): one of LDS, DAV, BRS, to look at one site only. Leave it out for all sites
