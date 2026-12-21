-- Kafium 0010: the cafeteria manages its own settings (name, tagline, colours,
-- branches) and staff accounts.

INSERT INTO kafium.permissions (code, scope, is_sensitive, description) VALUES
  ('settings.manage', 'TENANT', true, 'Change cafeteria data, colours and branches');

-- A cafeteria may rename itself (commercial name). Slug, legal name and status stay
-- with Kafium Control: the guard below refuses them outside the platform scope.
CREATE POLICY own_tenant_update ON kafium.tenants
  FOR UPDATE TO kafium_app
  USING (kafium_private.current_scope() = 'tenant' AND id = kafium_private.current_tenant_id())
  WITH CHECK (kafium_private.current_scope() = 'tenant'
              AND id = kafium_private.current_tenant_id());

CREATE FUNCTION kafium_private.guard_tenant_update() RETURNS trigger
LANGUAGE plpgsql AS $$
BEGIN
  IF kafium_private.current_scope() IS DISTINCT FROM 'platform'
     AND (NEW.slug IS DISTINCT FROM OLD.slug
          OR NEW.legal_name IS DISTINCT FROM OLD.legal_name
          OR NEW.status IS DISTINCT FROM OLD.status
          OR NEW.suspended_reason IS DISTINCT FROM OLD.suspended_reason
          OR NEW.created_by IS DISTINCT FROM OLD.created_by) THEN
    RAISE EXCEPTION 'only Kafium Control can change this cafeteria field'
      USING ERRCODE = '42501';
  END IF;
  RETURN NEW;
END
$$;
CREATE TRIGGER guard_tenant_update BEFORE UPDATE ON kafium.tenants
  FOR EACH ROW EXECUTE FUNCTION kafium_private.guard_tenant_update();
