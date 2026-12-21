-- 0003 · Tenancy core: tenants, settings, branding, branches
-- Platform-owned rows (tenants) are writable only in platform scope. A tenant
-- can read its own tenant row, settings and branding; public scope (menu) can
-- read only what a customer is allowed to see.

-- tenants ---------------------------------------------------------------------
CREATE TABLE kafium.tenants (
  id                uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  slug              text NOT NULL UNIQUE
                    CHECK (slug ~ '^[a-z0-9](?:[a-z0-9-]{1,38}[a-z0-9])$')
                    CHECK (slug NOT IN ('control', 'api', 'app', 'www', 'admin', 'static',
                                        'media', 'assets', 'status', 'docs', 'mail', 'kafium')),
  legal_name        text NOT NULL CHECK (length(btrim(legal_name)) BETWEEN 1 AND 200),
  commercial_name   text NOT NULL CHECK (length(btrim(commercial_name)) BETWEEN 1 AND 120),
  status            text NOT NULL DEFAULT 'PENDING'
                    CHECK (status IN ('PENDING', 'ACTIVE', 'SUSPENDED', 'ARCHIVED')),
  suspended_reason  text,
  created_at        timestamptz NOT NULL DEFAULT now(),
  updated_at        timestamptz NOT NULL DEFAULT now(),
  created_by        uuid
);
CREATE TRIGGER set_updated_at BEFORE UPDATE ON kafium.tenants
  FOR EACH ROW EXECUTE FUNCTION kafium_private.set_updated_at();

ALTER TABLE kafium.tenants ENABLE ROW LEVEL SECURITY;
ALTER TABLE kafium.tenants FORCE ROW LEVEL SECURITY;

CREATE POLICY platform_all ON kafium.tenants
  FOR ALL TO kafium_app
  USING (kafium_private.current_scope() = 'platform')
  WITH CHECK (kafium_private.current_scope() = 'platform');

CREATE POLICY own_tenant_read ON kafium.tenants
  FOR SELECT TO kafium_app
  USING (kafium_private.current_scope() IN ('tenant', 'public', 'auth', 'system')
         AND id = kafium_private.current_tenant_id());

-- resolve_tenant() runs as the table owner before any context exists. FORCE
-- RLS applies to the owner too, so the owner gets a read-only policy here.
-- kafium_owner is the migration role and never used at runtime.
CREATE POLICY owner_resolver_read ON kafium.tenants
  FOR SELECT TO kafium_owner
  USING (true);

GRANT SELECT, INSERT, UPDATE ON kafium.tenants TO kafium_app;

-- Maps a slug to (id, slug, status) and nothing else. Called by the API's
-- tenant resolver before the RLS context is set.
CREATE FUNCTION kafium_private.resolve_tenant(p_slug text)
RETURNS TABLE (id uuid, slug text, status text)
LANGUAGE sql STABLE SECURITY DEFINER SET search_path = '' AS $$
  SELECT t.id, t.slug, t.status FROM kafium.tenants t WHERE t.slug = lower(p_slug)
$$;
REVOKE ALL ON FUNCTION kafium_private.resolve_tenant(text) FROM PUBLIC;
GRANT EXECUTE ON FUNCTION kafium_private.resolve_tenant(text) TO kafium_app;

-- tenant_settings (1:1) ---------------------------------------------------------
CREATE TABLE kafium.tenant_settings (
  tenant_id           uuid PRIMARY KEY REFERENCES kafium.tenants (id),
  currency            text NOT NULL DEFAULT 'MXN' CHECK (currency ~ '^[A-Z]{3}$'),
  default_locale      text NOT NULL DEFAULT 'es-MX' CHECK (default_locale IN ('es-MX', 'en-US')),
  enabled_locales     text[] NOT NULL DEFAULT ARRAY['es-MX', 'en-US']
                      CHECK (enabled_locales <@ ARRAY['es-MX', 'en-US']
                             AND cardinality(enabled_locales) >= 1),
  time_zone           text NOT NULL DEFAULT 'America/Mexico_City',
  prices_include_tax  boolean NOT NULL DEFAULT true,
  tax_rates           jsonb NOT NULL DEFAULT '{}'::jsonb,
  version             integer NOT NULL DEFAULT 1,
  created_at          timestamptz NOT NULL DEFAULT now(),
  updated_at          timestamptz NOT NULL DEFAULT now(),
  CHECK (default_locale = ANY (enabled_locales))
);
CREATE TRIGGER set_updated_at BEFORE UPDATE ON kafium.tenant_settings
  FOR EACH ROW EXECUTE FUNCTION kafium_private.set_updated_at();

SELECT kafium_private.apply_tenant_rls('kafium.tenant_settings');
CREATE POLICY platform_all ON kafium.tenant_settings
  FOR ALL TO kafium_app
  USING (kafium_private.current_scope() = 'platform')
  WITH CHECK (kafium_private.current_scope() = 'platform');
CREATE POLICY public_read ON kafium.tenant_settings
  FOR SELECT TO kafium_app
  USING (kafium_private.current_scope() = 'public'
         AND tenant_id = kafium_private.current_tenant_id());
GRANT SELECT, INSERT, UPDATE ON kafium.tenant_settings TO kafium_app;

-- tenant_branding (1:1) ---------------------------------------------------------
CREATE TABLE kafium.tenant_branding (
  tenant_id         uuid PRIMARY KEY REFERENCES kafium.tenants (id),
  color_primary     text NOT NULL DEFAULT '#29221D' CHECK (color_primary ~ '^#[0-9A-Fa-f]{6}$'),
  color_secondary   text NOT NULL DEFAULT '#6F4E37' CHECK (color_secondary ~ '^#[0-9A-Fa-f]{6}$'),
  color_accent      text NOT NULL DEFAULT '#C69C6D' CHECK (color_accent ~ '^#[0-9A-Fa-f]{6}$'),
  color_background  text NOT NULL DEFAULT '#F5EFE6' CHECK (color_background ~ '^#[0-9A-Fa-f]{6}$'),
  tagline           jsonb NOT NULL DEFAULT '{}'::jsonb,  -- {"es-MX": "...", "en-US": "..."}
  contact           jsonb NOT NULL DEFAULT '{}'::jsonb,
  social_links      jsonb NOT NULL DEFAULT '{}'::jsonb,
  version           integer NOT NULL DEFAULT 1,
  created_at        timestamptz NOT NULL DEFAULT now(),
  updated_at        timestamptz NOT NULL DEFAULT now()
);
CREATE TRIGGER set_updated_at BEFORE UPDATE ON kafium.tenant_branding
  FOR EACH ROW EXECUTE FUNCTION kafium_private.set_updated_at();

SELECT kafium_private.apply_tenant_rls('kafium.tenant_branding');
CREATE POLICY platform_all ON kafium.tenant_branding
  FOR ALL TO kafium_app
  USING (kafium_private.current_scope() = 'platform')
  WITH CHECK (kafium_private.current_scope() = 'platform');
CREATE POLICY public_read ON kafium.tenant_branding
  FOR SELECT TO kafium_app
  USING (kafium_private.current_scope() = 'public'
         AND tenant_id = kafium_private.current_tenant_id());
GRANT SELECT, INSERT, UPDATE ON kafium.tenant_branding TO kafium_app;

-- branches ----------------------------------------------------------------------
CREATE TABLE kafium.branches (
  id           uuid NOT NULL DEFAULT gen_random_uuid() PRIMARY KEY,
  tenant_id    uuid NOT NULL REFERENCES kafium.tenants (id),
  code         text NOT NULL CHECK (code ~ '^[a-z0-9](?:[a-z0-9-]{0,30}[a-z0-9])?$'),
  name         text NOT NULL CHECK (length(btrim(name)) BETWEEN 1 AND 120),
  time_zone    text NOT NULL DEFAULT 'America/Mexico_City',
  status       text NOT NULL DEFAULT 'ACTIVE' CHECK (status IN ('ACTIVE', 'INACTIVE')),
  address      jsonb NOT NULL DEFAULT '{}'::jsonb,
  phone        text,
  version      integer NOT NULL DEFAULT 1,
  created_at   timestamptz NOT NULL DEFAULT now(),
  updated_at   timestamptz NOT NULL DEFAULT now(),
  created_by   uuid,
  updated_by   uuid,
  archived_at  timestamptz,
  UNIQUE (tenant_id, id)
);
CREATE UNIQUE INDEX branches_tenant_code_uq ON kafium.branches (tenant_id, code)
  WHERE archived_at IS NULL;
CREATE TRIGGER set_updated_at BEFORE UPDATE ON kafium.branches
  FOR EACH ROW EXECUTE FUNCTION kafium_private.set_updated_at();

SELECT kafium_private.apply_tenant_rls('kafium.branches');
CREATE POLICY public_read ON kafium.branches
  FOR SELECT TO kafium_app
  USING (kafium_private.current_scope() = 'public'
         AND tenant_id = kafium_private.current_tenant_id()
         AND status = 'ACTIVE' AND archived_at IS NULL);
GRANT SELECT, INSERT, UPDATE ON kafium.branches TO kafium_app;
