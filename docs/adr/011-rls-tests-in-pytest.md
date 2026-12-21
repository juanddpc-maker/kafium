# ADR-011 · RLS isolation tests in pytest instead of pgTAP

Date: 2026-12-21 · Status: Accepted (Phase 1)

## Context
The Phase 0 pack planned pgTAP tests under `supabase/tests/`. pgTAP must be installed inside the Postgres server. The official `postgres:17-alpine` image does not include it, so we would need a custom image locally and the extension on Supabase.

## Decision
Write the database isolation tests in pytest (`apps/api/tests/integration/test_rls_isolation.py`, `test_roles_and_catalog.py`). They connect as the real runtime role `kafium_app` and open transactions with the same `tenant_tx()` helper the API uses, so they test exactly what production runs.

Covered today: no context → 0 rows; tenant A sees only A; reads by B's id return nothing; inserting or moving a row to another tenant fails with an RLS error; tenants can't create or rename tenants; public scope sees only public rows; pooled-connection leakage; `kafium_app` is not superuser/BYPASSRLS/owner and cannot alter RLS; every `kafium.*` table has RLS enabled + forced + a policy; tenant tables have `UNIQUE (tenant_id, id)`.

## Consequences
One test runner and one language for all backend tests; no custom Postgres image. If Supabase-specific behaviour ever needs SQL-level tests, pgTAP can be added for that case only.
