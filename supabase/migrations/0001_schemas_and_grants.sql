-- 0001 · Schemas and baseline privileges
-- Runs as kafium_owner. Roles are created by the environment bootstrap
-- (local: `python -m app.cli.db bootstrap`), never by migrations.
-- Everything lives in `kafium`; nothing in `public`.

CREATE SCHEMA IF NOT EXISTS kafium;          -- business tables
CREATE SCHEMA IF NOT EXISTS kafium_private;  -- helper / security-definer functions

REVOKE ALL ON SCHEMA kafium, kafium_private, kafium_meta FROM PUBLIC;

-- Functions created by kafium_owner are not executable by everyone by default;
-- each one is granted explicitly.
ALTER DEFAULT PRIVILEGES REVOKE EXECUTE ON FUNCTIONS FROM PUBLIC;

GRANT USAGE ON SCHEMA kafium, kafium_private TO kafium_app;

-- The API reads the ledger for /ready and nothing else in kafium_meta.
GRANT USAGE ON SCHEMA kafium_meta TO kafium_app;
GRANT SELECT ON kafium_meta.schema_migrations TO kafium_app;

-- Supabase hygiene: the Data API roles must never see Kafium schemas.
DO $$
BEGIN
  IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'anon') THEN
    EXECUTE 'REVOKE ALL ON SCHEMA kafium, kafium_private, kafium_meta FROM anon';
  END IF;
  IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'authenticated') THEN
    EXECUTE 'REVOKE ALL ON SCHEMA kafium, kafium_private, kafium_meta FROM authenticated';
  END IF;
END
$$;
