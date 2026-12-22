-- Kafium 0014: corrections to a closed corte de caja. A closed drawer is never
-- edited; a manager adds a correction instead (an amount, + or -, and a reason).
-- Append-only: the corrected difference = difference + sum(corrections).

INSERT INTO kafium.permissions (code, scope, is_sensitive, description) VALUES
  ('cash.correct', 'TENANT', true, 'Add a correction to a closed corte de caja');

CREATE TABLE kafium.cash_corrections (
  id               uuid NOT NULL DEFAULT gen_random_uuid() PRIMARY KEY,
  tenant_id        uuid NOT NULL REFERENCES kafium.tenants (id),
  cash_session_id  uuid NOT NULL,
  amount_minor     bigint NOT NULL CHECK (amount_minor BETWEEN -100000000 AND 100000000),
  reason           text NOT NULL CHECK (char_length(btrim(reason)) BETWEEN 3 AND 300),
  created_by       uuid NOT NULL,
  created_at       timestamptz NOT NULL DEFAULT now(),
  idempotency_key  uuid NOT NULL,
  UNIQUE (tenant_id, id),
  UNIQUE (tenant_id, idempotency_key),
  FOREIGN KEY (tenant_id, cash_session_id) REFERENCES kafium.cash_sessions (tenant_id, id),
  FOREIGN KEY (tenant_id, created_by) REFERENCES kafium.tenant_users (tenant_id, id)
);
CREATE INDEX cash_corrections_session_idx
  ON kafium.cash_corrections (tenant_id, cash_session_id, created_at);
CREATE TRIGGER append_only BEFORE UPDATE OR DELETE ON kafium.cash_corrections
  FOR EACH ROW EXECUTE FUNCTION kafium_private.forbid_mutation();
SELECT kafium_private.apply_tenant_rls('kafium.cash_corrections');
GRANT SELECT, INSERT ON kafium.cash_corrections TO kafium_app;
