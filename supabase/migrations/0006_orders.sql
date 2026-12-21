-- 0006 · Orders, simple version (Entrega 2, ADR-017; docs/DATABASE.md §4.6)
--
-- A POS sale is placed and paid in one step (cash or card, payment recorded
-- only). The kitchen moves it PENDING -> PREPARING -> READY -> COMPLETED.
-- Orders snapshot product names and prices; payments and the status history
-- are append-only. Modifiers, refunds, cash sessions and receipts come later.

INSERT INTO kafium.permissions (code, scope, is_sensitive, description) VALUES
  ('orders.read', 'TENANT', false, 'See orders and sales of the cafeteria');

-- Short order numbers per branch and business day.
CREATE TABLE kafium.branch_order_counters (
  id             uuid NOT NULL DEFAULT gen_random_uuid() PRIMARY KEY,
  tenant_id      uuid NOT NULL REFERENCES kafium.tenants (id),
  branch_id      uuid NOT NULL,
  business_date  date NOT NULL,
  last_number    integer NOT NULL DEFAULT 0 CHECK (last_number >= 0),
  UNIQUE (tenant_id, id),
  UNIQUE (tenant_id, branch_id, business_date),
  FOREIGN KEY (tenant_id, branch_id) REFERENCES kafium.branches (tenant_id, id)
);
SELECT kafium_private.apply_tenant_rls('kafium.branch_order_counters');
GRANT SELECT, INSERT, UPDATE ON kafium.branch_order_counters TO kafium_app;

CREATE TABLE kafium.orders (
  id                  uuid NOT NULL DEFAULT gen_random_uuid() PRIMARY KEY,
  tenant_id           uuid NOT NULL REFERENCES kafium.tenants (id),
  branch_id           uuid NOT NULL,
  order_number        integer NOT NULL CHECK (order_number > 0),
  business_date       date NOT NULL,
  source              text NOT NULL DEFAULT 'POS' CHECK (source IN ('POS')),
  fulfillment_type    text NOT NULL DEFAULT 'TAKEAWAY'
                      CHECK (fulfillment_type IN ('DINE_IN', 'TAKEAWAY')),
  order_status        text NOT NULL DEFAULT 'PLACED'
                      CHECK (order_status IN ('PLACED', 'COMPLETED', 'CANCELLED')),
  payment_status      text NOT NULL DEFAULT 'PAID' CHECK (payment_status IN ('UNPAID', 'PAID')),
  fulfillment_status  text NOT NULL DEFAULT 'PENDING'
                      CHECK (fulfillment_status IN ('PENDING', 'PREPARING', 'READY', 'COMPLETED', 'CANCELLED')),
  customer_label      text CHECK (customer_label IS NULL OR length(btrim(customer_label)) BETWEEN 1 AND 40),
  notes               text CHECK (notes IS NULL OR length(notes) <= 300),
  created_by_user_id  uuid NOT NULL,
  currency            text NOT NULL CHECK (currency ~ '^[A-Z]{3}$'),
  prices_include_tax  boolean NOT NULL,
  subtotal_minor      bigint NOT NULL CHECK (subtotal_minor >= 0),
  discount_minor      bigint NOT NULL DEFAULT 0 CHECK (discount_minor >= 0),
  tax_minor           bigint NOT NULL CHECK (tax_minor >= 0),
  total_minor         bigint NOT NULL CHECK (total_minor >= 0),
  idempotency_key     uuid NOT NULL,
  request_hash        text NOT NULL,
  version             integer NOT NULL DEFAULT 1,
  placed_at           timestamptz NOT NULL DEFAULT now(),
  preparing_at        timestamptz,
  ready_at            timestamptz,
  completed_at        timestamptz,
  created_at          timestamptz NOT NULL DEFAULT now(),
  updated_at          timestamptz NOT NULL DEFAULT now(),
  UNIQUE (tenant_id, id),
  UNIQUE (tenant_id, idempotency_key),
  UNIQUE (tenant_id, branch_id, business_date, order_number),
  FOREIGN KEY (tenant_id, branch_id) REFERENCES kafium.branches (tenant_id, id),
  CHECK (total_minor = subtotal_minor - discount_minor)
);
CREATE INDEX orders_tenant_branch_placed_idx ON kafium.orders (tenant_id, branch_id, placed_at DESC);
CREATE INDEX orders_tenant_business_date_idx ON kafium.orders (tenant_id, business_date);
CREATE INDEX orders_open_kitchen_idx ON kafium.orders (tenant_id, branch_id, fulfillment_status)
  WHERE fulfillment_status IN ('PENDING', 'PREPARING', 'READY');
CREATE TRIGGER set_updated_at BEFORE UPDATE ON kafium.orders
  FOR EACH ROW EXECUTE FUNCTION kafium_private.set_updated_at();
SELECT kafium_private.apply_tenant_rls('kafium.orders');
-- No DELETE: orders are never removed; cancelling is a status change.
GRANT SELECT, INSERT, UPDATE ON kafium.orders TO kafium_app;

CREATE TABLE kafium.order_items (
  id                     uuid NOT NULL DEFAULT gen_random_uuid() PRIMARY KEY,
  tenant_id              uuid NOT NULL REFERENCES kafium.tenants (id),
  order_id               uuid NOT NULL,
  product_id             uuid NOT NULL,
  category_id_snapshot   uuid NOT NULL,
  product_name_snapshot  jsonb NOT NULL CHECK (jsonb_typeof(product_name_snapshot) = 'object'),
  sku_snapshot           text,
  quantity               integer NOT NULL CHECK (quantity BETWEEN 1 AND 99),
  unit_price_minor       bigint NOT NULL CHECK (unit_price_minor >= 0),
  line_total_minor       bigint NOT NULL CHECK (line_total_minor >= 0),
  is_loyalty_eligible    boolean NOT NULL,
  line_no                integer NOT NULL CHECK (line_no > 0),
  created_at             timestamptz NOT NULL DEFAULT now(),
  UNIQUE (tenant_id, id),
  UNIQUE (tenant_id, order_id, line_no),
  FOREIGN KEY (tenant_id, order_id) REFERENCES kafium.orders (tenant_id, id),
  FOREIGN KEY (tenant_id, product_id) REFERENCES kafium.products (tenant_id, id),
  CHECK (line_total_minor = unit_price_minor * quantity)
);
CREATE INDEX order_items_tenant_order_idx ON kafium.order_items (tenant_id, order_id)
  INCLUDE (product_id, quantity, line_total_minor);
CREATE INDEX order_items_tenant_product_idx ON kafium.order_items (tenant_id, product_id);
CREATE TRIGGER append_only BEFORE UPDATE OR DELETE ON kafium.order_items
  FOR EACH ROW EXECUTE FUNCTION kafium_private.forbid_mutation();
SELECT kafium_private.apply_tenant_rls('kafium.order_items');
GRANT SELECT, INSERT ON kafium.order_items TO kafium_app;

CREATE TABLE kafium.payments (
  id              uuid NOT NULL DEFAULT gen_random_uuid() PRIMARY KEY,
  tenant_id       uuid NOT NULL REFERENCES kafium.tenants (id),
  order_id        uuid NOT NULL,
  method_code     text NOT NULL CHECK (method_code IN ('CASH', 'CARD')),
  amount_minor    bigint NOT NULL CHECK (amount_minor > 0),
  tendered_minor  bigint CHECK (tendered_minor IS NULL OR tendered_minor >= amount_minor),
  change_minor    bigint NOT NULL DEFAULT 0 CHECK (change_minor >= 0),
  -- Never card numbers: a voucher/authorisation reference only.
  reference       text CHECK (reference IS NULL OR (length(reference) <= 40 AND reference !~ '\d{13,19}')),
  status          text NOT NULL DEFAULT 'CONFIRMED' CHECK (status IN ('CONFIRMED')),
  confirmed_by    uuid NOT NULL,
  created_at      timestamptz NOT NULL DEFAULT now(),
  UNIQUE (tenant_id, id),
  FOREIGN KEY (tenant_id, order_id) REFERENCES kafium.orders (tenant_id, id),
  CHECK (change_minor = COALESCE(tendered_minor, amount_minor) - amount_minor)
);
CREATE INDEX payments_tenant_order_idx ON kafium.payments (tenant_id, order_id);
CREATE TRIGGER append_only BEFORE UPDATE OR DELETE ON kafium.payments
  FOR EACH ROW EXECUTE FUNCTION kafium_private.forbid_mutation();
SELECT kafium_private.apply_tenant_rls('kafium.payments');
GRANT SELECT, INSERT ON kafium.payments TO kafium_app;

CREATE TABLE kafium.order_status_history (
  id              uuid NOT NULL DEFAULT gen_random_uuid() PRIMARY KEY,
  tenant_id       uuid NOT NULL REFERENCES kafium.tenants (id),
  order_id        uuid NOT NULL,
  machine         text NOT NULL CHECK (machine IN ('ORDER', 'PAYMENT', 'FULFILLMENT')),
  from_status     text,
  to_status       text NOT NULL,
  actor_user_id   uuid NOT NULL,
  at              timestamptz NOT NULL DEFAULT now(),
  UNIQUE (tenant_id, id),
  FOREIGN KEY (tenant_id, order_id) REFERENCES kafium.orders (tenant_id, id)
);
CREATE INDEX order_status_history_order_idx ON kafium.order_status_history (tenant_id, order_id, at);
CREATE TRIGGER append_only BEFORE UPDATE OR DELETE ON kafium.order_status_history
  FOR EACH ROW EXECUTE FUNCTION kafium_private.forbid_mutation();
SELECT kafium_private.apply_tenant_rls('kafium.order_status_history');
GRANT SELECT, INSERT ON kafium.order_status_history TO kafium_app;
