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

-- Who loaded or deleted what, and when. Counts only, never names from the file.
CREATE TABLE IF NOT EXISTS trial.imports (
    id       bigserial PRIMARY KEY,
    at       timestamptz NOT NULL DEFAULT now(),
    actor    text NOT NULL,                 -- Entra object id
    action   text NOT NULL CHECK (action IN ('orders', 'stock', 'deleted')),
    rows     integer NOT NULL,
    left_out integer NOT NULL DEFAULT 0
);
