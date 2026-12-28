-- Synthetic Meridian "ERP". Base tables live in schema `erp`; the agent only ever sees the views
-- in schema `reporting` (allow-list). Re-runnable: drops and recreates both schemas.
DROP SCHEMA IF EXISTS reporting CASCADE;
DROP SCHEMA IF EXISTS erp CASCADE;
CREATE SCHEMA erp;
CREATE SCHEMA reporting;

CREATE TABLE erp.sites (
    site_id   text PRIMARY KEY,            -- 'LDS', 'DAV', 'BRS'
    name      text NOT NULL
);
CREATE TABLE erp.customers (
    customer_id  text PRIMARY KEY,         -- 'C0001'
    name         text NOT NULL,
    segment      text NOT NULL CHECK (segment IN ('key_account', 'trade', 'retail')),
    region       text NOT NULL,
    otif_target  numeric(4, 3) NOT NULL    -- contractual on-time target, e.g. 0.950
);
CREATE TABLE erp.carriers (
    carrier_id  text PRIMARY KEY,
    name        text NOT NULL
);
CREATE TABLE erp.suppliers (
    supplier_id  text PRIMARY KEY,
    name         text NOT NULL
);
CREATE TABLE erp.products (
    sku          text PRIMARY KEY,
    description  text NOT NULL,
    supplier_id  text NOT NULL REFERENCES erp.suppliers,
    unit_price   numeric(10, 2) NOT NULL
);
CREATE TABLE erp.purchase_orders (
    po_id          text PRIMARY KEY,       -- 'PO-200001'
    supplier_id    text NOT NULL REFERENCES erp.suppliers,
    site_id        text NOT NULL REFERENCES erp.sites,
    sku            text NOT NULL REFERENCES erp.products,
    qty            integer NOT NULL,
    expected_date  date NOT NULL,          -- what the supplier promised (often "fiction", per Tom)
    received_date  date,                   -- NULL = not yet received
    received_qty   integer,                -- what the warehouse booked in; AP matches invoices to it
    raised_by      text NOT NULL           -- the buyer; may not approve the invoice (AP)
);
CREATE TABLE erp.orders (
    order_id       text PRIMARY KEY,       -- 'SO-100001'
    customer_id    text NOT NULL REFERENCES erp.customers,
    site_id        text NOT NULL REFERENCES erp.sites,
    order_date     date NOT NULL,
    promised_date  date NOT NULL,
    status         text NOT NULL CHECK (status IN ('open', 'picking', 'despatched', 'delivered', 'cancelled'))
);
CREATE TABLE erp.order_lines (
    order_id   text NOT NULL REFERENCES erp.orders,
    line_no    integer NOT NULL,
    sku        text NOT NULL REFERENCES erp.products,
    qty        integer NOT NULL,
    po_id      text REFERENCES erp.purchase_orders,  -- set when the line waits on inbound stock
    PRIMARY KEY (order_id, line_no)
);
CREATE TABLE erp.shipments (
    shipment_id   text PRIMARY KEY,        -- 'SH-300001'
    order_id      text NOT NULL REFERENCES erp.orders,
    carrier_id    text NOT NULL REFERENCES erp.carriers,
    despatched_on date NOT NULL,
    delivered_on  date                     -- NULL = in transit
);
CREATE TABLE erp.stock (
    site_id  text NOT NULL REFERENCES erp.sites,
    sku      text NOT NULL REFERENCES erp.products,
    spare    integer NOT NULL CHECK (spare >= 0),  -- on the shelf and not promised to any order
    PRIMARY KEY (site_id, sku)
);
CREATE INDEX ON erp.orders (site_id, promised_date);
CREATE INDEX ON erp.order_lines (po_id);
CREATE INDEX ON erp.shipments (order_id);

-- ---- reporting views: the only objects the agent's role can read -----------------------------
CREATE VIEW reporting.orders AS
SELECT o.order_id, o.customer_id, c.name AS customer_name, c.segment, o.site_id, o.order_date,
       o.promised_date, o.status,
       (SELECT sum(l.qty * p.unit_price) FROM erp.order_lines l JOIN erp.products p USING (sku)
         WHERE l.order_id = o.order_id) AS value_gbp
FROM erp.orders o JOIN erp.customers c USING (customer_id);

CREATE VIEW reporting.order_lines AS
SELECT l.order_id, l.line_no, l.sku, p.description, l.qty, l.po_id
FROM erp.order_lines l JOIN erp.products p USING (sku);

CREATE VIEW reporting.shipments AS
SELECT s.shipment_id, s.order_id, s.carrier_id, ca.name AS carrier_name, s.despatched_on, s.delivered_on
FROM erp.shipments s JOIN erp.carriers ca USING (carrier_id);

CREATE VIEW reporting.purchase_orders AS
SELECT po.po_id, po.supplier_id, su.name AS supplier_name, po.site_id, po.sku, po.qty,
       po.expected_date, po.received_date
FROM erp.purchase_orders po JOIN erp.suppliers su USING (supplier_id);

CREATE VIEW reporting.stock AS
SELECT site_id, sku, spare FROM erp.stock;

CREATE VIEW reporting.customers AS
SELECT customer_id, name, segment, region, otif_target FROM erp.customers;

-- One row per delivered or overdue order, with on-time flag and the likely cause.
-- Cause rules (documented for Tom): supplier = a line waited on a PO received after the despatch
-- deadline; carrier = despatched on time but delivered after the promised date; internal = anything else.
CREATE VIEW reporting.order_delivery AS
WITH s AS (
    SELECT order_id, min(despatched_on) AS despatched_on, max(delivered_on) AS delivered_on,
           min(carrier_id) AS carrier_id
    FROM erp.shipments GROUP BY order_id
), late_po AS (
    SELECT l.order_id, max(po.received_date) AS po_received, max(po.expected_date) AS po_expected
    FROM erp.order_lines l JOIN erp.purchase_orders po USING (po_id) GROUP BY l.order_id
)
SELECT o.order_id, o.customer_id, o.site_id, o.promised_date, s.despatched_on, s.delivered_on,
       s.carrier_id,
       (s.delivered_on IS NOT NULL AND s.delivered_on <= o.promised_date) AS on_time,
       CASE
         WHEN s.delivered_on IS NOT NULL AND s.delivered_on <= o.promised_date THEN NULL
         WHEN lp.order_id IS NOT NULL AND coalesce(lp.po_received, CURRENT_DATE) >= o.promised_date - 1 THEN 'supplier'
         WHEN s.despatched_on IS NOT NULL AND s.despatched_on <= o.promised_date - 1 THEN 'carrier'
         ELSE 'internal'
       END AS late_cause
FROM erp.orders o
LEFT JOIN s USING (order_id)
LEFT JOIN late_po lp USING (order_id)
WHERE o.status <> 'cancelled'
  AND (s.delivered_on IS NOT NULL OR o.promised_date < CURRENT_DATE);
