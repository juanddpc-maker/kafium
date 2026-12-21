-- 0013 · Sizes with their own price per product (docs/DATABASE.md, A-10)
--
-- A product can be sold in variants ("12 oz", "16 oz"), each with its own
-- absolute price. A product without variants is sold as itself at
-- base_price_minor. Variants are edited as a set per product: removed ones
-- are archived (past order lines still point at them), never deleted.
-- Shared modifier groups (milk, syrups, extras) keep their price delta.

CREATE TABLE kafium.product_variants (
  id             uuid NOT NULL DEFAULT gen_random_uuid() PRIMARY KEY,
  tenant_id      uuid NOT NULL REFERENCES kafium.tenants (id),
  product_id     uuid NOT NULL,
  name_i18n      jsonb NOT NULL
                 CHECK (jsonb_typeof(name_i18n) = 'object'
                        AND COALESCE(length(btrim(name_i18n ->> 'es-MX')), 0) BETWEEN 1 AND 40),
  price_minor    bigint NOT NULL CHECK (price_minor BETWEEN 0 AND 100000000),
  is_default     boolean NOT NULL DEFAULT false,
  display_order  integer NOT NULL DEFAULT 0,
  version        integer NOT NULL DEFAULT 1,
  created_at     timestamptz NOT NULL DEFAULT now(),
  updated_at     timestamptz NOT NULL DEFAULT now(),
  archived_at    timestamptz,
  UNIQUE (tenant_id, id),
  FOREIGN KEY (tenant_id, product_id) REFERENCES kafium.products (tenant_id, id)
);
-- At most one default size per product.
CREATE UNIQUE INDEX product_variants_one_default
  ON kafium.product_variants (tenant_id, product_id) WHERE is_default AND archived_at IS NULL;
CREATE INDEX product_variants_product_idx
  ON kafium.product_variants (tenant_id, product_id) WHERE archived_at IS NULL;
CREATE TRIGGER set_updated_at BEFORE UPDATE ON kafium.product_variants
  FOR EACH ROW EXECUTE FUNCTION kafium_private.set_updated_at();
SELECT kafium_private.apply_tenant_rls('kafium.product_variants');
CREATE POLICY public_read ON kafium.product_variants
  FOR SELECT TO kafium_app
  USING (kafium_private.current_scope() = 'public'
         AND tenant_id = kafium_private.current_tenant_id() AND archived_at IS NULL);
GRANT SELECT, INSERT, UPDATE ON kafium.product_variants TO kafium_app;

-- Order lines remember the size sold, by id and by name at the time of sale.
ALTER TABLE kafium.order_items
  ADD COLUMN variant_id uuid,
  ADD COLUMN variant_name_snapshot jsonb
             CHECK (variant_name_snapshot IS NULL OR jsonb_typeof(variant_name_snapshot) = 'object'),
  ADD FOREIGN KEY (tenant_id, variant_id) REFERENCES kafium.product_variants (tenant_id, id),
  ADD CHECK ((variant_id IS NULL) = (variant_name_snapshot IS NULL));
