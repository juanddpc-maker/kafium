-- Kafium 0017: a cafeteria's address (slug) can change from Kafium Control. Each
-- old address is kept here so links, customer cards and printed QR codes that
-- use it keep working: the API answers them with a redirect to the new address.

CREATE TABLE kafium.tenant_slug_aliases (
  slug        text PRIMARY KEY CHECK (slug ~ '^[a-z0-9](?:[a-z0-9-]{1,38}[a-z0-9])$'),
  tenant_id   uuid NOT NULL REFERENCES kafium.tenants (id),
  created_at  timestamptz NOT NULL DEFAULT now()
);
CREATE INDEX tenant_slug_aliases_tenant_idx ON kafium.tenant_slug_aliases (tenant_id);
ALTER TABLE kafium.tenant_slug_aliases ENABLE ROW LEVEL SECURITY;
ALTER TABLE kafium.tenant_slug_aliases FORCE ROW LEVEL SECURITY;
-- Only Kafium Control reads and writes it. A row is deleted only when its
-- cafeteria takes that address back.
CREATE POLICY platform_read ON kafium.tenant_slug_aliases
  FOR SELECT TO kafium_app USING (kafium_private.current_scope() = 'platform');
CREATE POLICY platform_insert ON kafium.tenant_slug_aliases
  FOR INSERT TO kafium_app WITH CHECK (kafium_private.current_scope() = 'platform');
CREATE POLICY platform_delete ON kafium.tenant_slug_aliases
  FOR DELETE TO kafium_app USING (kafium_private.current_scope() = 'platform');
-- Same pattern as resolve_tenant (ADR-013): the resolver runs as the owner.
CREATE POLICY owner_resolver_read ON kafium.tenant_slug_aliases
  FOR SELECT TO kafium_owner USING (true);
GRANT SELECT, INSERT, DELETE ON kafium.tenant_slug_aliases TO kafium_app;

-- Old address -> current address, and nothing else.
CREATE FUNCTION kafium_private.resolve_slug_alias(p_slug text)
RETURNS text
LANGUAGE sql STABLE SECURITY DEFINER SET search_path = '' AS $$
  SELECT t.slug FROM kafium.tenant_slug_aliases a
  JOIN kafium.tenants t ON t.id = a.tenant_id
  WHERE a.slug = lower(p_slug)
$$;
REVOKE ALL ON FUNCTION kafium_private.resolve_slug_alias(text) FROM PUBLIC;
GRANT EXECUTE ON FUNCTION kafium_private.resolve_slug_alias(text) TO kafium_app;
