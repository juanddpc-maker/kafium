-- 0005 · Catalog, simple version: categories and products (docs/DATABASE.md §4.4)
--
-- Variants, modifiers, branch overrides, media and seasons come later; these
-- two tables already carry tenant_id, composite FKs, versions and archiving so
-- they can grow without breaking. Money is integer minor units (centavos).

-- Migrations add catalog rows to the forced-RLS permission catalog.
CREATE POLICY migration_owner ON kafium.permissions
  FOR ALL TO kafium_owner USING (true) WITH CHECK (true);
INSERT INTO kafium.permissions (code, scope, is_sensitive, description) VALUES
  ('catalog.read',  'TENANT', false, 'See categories and products in the staff area'),
  ('catalog.write', 'TENANT', false, 'Create, edit and archive categories and products');

CREATE TABLE kafium.categories (
  id             uuid NOT NULL DEFAULT gen_random_uuid() PRIMARY KEY,
  tenant_id      uuid NOT NULL REFERENCES kafium.tenants (id),
  name_i18n      jsonb NOT NULL
                 CHECK (jsonb_typeof(name_i18n) = 'object'
                        AND COALESCE(length(btrim(name_i18n ->> 'es-MX')), 0) BETWEEN 1 AND 80),
  display_order  integer NOT NULL DEFAULT 0,
  is_active      boolean NOT NULL DEFAULT true,
  version        integer NOT NULL DEFAULT 1,
  created_at     timestamptz NOT NULL DEFAULT now(),
  updated_at     timestamptz NOT NULL DEFAULT now(),
  created_by     uuid,
  updated_by     uuid,
  archived_at    timestamptz,
  UNIQUE (tenant_id, id)
);
CREATE INDEX categories_tenant_order_idx ON kafium.categories (tenant_id, display_order);
CREATE TRIGGER set_updated_at BEFORE UPDATE ON kafium.categories
  FOR EACH ROW EXECUTE FUNCTION kafium_private.set_updated_at();
SELECT kafium_private.apply_tenant_rls('kafium.categories');
CREATE POLICY public_read ON kafium.categories
  FOR SELECT TO kafium_app
  USING (kafium_private.current_scope() = 'public'
         AND tenant_id = kafium_private.current_tenant_id()
         AND is_active AND archived_at IS NULL);
GRANT SELECT, INSERT, UPDATE ON kafium.categories TO kafium_app;

CREATE TABLE kafium.products (
  id                   uuid NOT NULL DEFAULT gen_random_uuid() PRIMARY KEY,
  tenant_id            uuid NOT NULL REFERENCES kafium.tenants (id),
  category_id          uuid NOT NULL,
  sku                  text CHECK (sku IS NULL OR sku ~ '^[A-Za-z0-9._-]{1,40}$'),
  name_i18n            jsonb NOT NULL
                       CHECK (jsonb_typeof(name_i18n) = 'object'
                              AND COALESCE(length(btrim(name_i18n ->> 'es-MX')), 0) BETWEEN 1 AND 120),
  description_i18n     jsonb NOT NULL DEFAULT '{}'::jsonb
                       CHECK (jsonb_typeof(description_i18n) = 'object'),
  base_price_minor     bigint NOT NULL CHECK (base_price_minor BETWEEN 0 AND 100000000),
  is_active            boolean NOT NULL DEFAULT true,
  is_loyalty_eligible  boolean NOT NULL DEFAULT false,
  display_order        integer NOT NULL DEFAULT 0,
  version              integer NOT NULL DEFAULT 1,
  created_at           timestamptz NOT NULL DEFAULT now(),
  updated_at           timestamptz NOT NULL DEFAULT now(),
  created_by           uuid,
  updated_by           uuid,
  archived_at          timestamptz,
  UNIQUE (tenant_id, id),
  FOREIGN KEY (tenant_id, category_id) REFERENCES kafium.categories (tenant_id, id)
);
CREATE UNIQUE INDEX products_tenant_sku_uq ON kafium.products (tenant_id, sku)
  WHERE sku IS NOT NULL AND archived_at IS NULL;
CREATE INDEX products_tenant_category_idx ON kafium.products (tenant_id, category_id);
CREATE TRIGGER set_updated_at BEFORE UPDATE ON kafium.products
  FOR EACH ROW EXECUTE FUNCTION kafium_private.set_updated_at();
SELECT kafium_private.apply_tenant_rls('kafium.products');
CREATE POLICY public_read ON kafium.products
  FOR SELECT TO kafium_app
  USING (kafium_private.current_scope() = 'public'
         AND tenant_id = kafium_private.current_tenant_id()
         AND is_active AND archived_at IS NULL);
GRANT SELECT, INSERT, UPDATE ON kafium.products TO kafium_app;
