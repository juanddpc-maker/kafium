# ADR-013 · Tenant resolver reads `tenants` through an owner-only policy

Date: 2026-12-21 · Status: Accepted (Phase 1)

## Context
`kafium_private.resolve_tenant(slug)` is `SECURITY DEFINER` and owned by `kafium_owner`, so it runs before any request context exists. Because every table uses `FORCE ROW LEVEL SECURITY`, the owner is subject to RLS too, and with no matching policy the function returned nothing.

## Decision
`kafium.tenants` has `owner_resolver_read`: `FOR SELECT TO kafium_owner USING (true)`. No other table gets an owner policy.

## Consequences
The function can resolve slugs and returns only `id, slug, status`. `kafium_owner` is the migration role, never used at runtime; as table owner it could disable RLS anyway, so this grants nothing new. `kafium_app` still sees tenants only through its own policies.
