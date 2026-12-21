-- 0002 · Request context, shared triggers and the RLS helper
--
-- The API sets these transaction-local settings first thing in every
-- transaction (set_config(name, value, true)); see apps/api/app/core/db.py.
--   app.scope        tenant | public | auth | platform | system
--   app.tenant_id    uuid or ''
--   app.actor_id     uuid or ''
--   app.actor_type   TENANT_USER | PLATFORM_USER | DEVICE | CUSTOMER | ANON | SYSTEM
--   app.customer_id  uuid or ''
-- No context means scope 'none' and tenant NULL, so every policy denies.

CREATE FUNCTION kafium_private.current_scope() RETURNS text
LANGUAGE sql STABLE PARALLEL SAFE AS $$
  SELECT COALESCE(NULLIF(current_setting('app.scope', true), ''), 'none')
$$;

CREATE FUNCTION kafium_private.current_tenant_id() RETURNS uuid
LANGUAGE sql STABLE PARALLEL SAFE AS $$
  SELECT NULLIF(current_setting('app.tenant_id', true), '')::uuid
$$;

CREATE FUNCTION kafium_private.current_actor_type() RETURNS text
LANGUAGE sql STABLE PARALLEL SAFE AS $$
  SELECT COALESCE(NULLIF(current_setting('app.actor_type', true), ''), 'ANON')
$$;

CREATE FUNCTION kafium_private.current_customer_id() RETURNS uuid
LANGUAGE sql STABLE PARALLEL SAFE AS $$
  SELECT NULLIF(current_setting('app.customer_id', true), '')::uuid
$$;

GRANT EXECUTE ON FUNCTION
  kafium_private.current_scope(),
  kafium_private.current_tenant_id(),
  kafium_private.current_actor_type(),
  kafium_private.current_customer_id()
TO kafium_app;

-- updated_at maintenance
CREATE FUNCTION kafium_private.set_updated_at() RETURNS trigger
LANGUAGE plpgsql AS $$
BEGIN
  NEW.updated_at := now();
  RETURN NEW;
END
$$;

-- Append-only ledgers: UPDATE and DELETE always fail (corrections are new rows).
CREATE FUNCTION kafium_private.forbid_mutation() RETURNS trigger
LANGUAGE plpgsql AS $$
BEGIN
  RAISE EXCEPTION 'table %.% is append-only', TG_TABLE_SCHEMA, TG_TABLE_NAME
    USING ERRCODE = 'insufficient_privilege';
END
$$;

GRANT EXECUTE ON FUNCTION kafium_private.set_updated_at(), kafium_private.forbid_mutation()
TO kafium_app;

-- Standard tenant isolation for a table with tenant_id. Every tenant table is
-- passed through this in the migration that creates it, so the policy can't be
-- forgotten. Used by migrations only (kafium_app cannot execute it).
CREATE FUNCTION kafium_private.apply_tenant_rls(tbl regclass) RETURNS void
LANGUAGE plpgsql AS $$
BEGIN
  EXECUTE format('ALTER TABLE %s ENABLE ROW LEVEL SECURITY', tbl);
  EXECUTE format('ALTER TABLE %s FORCE ROW LEVEL SECURITY', tbl);
  EXECUTE format(
    'CREATE POLICY tenant_isolation ON %s AS PERMISSIVE FOR ALL TO kafium_app '
    'USING (kafium_private.current_scope() IN (''tenant'', ''system'') '
    '       AND tenant_id = kafium_private.current_tenant_id()) '
    'WITH CHECK (kafium_private.current_scope() IN (''tenant'', ''system'') '
    '       AND tenant_id = kafium_private.current_tenant_id())',
    tbl);
END
$$;
