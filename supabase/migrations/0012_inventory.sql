-- Kafium 0012: basic inventory. Supplies (insumos) per cafeteria and an
-- append-only movement ledger per branch: receipts (entradas), waste (mermas)
-- and physical counts (conteos). Stock = sum of the ledger.

INSERT INTO kafium.permissions (code, scope, is_sensitive, description) VALUES
  ('inventory.read',  'TENANT', false, 'See supplies and stock'),
  ('inventory.write', 'TENANT', false, 'Add supplies, receipts, waste and counts');

CREATE TABLE kafium.supplies (
  id             uuid NOT NULL DEFAULT gen_random_uuid() PRIMARY KEY,
  tenant_id      uuid NOT NULL REFERENCES kafium.tenants (id),
  name           text NOT NULL CHECK (char_length(btrim(name)) BETWEEN 1 AND 80),
  unit           text NOT NULL CHECK (unit IN ('g', 'kg', 'ml', 'l', 'pz')),
  min_stock      numeric(14, 3) NOT NULL DEFAULT 0 CHECK (min_stock >= 0),
  version        integer NOT NULL DEFAULT 1,
  created_at     timestamptz NOT NULL DEFAULT now(),
  updated_at     timestamptz NOT NULL DEFAULT now(),
  archived_at    timestamptz,
  UNIQUE (tenant_id, id)
);
CREATE UNIQUE INDEX supplies_name_uq ON kafium.supplies (tenant_id, lower(name))
  WHERE archived_at IS NULL;
CREATE TRIGGER set_updated_at BEFORE UPDATE ON kafium.supplies
  FOR EACH ROW EXECUTE FUNCTION kafium_private.set_updated_at();
SELECT kafium_private.apply_tenant_rls('kafium.supplies');
GRANT SELECT, INSERT, UPDATE ON kafium.supplies TO kafium_app;

CREATE TABLE kafium.inventory_movements (
  id               uuid NOT NULL DEFAULT gen_random_uuid() PRIMARY KEY,
  tenant_id        uuid NOT NULL REFERENCES kafium.tenants (id),
  branch_id        uuid NOT NULL,
  supply_id        uuid NOT NULL,
  kind             text NOT NULL CHECK (kind IN ('RECEIPT', 'WASTE', 'COUNT')),
  quantity_delta   numeric(14, 3) NOT NULL,
  -- For counts: what was counted (the delta is computed by the API).
  counted_quantity numeric(14, 3) CHECK (counted_quantity IS NULL OR counted_quantity >= 0),
  unit_cost_minor  bigint CHECK (unit_cost_minor IS NULL OR unit_cost_minor >= 0),
  reason           text CHECK (reason IS NULL OR char_length(reason) <= 200),
  created_by       uuid NOT NULL,
  created_at       timestamptz NOT NULL DEFAULT now(),
  idempotency_key  uuid NOT NULL,
  request_hash     text NOT NULL,
  UNIQUE (tenant_id, id),
  UNIQUE (tenant_id, idempotency_key),
  FOREIGN KEY (tenant_id, branch_id) REFERENCES kafium.branches (tenant_id, id),
  FOREIGN KEY (tenant_id, supply_id) REFERENCES kafium.supplies (tenant_id, id),
  CHECK (
    (kind = 'RECEIPT' AND quantity_delta > 0 AND counted_quantity IS NULL)
    OR (kind = 'WASTE' AND quantity_delta < 0 AND counted_quantity IS NULL AND unit_cost_minor IS NULL)
    OR (kind = 'COUNT' AND counted_quantity IS NOT NULL AND unit_cost_minor IS NULL)
  )
);
CREATE INDEX inventory_movements_stock_idx
  ON kafium.inventory_movements (tenant_id, branch_id, supply_id, created_at DESC);
CREATE TRIGGER append_only BEFORE UPDATE OR DELETE ON kafium.inventory_movements
  FOR EACH ROW EXECUTE FUNCTION kafium_private.forbid_mutation();
SELECT kafium_private.apply_tenant_rls('kafium.inventory_movements');
GRANT SELECT, INSERT ON kafium.inventory_movements TO kafium_app;
