-- One-time setup of database `vantagex`, run as the `postgres` admin (npm run db:bootstrap).
-- Idempotent: safe to re-run after adding a member below.

-- Group role that owns all app tables. Logins get it via membership; connections run SET ROLE vantagex_app.
DO $$
BEGIN
  IF NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'vantagex_app') THEN
    CREATE ROLE vantagex_app NOLOGIN;
  END IF;
END $$;

GRANT CONNECT, CREATE, TEMPORARY ON DATABASE vantagex TO vantagex_app;
GRANT USAGE, CREATE ON SCHEMA public TO vantagex_app;

-- Members: IAM database users (created with `gcloud sql users create ... --type=cloud_iam_user|cloud_iam_service_account`).
GRANT vantagex_app TO "cwan@g.harvard.edu";
GRANT vantagex_app TO "diwenjiang@g.harvard.edu";
GRANT vantagex_app TO "chloeyu@fas.harvard.edu";
GRANT vantagex_app TO "ruoqi_xiao@hsph.harvard.edu";
GRANT vantagex_app TO "yixuan_li@g.harvard.edu";
GRANT vantagex_app TO "vantagex-web@vantagex-ac-215.iam";
