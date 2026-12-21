-- Kafium 0011: corte de caja. A cash session per branch: opened with a float,
-- closed once with the counted cash. Expected cash and the difference are
-- computed by the API from payments and frozen at close.

INSERT INTO kafium.permissions (code, scope, is_sensitive, description) VALUES
  ('cash.manage', 'TENANT', false, 'Open and close the cash drawer (corte de caja)');

CREATE TABLE kafium.cash_sessions (
  id                   uuid NOT NULL DEFAULT gen_random_uuid() PRIMARY KEY,
  tenant_id            uuid NOT NULL REFERENCES kafium.tenants (id),
  branch_id            uuid NOT NULL,
  status               text NOT NULL DEFAULT 'OPEN' CHECK (status IN ('OPEN', 'CLOSED')),
  opened_by            uuid NOT NULL,
  opened_at            timestamptz NOT NULL DEFAULT now(),
  opening_float_minor  bigint NOT NULL CHECK (opening_float_minor >= 0),
  open_key             uuid NOT NULL,
  closed_by            uuid,
  closed_at            timestamptz,
  close_key            uuid,
  counted_minor        bigint CHECK (counted_minor IS NULL OR counted_minor >= 0),
  cash_sales_minor     bigint CHECK (cash_sales_minor IS NULL OR cash_sales_minor >= 0),
  card_sales_minor     bigint CHECK (card_sales_minor IS NULL OR card_sales_minor >= 0),
  orders_count         integer CHECK (orders_count IS NULL OR orders_count >= 0),
  expected_minor       bigint,
  difference_minor     bigint,
  note                 text CHECK (note IS NULL OR char_length(note) <= 300),
  UNIQUE (tenant_id, id),
  UNIQUE (tenant_id, open_key),
  FOREIGN KEY (tenant_id, branch_id) REFERENCES kafium.branches (tenant_id, id),
  CHECK (
    (status = 'OPEN' AND closed_at IS NULL AND counted_minor IS NULL AND close_key IS NULL)
    OR (status = 'CLOSED' AND closed_at IS NOT NULL AND closed_by IS NOT NULL
        AND counted_minor IS NOT NULL AND expected_minor IS NOT NULL
        AND difference_minor = counted_minor - expected_minor
        AND expected_minor = opening_float_minor + cash_sales_minor
        AND close_key IS NOT NULL)
  )
);
-- One open drawer per branch.
CREATE UNIQUE INDEX cash_sessions_one_open_uq ON kafium.cash_sessions (tenant_id, branch_id)
  WHERE status = 'OPEN';
CREATE INDEX cash_sessions_branch_idx ON kafium.cash_sessions (tenant_id, branch_id, opened_at DESC);

-- A closed session is final: the only change ever allowed is OPEN → CLOSED.
CREATE FUNCTION kafium_private.cash_session_close_only() RETURNS trigger
LANGUAGE plpgsql AS $$
BEGIN
  IF TG_OP = 'DELETE' THEN
    RAISE EXCEPTION 'cash sessions are never deleted' USING ERRCODE = '42501';
  END IF;
  IF OLD.status <> 'OPEN' OR NEW.status <> 'CLOSED'
     OR NEW.tenant_id <> OLD.tenant_id OR NEW.branch_id <> OLD.branch_id
     OR NEW.opened_by <> OLD.opened_by OR NEW.opened_at <> OLD.opened_at
     OR NEW.opening_float_minor <> OLD.opening_float_minor OR NEW.open_key <> OLD.open_key THEN
    RAISE EXCEPTION 'a cash session can only be closed once' USING ERRCODE = '42501';
  END IF;
  RETURN NEW;
END
$$;
CREATE TRIGGER close_only BEFORE UPDATE OR DELETE ON kafium.cash_sessions
  FOR EACH ROW EXECUTE FUNCTION kafium_private.cash_session_close_only();

SELECT kafium_private.apply_tenant_rls('kafium.cash_sessions');
GRANT SELECT, INSERT, UPDATE ON kafium.cash_sessions TO kafium_app;

-- Reports read payments by time.
CREATE INDEX payments_tenant_created_idx ON kafium.payments (tenant_id, created_at);
