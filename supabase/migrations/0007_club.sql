-- 0007 · Customers and Club stamps, simple version (Entrega 3, ADR-017;
-- docs/DATABASE.md §4.7)
--
-- Staff enrol customers at the counter. Each customer has a short code (shown
-- on the card and in its QR, scanned at the POS) and a secret card link
-- (stored as a SHA-256 hash) to see their card on the phone. Stamps live in
-- an append-only ledger; the account balance is updated in the same
-- transaction and can never go below zero (Q-2).

INSERT INTO kafium.permissions (code, scope, is_sensitive, description) VALUES
  ('customers.read',  'TENANT', false, 'See customers and their Club cards'),
  ('customers.write', 'TENANT', false, 'Enrol customers, edit them and issue card links'),
  ('loyalty.adjust',  'TENANT', true,  'Add or remove stamps by hand, change the Club rules');

-- One Club programme per cafeteria.
CREATE TABLE kafium.loyalty_settings (
  id               uuid NOT NULL DEFAULT gen_random_uuid() PRIMARY KEY,
  tenant_id        uuid NOT NULL UNIQUE REFERENCES kafium.tenants (id),
  is_active        boolean NOT NULL DEFAULT true,
  stamps_required  integer NOT NULL DEFAULT 10 CHECK (stamps_required BETWEEN 2 AND 50),
  reward_i18n      jsonb NOT NULL
                   CHECK (jsonb_typeof(reward_i18n) = 'object'
                          AND COALESCE(length(btrim(reward_i18n ->> 'es-MX')), 0) BETWEEN 1 AND 120),
  version          integer NOT NULL DEFAULT 1,
  created_at       timestamptz NOT NULL DEFAULT now(),
  updated_at       timestamptz NOT NULL DEFAULT now(),
  UNIQUE (tenant_id, id)
);
CREATE TRIGGER set_updated_at BEFORE UPDATE ON kafium.loyalty_settings
  FOR EACH ROW EXECUTE FUNCTION kafium_private.set_updated_at();
SELECT kafium_private.apply_tenant_rls('kafium.loyalty_settings');
CREATE POLICY public_read ON kafium.loyalty_settings
  FOR SELECT TO kafium_app
  USING (kafium_private.current_scope() = 'public'
         AND tenant_id = kafium_private.current_tenant_id());
GRANT SELECT, INSERT, UPDATE ON kafium.loyalty_settings TO kafium_app;

CREATE TABLE kafium.customers (
  id                uuid NOT NULL DEFAULT gen_random_uuid() PRIMARY KEY,
  tenant_id         uuid NOT NULL REFERENCES kafium.tenants (id),
  customer_code     text NOT NULL CHECK (customer_code ~ '^[A-HJ-NP-Z2-9]{4}-[A-HJ-NP-Z2-9]{4}$'),
  display_name      text NOT NULL CHECK (length(btrim(display_name)) BETWEEN 1 AND 80),
  phone_e164        text CHECK (phone_e164 IS NULL OR phone_e164 ~ '^\+[1-9][0-9]{7,14}$'),
  email_normalized  text CHECK (email_normalized IS NULL
                                OR (email_normalized = lower(email_normalized)
                                    AND email_normalized ~ '^[^@\s]+@[^@\s]+\.[^@\s]+$'
                                    AND length(email_normalized) <= 254)),
  marketing_opt_in  boolean NOT NULL DEFAULT false,
  card_token_hash   bytea CHECK (card_token_hash IS NULL OR length(card_token_hash) = 32),
  status            text NOT NULL DEFAULT 'ACTIVE' CHECK (status IN ('ACTIVE', 'BLOCKED')),
  version           integer NOT NULL DEFAULT 1,
  created_by        uuid,
  created_at        timestamptz NOT NULL DEFAULT now(),
  updated_at        timestamptz NOT NULL DEFAULT now(),
  UNIQUE (tenant_id, id),
  UNIQUE (tenant_id, customer_code)
);
CREATE UNIQUE INDEX customers_tenant_phone_uq ON kafium.customers (tenant_id, phone_e164)
  WHERE phone_e164 IS NOT NULL;
CREATE UNIQUE INDEX customers_tenant_email_uq ON kafium.customers (tenant_id, email_normalized)
  WHERE email_normalized IS NOT NULL;
CREATE UNIQUE INDEX customers_card_token_uq ON kafium.customers (card_token_hash)
  WHERE card_token_hash IS NOT NULL;
CREATE INDEX customers_tenant_name_idx ON kafium.customers (tenant_id, lower(display_name));
CREATE TRIGGER set_updated_at BEFORE UPDATE ON kafium.customers
  FOR EACH ROW EXECUTE FUNCTION kafium_private.set_updated_at();
SELECT kafium_private.apply_tenant_rls('kafium.customers');
GRANT SELECT, INSERT, UPDATE ON kafium.customers TO kafium_app;

CREATE TABLE kafium.loyalty_accounts (
  id               uuid NOT NULL DEFAULT gen_random_uuid() PRIMARY KEY,
  tenant_id        uuid NOT NULL REFERENCES kafium.tenants (id),
  customer_id      uuid NOT NULL,
  balance_stamps   integer NOT NULL DEFAULT 0 CHECK (balance_stamps >= 0),
  lifetime_stamps  integer NOT NULL DEFAULT 0 CHECK (lifetime_stamps >= 0),
  rewards_redeemed integer NOT NULL DEFAULT 0 CHECK (rewards_redeemed >= 0),
  is_flagged       boolean NOT NULL DEFAULT false,
  version          integer NOT NULL DEFAULT 1,
  updated_at       timestamptz NOT NULL DEFAULT now(),
  UNIQUE (tenant_id, id),
  UNIQUE (tenant_id, customer_id),
  FOREIGN KEY (tenant_id, customer_id) REFERENCES kafium.customers (tenant_id, id)
);
CREATE TRIGGER set_updated_at BEFORE UPDATE ON kafium.loyalty_accounts
  FOR EACH ROW EXECUTE FUNCTION kafium_private.set_updated_at();
SELECT kafium_private.apply_tenant_rls('kafium.loyalty_accounts');
GRANT SELECT, INSERT, UPDATE ON kafium.loyalty_accounts TO kafium_app;

-- Orders may name a Club customer; a sale may use one reward.
ALTER TABLE kafium.orders
  ADD COLUMN customer_id uuid,
  ADD COLUMN loyalty_reward_applied boolean NOT NULL DEFAULT false,
  ADD FOREIGN KEY (tenant_id, customer_id) REFERENCES kafium.customers (tenant_id, id);
CREATE INDEX orders_tenant_customer_idx ON kafium.orders (tenant_id, customer_id, placed_at DESC)
  WHERE customer_id IS NOT NULL;

CREATE TABLE kafium.loyalty_transactions (
  id               uuid NOT NULL DEFAULT gen_random_uuid() PRIMARY KEY,
  tenant_id        uuid NOT NULL REFERENCES kafium.tenants (id),
  account_id       uuid NOT NULL,
  type             text NOT NULL CHECK (type IN ('EARN', 'REDEEM', 'ADJUST')),
  stamps           integer NOT NULL CHECK (stamps <> 0),
  order_id         uuid,
  reason           text CHECK (reason IS NULL OR length(btrim(reason)) BETWEEN 1 AND 200),
  actor_user_id    uuid NOT NULL,
  idempotency_key  uuid NOT NULL,
  created_at       timestamptz NOT NULL DEFAULT now(),
  UNIQUE (tenant_id, id),
  UNIQUE (tenant_id, idempotency_key),
  FOREIGN KEY (tenant_id, account_id) REFERENCES kafium.loyalty_accounts (tenant_id, id),
  FOREIGN KEY (tenant_id, order_id) REFERENCES kafium.orders (tenant_id, id),
  CHECK ((type = 'EARN' AND stamps > 0 AND order_id IS NOT NULL)
      OR (type = 'REDEEM' AND stamps < 0 AND order_id IS NOT NULL)
      OR (type = 'ADJUST' AND reason IS NOT NULL))
);
-- One earn and one redeem per order at most, so a retried sale can't duplicate stamps.
CREATE UNIQUE INDEX loyalty_tx_order_type_uq ON kafium.loyalty_transactions (tenant_id, order_id, type)
  WHERE type IN ('EARN', 'REDEEM');
CREATE INDEX loyalty_tx_account_idx ON kafium.loyalty_transactions (tenant_id, account_id, created_at DESC);
CREATE TRIGGER append_only BEFORE UPDATE OR DELETE ON kafium.loyalty_transactions
  FOR EACH ROW EXECUTE FUNCTION kafium_private.forbid_mutation();
SELECT kafium_private.apply_tenant_rls('kafium.loyalty_transactions');
GRANT SELECT, INSERT ON kafium.loyalty_transactions TO kafium_app;

-- The customer's card page: looked up by the secret link only, before any
-- staff session exists. Same pattern as resolve_tenant (ADR-013): a narrow
-- SECURITY DEFINER function plus owner read policies. It returns the first
-- name, code, balance and the last stamps, nothing else (no phone, email).
CREATE POLICY owner_card_read ON kafium.customers FOR SELECT TO kafium_owner USING (true);
CREATE POLICY owner_card_read ON kafium.loyalty_accounts FOR SELECT TO kafium_owner USING (true);
CREATE POLICY owner_card_read ON kafium.loyalty_transactions FOR SELECT TO kafium_owner USING (true);

CREATE FUNCTION kafium_private.club_card(p_tenant uuid, p_token_hash bytea)
RETURNS jsonb
LANGUAGE sql STABLE SECURITY DEFINER SET search_path = '' AS $$
  SELECT jsonb_build_object(
    'first_name', split_part(btrim(c.display_name), ' ', 1),
    'customer_code', c.customer_code,
    'balance_stamps', a.balance_stamps,
    'rewards_redeemed', a.rewards_redeemed,
    'history', COALESCE((
      SELECT jsonb_agg(jsonb_build_object('type', h.type, 'stamps', h.stamps, 'at', h.created_at))
      FROM (SELECT t.type, t.stamps, t.created_at FROM kafium.loyalty_transactions t
            WHERE t.tenant_id = c.tenant_id AND t.account_id = a.id
            ORDER BY t.created_at DESC LIMIT 10) h), '[]'::jsonb)
  )
  FROM kafium.customers c
  JOIN kafium.loyalty_accounts a ON a.tenant_id = c.tenant_id AND a.customer_id = c.id
  WHERE c.tenant_id = p_tenant AND c.card_token_hash = p_token_hash AND c.status = 'ACTIVE'
$$;
REVOKE ALL ON FUNCTION kafium_private.club_card(uuid, bytea) FROM PUBLIC;
GRANT EXECUTE ON FUNCTION kafium_private.club_card(uuid, bytea) TO kafium_app;
