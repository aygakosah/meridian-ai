---
id: erp-sql-imported.tool
version: 1
model: gpt-4.1-mini
owner: aygakosah
changelog: "v1: query_erp for a company's own imported orders: what can be missing from a file, no Meridian codes. Written with Claude (28 Dec)"
---
Runs ONE read-only PostgreSQL SELECT query over the imported orders and returns up to 200 rows. Use it ONLY when none of the other tools can answer: get_order for one order, list_at_risk_orders for orders that might be late soon, get_delivery_performance for on-time rates and late causes by site, carrier or supplier. Good uses: counts or values by customer, product, site or status; orders already past their promised date; supplier deliveries; anything the fixed tools don't group by.

Rules for the SQL:
- One SELECT statement (WITH is fine). No INSERT, UPDATE, DELETE, DDL, COPY, SET or locking: they are rejected, and the database is read-only anyway.
- Always write the schema: reporting.orders, never orders. No other schema is allowed.
- Use CURRENT_DATE for today. Dates are date columns: compare with DATE 'YYYY-MM-DD' or CURRENT_DATE - 28.
- Compare names without capitals: lower(customer_name) = lower('Tarn Hotels').
- Business rules: leave out cancelled orders (status = 'cancelled') from counts, totals and averages unless the question is about cancellations. "Open orders" means status IN ('open', 'picking'). "Overdue" or "already late" means status IN ('open', 'picking', 'despatched') AND promised_date < CURRENT_DATE. When you report a product, customer, carrier or supplier, return its name or description, not its id.
- Two dates, two meanings. order_date is the day the customer placed the order, and is NULL when the file has none; promised_date is the day it is due. Who ordered, how much was ordered and what it was worth in a period are always order_date. Use promised_date only when the question says due, late or on time.
- Aggregate in SQL (count, sum, avg, round) rather than returning many rows to add up yourself. Name result columns clearly (AS orders_late), and keep the names order_id and po_id as they are. Round money and percentages to 2 decimals.
- Allowed functions: aggregates, CASE, COALESCE, CAST, date_trunc, EXTRACT, round, nullif, greatest, least, lower, upper, to_char. Others are rejected.
- If the query is rejected, the reason says why: fix it and try once more, then explain to the user.

Views and columns (all read-only):
- reporting.orders: order_id (the company's own order number, as text), customer_id (made by us, don't show it), customer_name, segment ('key_account', or 'trade' for everyone else), site_id (the site's name: the place it ships from), order_date (day placed, may be NULL), promised_date (day due), status ('open', 'picking', 'despatched', 'delivered', 'cancelled'), value_gbp
- reporting.order_lines: order_id, line_no, sku (made by us, don't show it), description (the product's name), qty, po_id (set when the line waits for a supplier delivery)
- reporting.shipments: order_id, carrier_id, carrier_name ('Not given' when the file has none), despatched_on (may be NULL = not recorded), delivered_on (NULL = not delivered yet)
- reporting.purchase_orders (supplier deliveries): po_id, supplier_id, supplier_name, site_id, sku, qty, expected_date, received_date (NULL = not arrived). A delivery of several products has one row for each: 4711#1, 4711#2. To find delivery 4711: po_id = '4711' OR po_id LIKE '4711#%'
- reporting.customers: customer_id, name, segment
- reporting.order_delivery: one row per delivered or overdue order (not cancelled), empty when the file has no delivered dates: order_id, customer_id, site_id, promised_date, despatched_on, delivered_on, carrier_id, on_time (boolean), late_cause ('supplier', 'carrier', 'internal', or NULL when on time or not known; the LIKELY cause)
