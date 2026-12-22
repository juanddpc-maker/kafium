# Architecture Decision Records

ADR-001 … ADR-010 are listed with their reasons in [ARCHITECTURE.md §1.1](../ARCHITECTURE.md) (approved with the Phase 0 pack, 2026-12-21). Decisions taken while building are recorded here, one file each.

| ADR | Title | Status |
|---|---|---|
| [011](011-rls-tests-in-pytest.md) | RLS isolation tests in pytest (as `kafium_app`) instead of pgTAP | Accepted (Phase 1) |
| [012](012-sync-sqlalchemy.md) | Synchronous SQLAlchemy + psycopg 3 for the API | Accepted (Phase 1) |
| [013](013-tenant-resolver-owner-policy.md) | `resolve_tenant()` reads `tenants` through an owner-only SELECT policy | Accepted (Phase 1) |
| [014](014-local-dev-tool.md) | One cross-platform Python dev tool behind the PowerShell scripts | Accepted (Phase 1) |
| [015](015-backend-frontend-folders.md) | `backend/` and `frontend/` at the repository root | Accepted (owner) |
| [016](016-minimal-identity-slice.md) | Minimal Kafium Identity slice inside Phase 1 | Accepted (owner, Q-8) |
| [017](017-thin-end-to-end-flow.md) | Thin end-to-end flow (3 entregas) before deep phases | Accepted (owner) |
| [018](018-cafeteria-self-service-settings.md) | Cafeterias manage their own settings and staff | Accepted (owner) |
| [019](019-online-orders-pay-at-pickup.md) | Orders from the customer's link, pay at pickup | Accepted (owner) |
