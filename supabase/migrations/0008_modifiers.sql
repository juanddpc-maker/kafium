-- 0008 · Sizes and extras (modifier groups), simple version (docs/DATABASE.md §4.4)
--
-- A group ("Tamaño", "Leche", "Extras") has options with a price delta.
-- Products opt into groups. Order lines snapshot each chosen option's name
-- and price. Variants with their own SKU/recipe come later.

CREATE TABLE kafium.modifier_groups (
  id             uuid NOT NULL DEFAULT gen_random_uuid() PRIMARY KEY,
  tenant_id      uuid NOT NULL REFERENCES kafium.tenants (id),
  name_i18n      jsonb NOT NULL
                 CHECK (jsonb_typeof(name_i18n) = 'object'
                        AND COALESCE(length(btrim(name_i18n ->> 'es-MX')), 0) BETWEEN 1 AND 60),
  selection      text NOT NULL DEFAULT 'SINGLE' CHECK (selection IN ('SINGLE', 'MULTIPLE')),
  is_required    boolean NOT NULL DEFAULT false,
  max_select     integer NOT NULL DEFAULT 1 CHECK (max_select BETWEEN 1 AND 20),
  display_order  integer NOT NULL DEFAULT 0,
  version        integer NOT NULL DEFAULT 1,
  created_at     timestamptz NOT NULL DEFAULT now(),
  updated_at     timestamptz NOT NULL DEFAULT now(),
  archived_at    timestamptz,
  UNIQUE (tenant_id, id),
  CHECK (selection = 'MULTIPLE' OR max_select = 1)
);
CREATE TRIGGER set_updated_at BEFORE UPDATE ON kafium.modifier_groups
  FOR EACH ROW EXECUTE FUNCTION kafium_private.set_updated_at();
SELECT kafium_private.apply_tenant_rls('kafium.modifier_groups');
CREATE POLICY public_read ON kafium.modifier_groups
  FOR SELECT TO kafium_app
  USING (kafium_private.current_scope() = 'public'
         AND tenant_id = kafium_private.current_tenant_id() AND archived_at IS NULL);
GRANT SELECT, INSERT, UPDATE ON kafium.modifier_groups TO kafium_app;

CREATE TABLE kafium.modifier_options (
  id                 uuid NOT NULL DEFAULT gen_random_uuid() PRIMARY KEY,
  tenant_id          uuid NOT NULL REFERENCES kafium.tenants (id),
  group_id           uuid NOT NULL,
  name_i18n          jsonb NOT NULL
                     CHECK (jsonb_typeof(name_i18n) = 'object'
                            AND COALESCE(length(btrim(name_i18n ->> 'es-MX')), 0) BETWEEN 1 AND 60),
  price_delta_minor  bigint NOT NULL DEFAULT 0 CHECK (price_delta_minor BETWEEN 0 AND 10000000),
  is_default         boolean NOT NULL DEFAULT false,
  is_active          boolean NOT NULL DEFAULT true,
  display_order      integer NOT NULL DEFAULT 0,
  version            integer NOT NULL DEFAULT 1,
  created_at         timestamptz NOT NULL DEFAULT now(),
  updated_at         timestamptz NOT NULL DEFAULT now(),
  archived_at        timestamptz,
  UNIQUE (tenant_id, id),
  FOREIGN KEY (tenant_id, group_id) REFERENCES kafium.modifier_groups (tenant_id, id)
);
CREATE INDEX modifier_options_group_idx ON kafium.modifier_options (tenant_id, group_id);
CREATE TRIGGER set_updated_at BEFORE UPDATE ON kafium.modifier_options
  FOR EACH ROW EXECUTE FUNCTION kafium_private.set_updated_at();
SELECT kafium_private.apply_tenant_rls('kafium.modifier_options');
CREATE POLICY public_read ON kafium.modifier_options
  FOR SELECT TO kafium_app
  USING (kafium_private.current_scope() = 'public'
         AND tenant_id = kafium_private.current_tenant_id()
         AND is_active AND archived_at IS NULL);
GRANT SELECT, INSERT, UPDATE ON kafium.modifier_options TO kafium_app;

CREATE TABLE kafium.product_modifier_groups (
  id             uuid NOT NULL DEFAULT gen_random_uuid() PRIMARY KEY,
  tenant_id      uuid NOT NULL REFERENCES kafium.tenants (id),
  product_id     uuid NOT NULL,
  group_id       uuid NOT NULL,
  display_order  integer NOT NULL DEFAULT 0,
  UNIQUE (tenant_id, id),
  UNIQUE (tenant_id, product_id, group_id),
  FOREIGN KEY (tenant_id, product_id) REFERENCES kafium.products (tenant_id, id),
  FOREIGN KEY (tenant_id, group_id) REFERENCES kafium.modifier_groups (tenant_id, id)
);
SELECT kafium_private.apply_tenant_rls('kafium.product_modifier_groups');
CREATE POLICY public_read ON kafium.product_modifier_groups
  FOR SELECT TO kafium_app
  USING (kafium_private.current_scope() = 'public'
         AND tenant_id = kafium_private.current_tenant_id());
-- Links are replaced as a set (delete + insert) when a product's groups change.
GRANT SELECT, INSERT, DELETE ON kafium.product_modifier_groups TO kafium_app;

-- Order lines: unit price = base + chosen options; options snapshotted.
ALTER TABLE kafium.order_items
  ADD COLUMN modifiers_total_minor bigint NOT NULL DEFAULT 0 CHECK (modifiers_total_minor >= 0),
  DROP CONSTRAINT order_items_check,
  ADD CONSTRAINT order_items_line_total_check
    CHECK (line_total_minor = (unit_price_minor + modifiers_total_minor) * quantity);

CREATE TABLE kafium.order_item_modifiers (
  id                    uuid NOT NULL DEFAULT gen_random_uuid() PRIMARY KEY,
  tenant_id             uuid NOT NULL REFERENCES kafium.tenants (id),
  order_item_id         uuid NOT NULL,
  option_id             uuid NOT NULL,
  group_name_snapshot   jsonb NOT NULL CHECK (jsonb_typeof(group_name_snapshot) = 'object'),
  option_name_snapshot  jsonb NOT NULL CHECK (jsonb_typeof(option_name_snapshot) = 'object'),
  price_delta_minor     bigint NOT NULL CHECK (price_delta_minor >= 0),
  -- Order the options were chosen in (group order, then option order).
  position              smallint NOT NULL DEFAULT 0 CHECK (position >= 0),
  created_at            timestamptz NOT NULL DEFAULT now(),
  UNIQUE (tenant_id, id),
  UNIQUE (tenant_id, order_item_id, option_id),
  FOREIGN KEY (tenant_id, order_item_id) REFERENCES kafium.order_items (tenant_id, id),
  FOREIGN KEY (tenant_id, option_id) REFERENCES kafium.modifier_options (tenant_id, id)
);
CREATE INDEX order_item_modifiers_item_idx ON kafium.order_item_modifiers (tenant_id, order_item_id);
CREATE TRIGGER append_only BEFORE UPDATE OR DELETE ON kafium.order_item_modifiers
  FOR EACH ROW EXECUTE FUNCTION kafium_private.forbid_mutation();
SELECT kafium_private.apply_tenant_rls('kafium.order_item_modifiers');
GRANT SELECT, INSERT ON kafium.order_item_modifiers TO kafium_app;
