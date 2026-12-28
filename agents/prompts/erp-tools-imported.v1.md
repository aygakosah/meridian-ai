---
id: erp-tools-imported
version: 1
owner: aygakosah
changelog: "v1: the order tools for a company's own imported orders. Any site name and order number, no history limit. Written with Claude (28 Dec)"
---
<!-- Read by services/erp_mcp/imported.py. The agent sees only these names and descriptions. -->

## Tool 1: one order
name: get_order
description: "Returns one customer order by its number: customer, site, order date, promised delivery date, status (open, picking, despatched, delivered or cancelled), order value in GBP, line items, and the shipment (carrier, despatch and delivery dates) if it has shipped. A date that is null was not in the file: say it is not recorded. Use it when someone gives a specific order number. Do not use it to find or list orders (use list_at_risk_orders) or for performance figures (use get_delivery_performance). If the number is not in the file, it returns not_found: say so, never guess."
parameters:
- order_id (string, required): the order number as the person wrote it, e.g. 48210 or ORD/2291

## Tool 2: orders at risk of missing their promised date
name: list_at_risk_orders
description: "Lists open orders that are due in the next few days and are still waiting for a supplier delivery that has not arrived. For each order it returns: order number, customer, site, promised delivery date, order value in GBP, and what it waits for (the supplier, the delivery number and its expected date). The reason is the likely cause, not a certainty: present it that way. Use it for questions about what might be late NOW or soon, including 'which suppliers are holding up orders right now'. Do not use it for orders whose promised date has already passed (use query_erp), for past performance (use get_delivery_performance) or for one order number (use get_order). Returns at most 50 orders, soonest due first."
parameters:
- site (string, optional): a site name as the file has it. Leave it out for all sites
- days_ahead (integer, optional, default 14): how many days ahead to look, 1 to 60. "This week" means 5

## Tool 3: delivery performance
name: get_delivery_performance
description: "Returns delivery performance for orders whose promised date falls in a date range, grouped by site, carrier or supplier. For each group it returns: orders due, orders delivered on time, on-time rate (%), and late orders split by likely cause (supplier, carrier, internal, not known). Use it for questions about past performance: on-time rates, and which site, carrier or supplier caused the most late deliveries over a period. Do not use it for orders that might be late in the coming days (use list_at_risk_orders) or for one order number (use get_order). It needs delivered dates: if the file has none, it says so. Turn phrases like 'last month' into exact dates first."
parameters:
- group_by (string, required): one of site, carrier, supplier
- start_date (string, required): YYYY-MM-DD
- end_date (string, required): YYYY-MM-DD, on or after start_date and no later than today
- site (string, optional): a site name as the file has it, to look at one site only. Leave it out for all sites
