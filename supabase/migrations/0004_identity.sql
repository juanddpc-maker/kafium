-- 0004 · Kafium Identity, minimal slice (backlog I-1)
--
-- Tenant staff/customer accounts, platform (Kafium Control) accounts, roles and
-- permissions, sessions, refresh tokens and login attempts.
--
-- Scopes (see 0002):
--   auth      login / refresh: identity tables only. Tenant flows carry
--             app.tenant_id; platform flows carry an empty tenant.
--   tenant    an authenticated tenant request (me, logout, business data)
--   platform  an authenticated Kafium Control request
--   system    the dev seeder / jobs, one tenant at a time
-- Platform rows have tenant_id NULL and are never visible to tenant scopes.

-- permissions (global catalog, not tenant-owned) ------------------------------
CREATE TABLE kafium.permissions (
  code          text PRIMARY KEY CHECK (code ~ '^[a-z][a-z0-9_]*(\.[a-z][a-z0-9_]*)+$'),
  scope         text NOT NULL CHECK (scope IN ('PLATFORM', 'TENANT')),
  is_sensitive  boolean NOT NULL DEFAULT false,
  description   text NOT NULL
);
-- Seed rows go in before FORCE RLS (which binds the owner too).
INSERT INTO kafium.permissions (code, scope, is_sensitive, description) VALUES
  ('admin.dashboard.read', 'TENANT',   false, 'Open the cafeteria admin panel'),
  ('pos.access',           'TENANT',   false, 'Use the point of sale'),
  ('kitchen.access',       'TENANT',   false, 'Use the kitchen display'),
  ('staff.manage',         'TENANT',   true,  'Manage staff accounts and roles'),
  ('control.tenants.read', 'PLATFORM', false, 'List cafeterias in Kafium Control'),
  ('control.tenants.write','PLATFORM', true,  'Create or change cafeterias');
ALTER TABLE kafium.permissions ENABLE ROW LEVEL SECURITY;
ALTER TABLE kafium.permissions FORCE ROW LEVEL SECURITY;
-- The catalog holds no tenant data; any authenticated scope may read it.
CREATE POLICY catalog_read ON kafium.permissions
  FOR SELECT TO kafium_app
  USING (kafium_private.current_scope() IN ('tenant', 'platform', 'auth', 'system'));
GRANT SELECT ON kafium.permissions TO kafium_app;

-- tenant_users ------------------------------------------------------------------
CREATE TABLE kafium.tenant_users (
  id                   uuid NOT NULL DEFAULT gen_random_uuid() PRIMARY KEY,
  tenant_id            uuid NOT NULL REFERENCES kafium.tenants (id),
  kind                 text NOT NULL CHECK (kind IN ('STAFF', 'CUSTOMER')),
  username             text NOT NULL CHECK (length(username) BETWEEN 3 AND 64),
  username_normalized  text NOT NULL CHECK (username_normalized ~ '^[a-z0-9._-]{3,64}$'),
  email                text,
  email_normalized     text,
  email_verified_at    timestamptz,
  password_hash        text CHECK (password_hash IS NULL OR password_hash LIKE '$argon2id$%'),
  display_name         text CHECK (display_name IS NULL OR length(display_name) <= 120),
  locale               text CHECK (locale IS NULL OR locale IN ('es-MX', 'en-US')),
  status               text NOT NULL DEFAULT 'ACTIVE'
                       CHECK (status IN ('INVITED', 'ACTIVE', 'LOCKED', 'DISABLED')),
  locked_until         timestamptz,
  password_changed_at  timestamptz,
  last_login_at        timestamptz,
  auth_version         integer NOT NULL DEFAULT 1,
  created_at           timestamptz NOT NULL DEFAULT now(),
  updated_at           timestamptz NOT NULL DEFAULT now(),
  UNIQUE (tenant_id, id),
  UNIQUE (tenant_id, username_normalized)
);
CREATE UNIQUE INDEX tenant_users_email_uq ON kafium.tenant_users (tenant_id, email_normalized)
  WHERE email_normalized IS NOT NULL;
CREATE TRIGGER set_updated_at BEFORE UPDATE ON kafium.tenant_users
  FOR EACH ROW EXECUTE FUNCTION kafium_private.set_updated_at();

SELECT kafium_private.apply_tenant_rls('kafium.tenant_users');
CREATE POLICY auth_access ON kafium.tenant_users
  FOR ALL TO kafium_app
  USING (kafium_private.current_scope() = 'auth'
         AND tenant_id = kafium_private.current_tenant_id())
  WITH CHECK (kafium_private.current_scope() = 'auth'
              AND tenant_id = kafium_private.current_tenant_id());
GRANT SELECT, INSERT, UPDATE ON kafium.tenant_users TO kafium_app;

-- roles -------------------------------------------------------------------------
CREATE TABLE kafium.roles (
  id          uuid NOT NULL DEFAULT gen_random_uuid() PRIMARY KEY,
  tenant_id   uuid NOT NULL REFERENCES kafium.tenants (id),
  key         text NOT NULL CHECK (key ~ '^[a-z][a-z0-9_]{1,40}$'),
  name_i18n   jsonb NOT NULL DEFAULT '{}'::jsonb,
  is_system   boolean NOT NULL DEFAULT false,
  created_at  timestamptz NOT NULL DEFAULT now(),
  updated_at  timestamptz NOT NULL DEFAULT now(),
  UNIQUE (tenant_id, id),
  UNIQUE (tenant_id, key)
);
CREATE TRIGGER set_updated_at BEFORE UPDATE ON kafium.roles
  FOR EACH ROW EXECUTE FUNCTION kafium_private.set_updated_at();
SELECT kafium_private.apply_tenant_rls('kafium.roles');
CREATE POLICY auth_read ON kafium.roles
  FOR SELECT TO kafium_app
  USING (kafium_private.current_scope() = 'auth'
         AND tenant_id = kafium_private.current_tenant_id());
GRANT SELECT, INSERT, UPDATE ON kafium.roles TO kafium_app;

CREATE TABLE kafium.role_permissions (
  tenant_id        uuid NOT NULL,
  role_id          uuid NOT NULL,
  permission_code  text NOT NULL REFERENCES kafium.permissions (code),
  PRIMARY KEY (tenant_id, role_id, permission_code),
  FOREIGN KEY (tenant_id, role_id) REFERENCES kafium.roles (tenant_id, id) ON DELETE CASCADE
);
SELECT kafium_private.apply_tenant_rls('kafium.role_permissions');
CREATE POLICY auth_read ON kafium.role_permissions
  FOR SELECT TO kafium_app
  USING (kafium_private.current_scope() = 'auth'
         AND tenant_id = kafium_private.current_tenant_id());
GRANT SELECT, INSERT, DELETE ON kafium.role_permissions TO kafium_app;

CREATE TABLE kafium.tenant_user_roles (
  tenant_id       uuid NOT NULL,
  tenant_user_id  uuid NOT NULL,
  role_id         uuid NOT NULL,
  created_at      timestamptz NOT NULL DEFAULT now(),
  PRIMARY KEY (tenant_id, tenant_user_id, role_id),
  FOREIGN KEY (tenant_id, tenant_user_id) REFERENCES kafium.tenant_users (tenant_id, id),
  FOREIGN KEY (tenant_id, role_id) REFERENCES kafium.roles (tenant_id, id)
);
SELECT kafium_private.apply_tenant_rls('kafium.tenant_user_roles');
CREATE POLICY auth_read ON kafium.tenant_user_roles
  FOR SELECT TO kafium_app
  USING (kafium_private.current_scope() = 'auth'
         AND tenant_id = kafium_private.current_tenant_id());
GRANT SELECT, INSERT, DELETE ON kafium.tenant_user_roles TO kafium_app;

-- platform_users ------------------------------------------------------------------
-- Kafium Control accounts. Not tenant data: visible only in platform scope and in
-- auth scope with an empty tenant (the Control login), never to a tenant.
CREATE TABLE kafium.platform_users (
  id                   uuid NOT NULL DEFAULT gen_random_uuid() PRIMARY KEY,
  username             text NOT NULL CHECK (length(username) BETWEEN 3 AND 64),
  username_normalized  text NOT NULL UNIQUE CHECK (username_normalized ~ '^[a-z0-9._-]{3,64}$'),
  email_normalized     text UNIQUE,
  password_hash        text NOT NULL CHECK (password_hash LIKE '$argon2id$%'),
  display_name         text CHECK (display_name IS NULL OR length(display_name) <= 120),
  role                 text NOT NULL CHECK (role IN ('SUPER_ADMIN', 'SUPPORT', 'ANALYST')),
  status               text NOT NULL DEFAULT 'ACTIVE'
                       CHECK (status IN ('ACTIVE', 'LOCKED', 'DISABLED')),
  mfa_required         boolean NOT NULL DEFAULT true,
  locked_until         timestamptz,
  last_login_at        timestamptz,
  auth_version         integer NOT NULL DEFAULT 1,
  created_at           timestamptz NOT NULL DEFAULT now(),
  updated_at           timestamptz NOT NULL DEFAULT now()
);
CREATE TRIGGER set_updated_at BEFORE UPDATE ON kafium.platform_users
  FOR EACH ROW EXECUTE FUNCTION kafium_private.set_updated_at();
ALTER TABLE kafium.platform_users ENABLE ROW LEVEL SECURITY;
ALTER TABLE kafium.platform_users FORCE ROW LEVEL SECURITY;
CREATE POLICY platform_access ON kafium.platform_users
  FOR ALL TO kafium_app
  USING (kafium_private.current_scope() = 'platform'
         OR (kafium_private.current_scope() IN ('auth', 'system')
             AND kafium_private.current_tenant_id() IS NULL))
  WITH CHECK (kafium_private.current_scope() = 'platform'
              OR (kafium_private.current_scope() IN ('auth', 'system')
                  AND kafium_private.current_tenant_id() IS NULL));
GRANT SELECT, INSERT, UPDATE ON kafium.platform_users TO kafium_app;

CREATE TABLE kafium.platform_role_permissions (
  role             text NOT NULL CHECK (role IN ('SUPER_ADMIN', 'SUPPORT', 'ANALYST')),
  permission_code  text NOT NULL REFERENCES kafium.permissions (code),
  PRIMARY KEY (role, permission_code)
);
INSERT INTO kafium.platform_role_permissions (role, permission_code) VALUES
  ('SUPER_ADMIN', 'control.tenants.read'),
  ('SUPER_ADMIN', 'control.tenants.write'),
  ('SUPPORT',     'control.tenants.read'),
  ('ANALYST',     'control.tenants.read');
ALTER TABLE kafium.platform_role_permissions ENABLE ROW LEVEL SECURITY;
ALTER TABLE kafium.platform_role_permissions FORCE ROW LEVEL SECURITY;
CREATE POLICY platform_read ON kafium.platform_role_permissions
  FOR SELECT TO kafium_app
  USING (kafium_private.current_scope() = 'platform'
         OR (kafium_private.current_scope() = 'auth'
             AND kafium_private.current_tenant_id() IS NULL));
GRANT SELECT ON kafium.platform_role_permissions TO kafium_app;

-- Shared policy text for the session tables: a tenant row is visible to its own
-- tenant (auth/tenant/system scopes), a platform row (tenant_id NULL) only to the
-- platform flows.
CREATE FUNCTION kafium_private.apply_identity_rls(tbl regclass) RETURNS void
LANGUAGE plpgsql AS $$
BEGIN
  EXECUTE format('ALTER TABLE %s ENABLE ROW LEVEL SECURITY', tbl);
  EXECUTE format('ALTER TABLE %s FORCE ROW LEVEL SECURITY', tbl);
  EXECUTE format(
    'CREATE POLICY tenant_rows ON %s AS PERMISSIVE FOR ALL TO kafium_app '
    'USING (tenant_id IS NOT NULL '
    '       AND kafium_private.current_scope() IN (''auth'', ''tenant'', ''system'') '
    '       AND tenant_id = kafium_private.current_tenant_id()) '
    'WITH CHECK (tenant_id IS NOT NULL '
    '       AND kafium_private.current_scope() IN (''auth'', ''tenant'', ''system'') '
    '       AND tenant_id = kafium_private.current_tenant_id())',
    tbl);
  EXECUTE format(
    'CREATE POLICY platform_rows ON %s AS PERMISSIVE FOR ALL TO kafium_app '
    'USING (tenant_id IS NULL '
    '       AND (kafium_private.current_scope() = ''platform'' '
    '            OR (kafium_private.current_scope() = ''auth'' '
    '                AND kafium_private.current_tenant_id() IS NULL))) '
    'WITH CHECK (tenant_id IS NULL '
    '       AND (kafium_private.current_scope() = ''platform'' '
    '            OR (kafium_private.current_scope() = ''auth'' '
    '                AND kafium_private.current_tenant_id() IS NULL)))',
    tbl);
END
$$;

-- user_sessions -------------------------------------------------------------------
CREATE TABLE kafium.user_sessions (
  id                uuid NOT NULL DEFAULT gen_random_uuid() PRIMARY KEY,
  scope             text NOT NULL CHECK (scope IN ('TENANT', 'PLATFORM')),
  tenant_id         uuid REFERENCES kafium.tenants (id),
  tenant_user_id    uuid,
  platform_user_id  uuid REFERENCES kafium.platform_users (id),
  auth_method       text NOT NULL DEFAULT 'PASSWORD' CHECK (auth_method IN ('PASSWORD', 'PIN')),
  ip                inet,
  user_agent        text CHECK (user_agent IS NULL OR length(user_agent) <= 400),
  mfa_satisfied     boolean NOT NULL DEFAULT false,
  created_at        timestamptz NOT NULL DEFAULT now(),
  last_seen_at      timestamptz NOT NULL DEFAULT now(),
  idle_expires_at   timestamptz NOT NULL,
  expires_at        timestamptz NOT NULL,
  revoked_at        timestamptz,
  revoke_reason     text,
  UNIQUE (tenant_id, id),
  FOREIGN KEY (tenant_id, tenant_user_id) REFERENCES kafium.tenant_users (tenant_id, id),
  CHECK (
    (scope = 'TENANT' AND tenant_id IS NOT NULL AND tenant_user_id IS NOT NULL
       AND platform_user_id IS NULL)
    OR (scope = 'PLATFORM' AND tenant_id IS NULL AND tenant_user_id IS NULL
       AND platform_user_id IS NOT NULL)
  ),
  CHECK (idle_expires_at <= expires_at)
);
CREATE INDEX user_sessions_tenant_user_idx ON kafium.user_sessions (tenant_id, tenant_user_id);
CREATE INDEX user_sessions_platform_user_idx ON kafium.user_sessions (platform_user_id);
SELECT kafium_private.apply_identity_rls('kafium.user_sessions');
GRANT SELECT, INSERT, UPDATE ON kafium.user_sessions TO kafium_app;

-- refresh_tokens ------------------------------------------------------------------
CREATE TABLE kafium.refresh_tokens (
  id              uuid NOT NULL DEFAULT gen_random_uuid() PRIMARY KEY,
  session_id      uuid NOT NULL REFERENCES kafium.user_sessions (id),
  tenant_id       uuid REFERENCES kafium.tenants (id),
  token_hash      bytea NOT NULL UNIQUE CHECK (length(token_hash) = 32),
  created_at      timestamptz NOT NULL DEFAULT now(),
  expires_at      timestamptz NOT NULL,
  used_at         timestamptz,
  replaced_by_id  uuid REFERENCES kafium.refresh_tokens (id),
  UNIQUE (tenant_id, id)
);
CREATE INDEX refresh_tokens_session_idx ON kafium.refresh_tokens (session_id);
SELECT kafium_private.apply_identity_rls('kafium.refresh_tokens');
GRANT SELECT, INSERT, UPDATE ON kafium.refresh_tokens TO kafium_app;

-- login_attempts (append-only) -----------------------------------------------------
CREATE TABLE kafium.login_attempts (
  id               uuid NOT NULL DEFAULT gen_random_uuid() PRIMARY KEY,
  scope            text NOT NULL CHECK (scope IN ('TENANT', 'PLATFORM')),
  tenant_id        uuid REFERENCES kafium.tenants (id),
  identifier_hash  bytea NOT NULL CHECK (length(identifier_hash) = 32),
  ip               inet,
  success          boolean NOT NULL,
  attempted_at     timestamptz NOT NULL DEFAULT now(),
  UNIQUE (tenant_id, id),
  CHECK ((scope = 'TENANT') = (tenant_id IS NOT NULL))
);
CREATE INDEX login_attempts_lookup_idx
  ON kafium.login_attempts (tenant_id, identifier_hash, attempted_at DESC);
CREATE INDEX login_attempts_ip_idx ON kafium.login_attempts (ip, attempted_at DESC);
CREATE TRIGGER append_only BEFORE UPDATE OR DELETE ON kafium.login_attempts
  FOR EACH ROW EXECUTE FUNCTION kafium_private.forbid_mutation();
SELECT kafium_private.apply_identity_rls('kafium.login_attempts');
GRANT SELECT, INSERT ON kafium.login_attempts TO kafium_app;
