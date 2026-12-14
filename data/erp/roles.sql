-- Run as the Entra admin after schema.sql. `erp_reader` is a group role: it can read the
-- reporting views and nothing else. Login roles for app identities are added to it later
-- (Week 6 step 2) with pgaadauth_create_principal, plus per-role statement_timeout and read-only.
DO $$ BEGIN
  IF NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'erp_reader') THEN
    CREATE ROLE erp_reader NOLOGIN;
  END IF;
END $$;
REVOKE ALL ON SCHEMA erp FROM PUBLIC;
REVOKE ALL ON ALL TABLES IN SCHEMA erp FROM PUBLIC;
REVOKE CREATE ON SCHEMA public FROM PUBLIC;
GRANT USAGE ON SCHEMA reporting TO erp_reader;
GRANT SELECT ON ALL TABLES IN SCHEMA reporting TO erp_reader;   -- views only live here
-- Note: ALTER ROLE ... SET is NOT inherited from a group role, so read-only mode and the
-- statement timeout are set on each login role when it is created (step 2).
