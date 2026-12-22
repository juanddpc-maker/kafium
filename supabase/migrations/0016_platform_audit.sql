-- Kafium 0016: Kafium Control audit log. Every change a platform user makes to a
-- cafeteria (create, edit, suspend, reactivate, archive, owner password reset)
-- is one append-only row. Platform scope only; cafeterias never see it.

CREATE TABLE kafium.platform_audit_log (
  id                 uuid NOT NULL DEFAULT gen_random_uuid() PRIMARY KEY,
  actor_platform_id  uuid NOT NULL REFERENCES kafium.platform_users (id),
  tenant_id          uuid REFERENCES kafium.tenants (id),
  action             text NOT NULL CHECK (action ~ '^[a-z]+(\.[a-z_]+)+$'),
  details            jsonb NOT NULL DEFAULT '{}'::jsonb CHECK (jsonb_typeof(details) = 'object'),
  at                 timestamptz NOT NULL DEFAULT now()
);
CREATE INDEX platform_audit_tenant_idx ON kafium.platform_audit_log (tenant_id, at DESC);
CREATE TRIGGER append_only BEFORE UPDATE OR DELETE ON kafium.platform_audit_log
  FOR EACH ROW EXECUTE FUNCTION kafium_private.forbid_mutation();
ALTER TABLE kafium.platform_audit_log ENABLE ROW LEVEL SECURITY;
ALTER TABLE kafium.platform_audit_log FORCE ROW LEVEL SECURITY;
CREATE POLICY platform_read ON kafium.platform_audit_log
  FOR SELECT TO kafium_app USING (kafium_private.current_scope() = 'platform');
CREATE POLICY platform_insert ON kafium.platform_audit_log
  FOR INSERT TO kafium_app WITH CHECK (kafium_private.current_scope() = 'platform');
GRANT SELECT, INSERT ON kafium.platform_audit_log TO kafium_app;
-- Kept for the schema rule "tables with id and tenant_id expose UNIQUE (tenant_id, id)".
ALTER TABLE kafium.platform_audit_log ADD CONSTRAINT platform_audit_tenant_id_uq UNIQUE (tenant_id, id);
