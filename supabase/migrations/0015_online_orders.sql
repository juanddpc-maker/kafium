-- Kafium 0015: orders from the customer's link (Phase 7 O-1/O-2, simple version).
-- The customer orders from the public menu and pays at the counter: the order is
-- placed UNPAID with no staff author, the kitchen prepares it, the cashier
-- charges it at pickup. The customer follows it with a private tracking link
-- (only the SHA-256 of its token is stored).

ALTER TABLE kafium.tenant_settings
  ADD COLUMN online_ordering_enabled boolean NOT NULL DEFAULT false;

ALTER TABLE kafium.orders DROP CONSTRAINT orders_source_check;
ALTER TABLE kafium.orders
  ADD CONSTRAINT orders_source_check CHECK (source IN ('POS', 'ONLINE')),
  ALTER COLUMN created_by_user_id DROP NOT NULL,
  ADD CONSTRAINT orders_author_check CHECK (source = 'ONLINE' OR created_by_user_id IS NOT NULL),
  ADD COLUMN pickup_at timestamptz,
  ADD COLUMN tracking_token_hash bytea
    CHECK (tracking_token_hash IS NULL OR length(tracking_token_hash) = 32),
  ADD CONSTRAINT orders_online_check CHECK (
    source = 'POS' OR (tracking_token_hash IS NOT NULL AND customer_label IS NOT NULL)
  );
CREATE UNIQUE INDEX orders_tracking_uq ON kafium.orders (tenant_id, tracking_token_hash)
  WHERE tracking_token_hash IS NOT NULL;
CREATE INDEX orders_unpaid_online_idx ON kafium.orders (tenant_id, branch_id, placed_at)
  WHERE source = 'ONLINE' AND payment_status = 'UNPAID' AND order_status = 'PLACED';

-- Steps nobody on staff took (the customer placing an online order) have no actor.
ALTER TABLE kafium.order_status_history ALTER COLUMN actor_user_id DROP NOT NULL;

-- Charging an online order at pickup is a money write: it carries its own key.
ALTER TABLE kafium.payments ADD COLUMN idempotency_key uuid;
CREATE UNIQUE INDEX payments_idempotency_uq ON kafium.payments (tenant_id, idempotency_key)
  WHERE idempotency_key IS NOT NULL;
