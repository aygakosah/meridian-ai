-- Run as the Entra admin after schema.sql, and again after loading the ERP (which recreates the
-- `reporting` schema and so drops these grants). `late_service` reads the same views as the ops
-- agent, and cannot change the ERP or its own history.
DO $$ BEGIN
  IF NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'late_service') THEN
    CREATE ROLE late_service NOLOGIN;
  END IF;
END $$;
GRANT late_service TO CURRENT_USER;
REVOKE ALL ON SCHEMA late FROM PUBLIC;
GRANT USAGE ON SCHEMA late, reporting TO late_service;
GRANT SELECT ON ALL TABLES IN SCHEMA reporting TO late_service;
GRANT SELECT, INSERT, UPDATE ON late.cases TO late_service;
GRANT SELECT, INSERT, UPDATE, DELETE ON late.notes TO late_service;  -- DELETE: a customer can be forgotten
GRANT SELECT, INSERT ON late.events TO late_service;                 -- never UPDATE or DELETE
GRANT USAGE ON ALL SEQUENCES IN SCHEMA late TO late_service;
