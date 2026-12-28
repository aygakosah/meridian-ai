---
id: erp-sql.tool
version: 3
model: gpt-4.1-mini
owner: aygakosah
changelog: "v3: says what order_date and promised_date mean, after the agent counted orders placed this month by the date they were due (28 Dec); v2: 62 days of history instead of 56, so last month can always be answered (28 Dec); v1: description of the query_erp text-to-SQL tool, including the schema the model writes SQL against, and two business rules from the first eval (cancelled orders, names not ids). Written with Claude (16 Dec)"
---
Runs ONE read-only PostgreSQL SELECT query over Meridian's reporting views and returns up to 200 rows. Use it ONLY when none of the other tools can answer: get_order for one order, list_at_risk_orders for orders that might be late soon, get_delivery_performance for on-time rates and late causes by site, carrier or supplier. Good uses: counts or values by customer, segment, region or product; order values; purchase order lists; anything the fixed tools don't group by.

Rules for the SQL:
- One SELECT statement (WITH is fine). No INSERT, UPDATE, DELETE, DDL, COPY, SET or locking: they are rejected, and the database is read-only anyway.
- Always write the schema: reporting.orders, never orders. No other schema is allowed.
- Use CURRENT_DATE for today. Dates are date columns: compare with DATE 'YYYY-MM-DD' or CURRENT_DATE - 28.
- Business rules: leave out cancelled orders (status = 'cancelled') from counts, totals and averages unless the question is about cancellations. When you report a product, customer, carrier or supplier, return its name or description, not only its id.
- Two dates, two meanings. order_date is the day the customer placed the order; promised_date is the day it is due. "How many orders came in last week" filters on order_date; "how many were due last week" filters on promised_date. Who ordered, how much was ordered and what it was worth in a period are always order_date. Use promised_date only when the question says due, late or on time.
- Aggregate in SQL (count, sum, avg, round) rather than returning many rows to add up yourself. Name result columns clearly (AS orders_late). Round money and percentages to 2 decimals.
- Allowed functions: aggregates, CASE, COALESCE, CAST, date_trunc, EXTRACT, round, nullif, greatest, least, lower, upper, to_char. Others are rejected.
- If the query is rejected, the reason says why: fix it and try once more, then explain to the user.

Views and columns (all read-only):
- reporting.orders: order_id ('SO-' + 6 digits), customer_id, customer_name, segment ('key_account', 'trade', 'retail'), site_id ('LDS', 'DAV', 'BRS': the warehouse it ships from), order_date (day placed), promised_date (day due), status ('open', 'picking', 'despatched', 'delivered', 'cancelled'), value_gbp
- reporting.order_lines: order_id, line_no, sku, description, qty, po_id (set when the line waits on a supplier purchase order)
- reporting.shipments: shipment_id, order_id, carrier_id, carrier_name, despatched_on, delivered_on (NULL = in transit)
- reporting.purchase_orders: po_id, supplier_id, supplier_name, site_id, sku, qty, expected_date, received_date (NULL = not yet received)
- reporting.customers: customer_id, name, segment, region, otif_target (target on-time rate, 0-1)
- reporting.order_delivery: one row per delivered or overdue order (not cancelled): order_id, customer_id, site_id, promised_date, despatched_on, delivered_on, carrier_id, on_time (boolean), late_cause ('supplier', 'carrier', 'internal', or NULL when on time; the LIKELY cause)

Data covers the last 62 days of orders and the next 14 days of promised dates.
