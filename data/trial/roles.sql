-- `trial_importer` may replace everything in THIS database. Roles are shared by the whole server,
-- but these grants are not: in the `erp` database it can read and write nothing.
DO $$ BEGIN
  IF NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'trial_importer') THEN
    CREATE ROLE trial_importer NOLOGIN;
  END IF;
END $$;
GRANT trial_importer TO CURRENT_USER;
REVOKE ALL ON SCHEMA trial FROM PUBLIC;
GRANT USAGE ON SCHEMA erp, late, trial TO trial_importer;
GRANT SELECT, INSERT, TRUNCATE ON ALL TABLES IN SCHEMA erp TO trial_importer;
GRANT TRUNCATE ON late.cases, late.notes, late.events TO trial_importer;
GRANT SELECT, INSERT ON trial.imports TO trial_importer;   -- never UPDATE or DELETE
GRANT USAGE ON ALL SEQUENCES IN SCHEMA trial TO trial_importer;
