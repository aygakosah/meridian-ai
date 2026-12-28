-- The `trial` database: a company's own orders, in the same tables as the Meridian ERP, so every
-- query works on both. Applied by data/trial/setup.py after the ERP and late-delivery schemas.
CREATE SCHEMA IF NOT EXISTS trial;

-- A company knows what each line sold for. Meridian's generator has one price per product instead.
ALTER TABLE erp.order_lines ADD COLUMN IF NOT EXISTS value_gbp numeric(12, 2);
CREATE OR REPLACE VIEW reporting.orders AS
SELECT o.order_id, o.customer_id, c.name AS customer_name, c.segment, o.site_id, o.order_date,
       o.promised_date, o.status,
       (SELECT sum(coalesce(l.value_gbp, l.qty * p.unit_price))
          FROM erp.order_lines l JOIN erp.products p USING (sku)
         WHERE l.order_id = o.order_id) AS value_gbp
FROM erp.orders o JOIN erp.customers c USING (customer_id);

-- What a file doesn't say stays empty. Filled in with a guess, it would come back in an answer as a
-- fact ("despatched on 4 January").
ALTER TABLE erp.orders ALTER COLUMN order_date DROP NOT NULL;
ALTER TABLE erp.shipments ALTER COLUMN despatched_on DROP NOT NULL;
CREATE OR REPLACE VIEW reporting.customers AS
SELECT customer_id, name, segment, NULL::text AS region, NULL::numeric(4, 3) AS otif_target
FROM erp.customers;

-- Like the Meridian view, with two differences. No delivered dates in the file: no rows, because
-- every order would look late. A date is missing that the cause depends on: no cause.
CREATE OR REPLACE VIEW reporting.order_delivery AS
WITH s AS (
    SELECT order_id, min(despatched_on) AS despatched_on, max(delivered_on) AS delivered_on,
           min(carrier_id) AS carrier_id
    FROM erp.shipments GROUP BY order_id
), po AS (
    SELECT l.order_id, max(p.received_date) AS arrived, bool_or(p.received_date IS NULL) AS missing
    FROM erp.order_lines l JOIN erp.purchase_orders p USING (po_id) GROUP BY l.order_id
)
SELECT o.order_id, o.customer_id, o.site_id, o.promised_date, s.despatched_on, s.delivered_on,
       s.carrier_id,
       (s.delivered_on IS NOT NULL AND s.delivered_on <= o.promised_date) AS on_time,
       CASE
         WHEN s.delivered_on IS NOT NULL AND s.delivered_on <= o.promised_date THEN NULL
         WHEN po.arrived >= o.promised_date - 1 THEN 'supplier'
         WHEN po.missing AND s.order_id IS NULL THEN 'supplier'  -- still waiting for it
         WHEN po.missing THEN NULL                               -- sent, arrival not recorded
         WHEN s.order_id IS NOT NULL AND s.despatched_on IS NULL THEN NULL
         WHEN s.despatched_on <= o.promised_date - 1 THEN 'carrier'
         ELSE 'internal'
       END AS late_cause
FROM erp.orders o
LEFT JOIN s USING (order_id)
LEFT JOIN po USING (order_id)
WHERE o.status <> 'cancelled'
  AND (s.delivered_on IS NOT NULL OR o.promised_date < CURRENT_DATE)
  AND EXISTS (SELECT 1 FROM erp.shipments WHERE delivered_on IS NOT NULL);

-- Who loaded or deleted what, and when. Counts only, never names from the file.
CREATE TABLE IF NOT EXISTS trial.imports (
    id       bigserial PRIMARY KEY,
    at       timestamptz NOT NULL DEFAULT now(),
    actor    text NOT NULL,                 -- Entra object id
    action   text NOT NULL CHECK (action IN ('orders', 'stock', 'deleted')),
    rows     integer NOT NULL,
    left_out integer NOT NULL DEFAULT 0
);
