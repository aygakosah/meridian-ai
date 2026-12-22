-- Run as the Entra admin after schema.sql, and again after loading the ERP (which recreates the
-- `erp` schema and so drops these grants). `ap_service` is what the AP code runs as: it reads
-- the ERP, and cannot rewrite history or undo a payment.
DO $$ BEGIN
  IF NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'ap_service') THEN
    CREATE ROLE ap_service NOLOGIN;
  END IF;
END $$;
-- Azure's admin is not a superuser: it needs this to test as ap_service (SET ROLE).
GRANT ap_service TO CURRENT_USER;
REVOKE ALL ON SCHEMA ap FROM PUBLIC;
GRANT USAGE ON SCHEMA ap, erp TO ap_service;
GRANT SELECT ON erp.purchase_orders, erp.products, erp.suppliers TO ap_service;
GRANT SELECT, INSERT, UPDATE ON ap.invoices, ap.outbox TO ap_service;
GRANT SELECT, INSERT, DELETE ON ap.billed TO ap_service;   -- a re-check replaces its rows
GRANT SELECT, INSERT ON ap.postings, ap.events TO ap_service;  -- never UPDATE or DELETE
GRANT SELECT ON ap.approvers TO ap_service;                -- who may approve is the admin's job
GRANT USAGE ON ALL SEQUENCES IN SCHEMA ap TO ap_service;
