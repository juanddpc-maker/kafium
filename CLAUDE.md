# CLAUDE.md — Kafium

Kafium ("Beyond the Cup") is a multi-tenant, white-label SaaS for running coffee shops, Mexico first (es-MX, MXN). Authoritative spec: `KAFIUM_MASTER_PROMPT_V2.md`. Design docs: `docs/`. Current phase and test results: `docs/PROJECT_STATUS.md`.

## Non-negotiables

- **No Supabase Auth.** Auth is Kafium Identity (FastAPI + Postgres). Never use `auth.users`, `auth.uid()`, the Supabase Auth SDK, or Supabase sessions/invitations/recovery.
- **Tenant isolation is the top priority.** Every tenant table has `tenant_id NOT NULL`, `UNIQUE (tenant_id, id)`, composite FKs, RLS enabled **and forced**, and a policy. A table without RLS fails CI. Never trust a `tenant_id` from the client; the tenant comes from the resolved host/path.
- Runtime DB role is `kafium_app`: no BYPASSRLS, owns nothing. Migrations run as `kafium_owner`. Never use `postgres`/`service_role` at runtime.
- Set DB context only with `set_config('app.*', value, true)` inside the transaction (`tenant_tx(ctx)` helper). Never session-level `SET`.
- Accounts are per tenant. Same username in two tenants = two unrelated accounts. No universal customer identity.
- Permissions are enforced in the API (`require_permission`). Hiding UI is not authorization.
- Never log passwords, PINs, tokens, secrets, TOTP codes. No long-lived credentials in localStorage.
- Money is integer minor units (`*_minor BIGINT`). No floats for money. Backend computes all prices and totals; ignore client totals.
- Ledgers (loyalty, inventory, cash, order status, audit) are append-only. Corrections are new rows.
- Writes that move money, stamps or stock require an `Idempotency-Key`.
- Orders snapshot product names, prices, modifiers, seasonal attribution and recipe version.

## Stack

- Web: Next.js App Router, TypeScript strict, Tailwind, shadcn/ui, TanStack Query/Table, RHF + Zod, next-intl (es-MX default, en-US), Recharts, Vitest, Playwright. Colours only via semantic tokens / CSS variables.
- API: Python, FastAPI, SQLAlchemy 2, Pydantic, psycopg 3 (prepared statements off for Supabase pooler), argon2-cffi, PyJWT, pyotp, Pytest, Ruff.
- DB: PostgreSQL (Docker locally, Supabase in prod). Schema source of truth = SQL files in `supabase/migrations/` applied by our runner. No Alembic autogenerate, no second schema history.
- Storage via `StorageProvider` port (local filesystem / Supabase Storage). Email via `EmailProvider` port (Mailpit locally).
- No Redis, Kubernetes, microservices, paid AI APIs, or new paid services without an explicit owner decision.

## Layout

- `backend/app/modules/<module>/` → `models.py`, `schemas.py`, `repository.py`, `service.py`, `router.py`, `permissions.py`. Modules call other modules' services, never their tables.
- `frontend/src/app/(group)/…` with `/control/*` and `/t/[slug]/*` routes; production subdomains are rewritten onto the same tree.
- API paths: `/api/v1/control/...`, `/api/v1/t/{slug}/...`, `/api/v1/t/{slug}/public/...`. Errors are problem+json with a stable `code`.
- English for code, DB and API identifiers. Spanish (es-MX) default for UI text, always via message files.

## Commands

- Every `scripts/*.ps1` wraps `python scripts/kafium_dev.py <command>` (use that form on macOS/Linux).
- `scripts/setup.ps1` → checks prerequisites, creates `.env` with fresh secrets, Docker, venv + pnpm install, DB roles, migrate `kafium_dev` + `kafium_test`, seed, start. Idempotent.
- `scripts/start-local.ps1` / `stop-local.ps1` / `status.ps1` / `test.ps1` / `seed-local.ps1` / `reset-local.ps1` (reset asks you to type the DB name and refuses non-local DBs).
- API only: `cd backend; .venv/Scripts/python -m app.cli.db migrate|status`, `-m app.cli.seed`, `-m pytest`, `-m ruff check .`.
- Web only: `pnpm --filter @kafium/web dev|lint|typecheck|test`; e2e: `scripts/test.ps1` runs Playwright against a fresh, seeded `kafium_e2e_test` DB (never the owner's `kafium_dev`); `pnpm --filter @kafium/e2e test` alone hits whatever API is running.
- Local URLs: web `localhost:3000`, API `localhost:8000` (`/docs`), Mailpit `localhost:8025`, Postgres `localhost:5432`.

## Working rules

- Work phase by phase (`docs/BACKLOG.md`). Don't start business features before the architecture + DB model are approved.
- Definition of done = brief §41: backend + frontend + persistence + authz + isolation + validation + tests that were **actually run** + docs updated.
- Every new tenant table ships with its RLS policy (use `kafium_private.apply_tenant_rls`) and isolation tests in `backend/tests/integration/test_rls_isolation.py` in the same PR (ADR-011: pytest as `kafium_app` instead of pgTAP).
- Never claim tests passed unless they ran; report real output.
- Ask before: deploying, provisioning paid services, pushing to remotes, destructive DB operations, or any decision that changes architecture, cost, security or business behaviour.
- Record significant decisions as ADRs in `docs/adr/`. Update `docs/PROJECT_STATUS.md` at the end of each iteration.
- Seed data is development-only; never in production.
