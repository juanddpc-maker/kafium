# Kafium — Architecture (Phase 0 proposal)

Status: **APPROVED by owner 2026-12-21** · Date: 2026-12-21 · Source: `KAFIUM_MASTER_PROMPT_V2.md` (v2.0)

Items marked **[A-n]** are assumptions made to keep the design moving. Items marked **[Q-n]** are open questions. Both are collected in `docs/PHASE0_README.md`.

---

## 1. Shape of the system

Kafium is a **modular monolith**: one Next.js web app, one FastAPI API, one PostgreSQL database. Every tenant (cafeteria) shares the same code and infrastructure and is isolated logically by `tenant_id`, enforced in three layers (API authorization, tenant-aware foreign keys, PostgreSQL RLS).

```mermaid
flowchart LR
  subgraph Browser["Browsers and devices"]
    CTRL["Kafium Control<br/>control.kafium.com"]
    ADM["Tenant Admin / Staff<br/>{slug}.kafium.com/admin"]
    POS["POS terminal<br/>{slug}.kafium.com/pos"]
    KDS["Kitchen display<br/>{slug}.kafium.com/kitchen"]
    CUS["Customer portal / Menu / Club<br/>{slug}.kafium.com"]
  end

  subgraph Web["apps/web — Next.js (Vercel)"]
    MW["Middleware:<br/>host/path → tenant slug"]
    RSC["App Router pages<br/>(RSC + client islands)"]
    PROXY["/api/* rewrite → API<br/>(same-origin cookies)"]
  end

  subgraph API["apps/api — FastAPI (Render)"]
    TR["Tenant resolver"]
    ID["Kafium Identity<br/>(auth, sessions, MFA, PIN)"]
    AZ["RBAC + permission checks"]
    MOD["Business modules<br/>catalog · pos · orders · club · seasons · stock · insights · control"]
    RT["Realtime hub (SSE)"]
    OB["Outbox dispatcher<br/>(email, notifications)"]
    ST["Storage port"]
    EM["Email port"]
  end

  DB[("PostgreSQL<br/>Supabase prod / Docker local<br/>RLS, FORCE RLS")]
  OBJ[("Object storage<br/>Supabase Storage / ./data/storage")]
  MAIL["SMTP<br/>Mailpit local / provider prod"]

  CTRL & ADM & POS & KDS & CUS --> Web
  MW --> RSC
  RSC --> PROXY --> TR
  POS -. "SSE (stream ticket)" .-> RT
  KDS -. "SSE (stream ticket)" .-> RT
  CUS -. "SSE (stream ticket)" .-> RT
  TR --> ID --> AZ --> MOD
  MOD --> DB
  MOD --> ST --> OBJ
  MOD --> OB --> EM --> MAIL
  MOD --> RT
```

### 1.1 Key decisions (to become ADRs)

| # | Decision | Why |
|---|---|---|
| ADR-001 | Modular monolith, one API process type, no microservices | Brief §7, §40; team size; cost |
| ADR-002 | SQL migrations in `supabase/migrations/` are the only schema source; SQLAlchemy models are hand-mapped to them (no Alembic autogenerate) | Brief §26 forbids two histories |
| ADR-003 | Kafium Identity: custom auth in FastAPI + Postgres, opaque refresh tokens + short JWT access tokens in HttpOnly cookies | Brief §5.5, §8 |
| ADR-004 | Tenant isolation = API authorization + composite tenant FKs + RLS with transaction-local GUCs, runtime role without BYPASSRLS | Brief §9 |
| ADR-005 | Browser talks to the API **through the Next.js origin** (`/api/*` rewrite), so auth cookies are first-party, host-only and per tenant | Avoids cross-tenant cookie bleed and third-party-cookie problems with future custom domains **[Q-1]** |
| ADR-006 | Realtime via SSE directly to the API host, authorised by single-use, 60-second **stream tickets** | Vercel rewrites are not a good fit for long-lived streams; no WebSockets needed for one-way updates |
| ADR-007 | Postgres-backed outbox + in-process dispatcher; no Redis, no queue service until measured need | Brief §27.18, §40 |
| ADR-008 | Money as `BIGINT` minor units (centavos) + tenant currency; quantities as `NUMERIC(14,4)` | Brief §25.1 |
| ADR-009 | All tables in a dedicated `kafium` schema, not `public`; Supabase Data API not exposed | Prevents accidental exposure through PostgREST `anon`/`authenticated` roles |
| ADR-010 | Path-based tenant routing everywhere at the API (`/api/v1/t/{slug}/…`); subdomains are a web-layer concern only | Same rules local and prod (brief §6.9) |

---

## 2. Modules

Each backend module owns its tables, services, repositories and routes. Modules call each other only through service interfaces, never through another module's tables.

| Module | Brief § | Owns (main tables) | Depends on |
|---|---|---|---|
| `core` | — | config, db session, logging, errors, idempotency, outbox, files | — |
| `identity` | 8 | platform_users, tenant_users, sessions, tokens, MFA, devices, login_attempts | core |
| `access` | 9 | roles, permissions, role assignments, branch memberships | identity |
| `control` | 10, 31 | tenants, domains, plans, subscriptions, feature flags, support grants | identity, access |
| `tenancy` | 4, 11 | tenant_settings, branding, branches, business hours | control |
| `catalog` | 12, 13 | categories, products, variants, modifiers, prices, availability | tenancy |
| `media` | 20 | files, product_media | core (storage port) |
| `menu` | 18 | menu settings, QR codes, table QR | catalog, seasons |
| `seasons` | 19 | seasonal collections and their joins | catalog |
| `pricing` | 13, 19.3 | (no tables) price resolution engine | catalog, seasons, promotions |
| `promotions` | 11 | promotions, coupons | catalog |
| `orders` | 14, 21, 22 | orders, items, payments, refunds, receipts, status history | pricing, catalog, club, stock |
| `pos` | 14 | cash registers, cash sessions, cash movements, terminals (via identity) | orders |
| `club` | 15, 16 | customers, QR ids, loyalty programs, accounts, ledger | orders (events) |
| `profile` | 17 | customer_preference_metrics, favorites, saved orders | orders, club |
| `stock` | 23 | ingredients, units, recipes, movements, suppliers | catalog |
| `insights` | 24 | report definitions, saved filters, exports | read-only over orders, club, stock |
| `notifications` | 6.4, 6.5 | notifications, outbox consumers | core |

```mermaid
flowchart TD
  core --> identity --> access --> control --> tenancy --> catalog
  core --> media
  catalog --> seasons --> pricing
  catalog --> promotions --> pricing
  pricing --> orders
  catalog --> stock --> orders
  orders --> pos
  orders --> club --> profile
  orders --> insights
  club --> insights
  stock --> insights
  catalog --> menu
  seasons --> menu
  core --> notifications
```

Rule: arrows only point "down" the dependency order. A sale completing in `orders` calls `club.record_purchase()` and `stock.consume()` **inside the same transaction** (brief §27); notifications and realtime events go through the outbox after commit.

---

## 3. Tenant resolution

1. **Web (Next.js middleware)** derives the tenant slug:
   - Production: `{slug}.kafium.com` → `slug`; `control.kafium.com` → platform scope; later, custom domain → looked up through a cached API call.
   - Local: `localhost:3000/t/{slug}/…` → `slug`; `localhost:3000/control/…` → platform scope.
2. **Web → API**: all calls go to `/api/v1/t/{slug}/…` or `/api/v1/control/…` (same origin via rewrite).
3. **API tenant resolver** (FastAPI dependency) looks up `slug` in `kafium.tenants` through a narrow `SECURITY DEFINER` function `kafium_private.resolve_tenant(slug)` that returns only `id, status, slug` (see `MULTI_TENANCY.md` §4). In production it also checks the forwarded host matches the slug or a verified `tenant_domains` row.
4. If the tenant is missing → 404 (same shape as any unknown route). If `SUSPENDED`/`ARCHIVED` → 403 with a tenant-status code; public menu shows a friendly "unavailable" page.
5. The resolved `tenant_id` is the only tenant id used for the rest of the request. Any `tenant_id` in a body or query is ignored for authorization and rejected if it disagrees.
6. The authenticated session's `tenant_id` must equal the resolved one, else 401 (token for tenant A never works for B).

---

## 4. API conventions

- Base: `/api/v1`. Health: `/health` (process up), `/ready` (DB reachable + migrations current). Both outside `/api/v1`.
- Scopes in the path: `/api/v1/control/...` (platform), `/api/v1/t/{slug}/...` (tenant), `/api/v1/t/{slug}/public/...` (no auth: menu, collections, branches, guest order tracking).
- Resources plural, kebab-case paths, snake_case JSON. IDs are UUIDs. Times ISO-8601 UTC with `Z`.
- Money in JSON: `{ "amount_minor": 4500, "currency": "MXN" }`. Never floats.
- Pagination: cursor-based (`?cursor=&limit=`, max 100) for lists that grow; response `{ "items": [], "next_cursor": null }`.
- Errors: RFC 9457 problem+json `{ type, title, status, code, detail, request_id, errors[] }`. `code` is a stable machine string (`auth.invalid_credentials`, `order.product_unavailable`). UI text is translated client-side from `code`.
- Writes that create money or stamp movements require `Idempotency-Key` header (UUID). Stored in `idempotency_keys` with request hash and response; replay returns the stored response; same key + different body → 422.
- Optimistic concurrency for editable config (products, collections): `version` integer, `If-Match` header → 409 on conflict.
- OpenAPI generated by FastAPI; the web app's TS types are generated from it (`packages/types`) in CI so the contract can't drift.
- Every response carries `X-Request-ID`; logs are JSON with `request_id`, `tenant_id`, `actor_id`, never tokens/PINs/passwords.

---

## 5. Request lifecycle (tenant, authenticated)

```mermaid
sequenceDiagram
  participant B as Browser
  participant N as Next.js (rewrite)
  participant A as FastAPI
  participant P as Postgres
  B->>N: POST /api/v1/t/casacafe/orders (cookies, X-CSRF-Token, Idempotency-Key)
  N->>A: proxied request (X-Forwarded-Host)
  A->>A: request_id, Origin check, CSRF check
  A->>P: resolve_tenant('casacafe')
  A->>A: verify access JWT (sig, exp, aud, tid == resolved)
  A->>P: BEGIN, then set_config app.* (tenant, user, scope)
  A->>P: load session + user status + permission set (RLS-filtered)
  A->>A: require permission orders.create and branch membership
  A->>P: business work (same transaction)
  A->>P: INSERT outbox rows, then COMMIT
  A-->>B: 201 + body
  A->>A: dispatcher publishes SSE + emails after commit
```

---

## 6. Local development architecture

| Service | How it runs | URL |
|---|---|---|
| PostgreSQL 17 **[A-1]** | Docker Compose, named volume `kafium_pg` | `localhost:5432` |
| Mailpit | Docker Compose | UI `localhost:8025`, SMTP `localhost:1025` |
| FastAPI | native `uvicorn --reload` (or optional container) | `localhost:8000`, docs `/docs` |
| Next.js | native `pnpm dev` (or optional container) | `localhost:3000` |
| Storage | `LocalStorageProvider` → `./data/storage/{public,private}` | private files served only through signed API URLs |

- `DATABASE_MODE=local|supabase`. `APP_ENV=development|test|staging|production`. In `production`, missing DB config is a startup error; there is no fallback path in code at all for production.
- **Guard against touching prod from dev**: the API refuses to start in `development` if the DB host is not `localhost`/compose service **and** `ALLOW_REMOTE_DB_IN_DEV` is not set; reset/seed scripts refuse unless host is local and DB name ends with `_dev` or `_test`.
- Migration runner: a small Python tool (`apps/api/app/cli/migrate.py`) applies `supabase/migrations/*.sql` in order, records filename + SHA-256 in `kafium_meta.schema_migrations`, refuses if an applied file's checksum changed. Supabase CLI can apply the same files in cloud envs. **[A-2]** The Supabase CLI also tracks its own history table; in Supabase envs we use our runner too, so there is one ledger.
- Scripts: `scripts/*.ps1` as the brief lists, each a thin wrapper over cross-platform `python -m kafium_dev <cmd>` / `pnpm` tasks so macOS/Linux get the same behaviour.

## 7. Production deployment architecture

```mermaid
flowchart LR
  U((Users)) --> CF["DNS *.kafium.com"]
  CF --> V["Vercel: apps/web<br/>prod + preview"]
  V -- "/api/* rewrite" --> R["Render: apps/api web service<br/>(≥2 instances later)"]
  U -. "SSE stream" .-> R
  R -- "pooled, transaction mode<br/>role kafium_app" --> S[("Supabase Postgres")]
  R -- "service key (server only)" --> SS[("Supabase Storage<br/>public-menu bucket / private bucket")]
  R --> M["SMTP provider"]
  GH["GitHub Actions"] -- "migrations as kafium_owner" --> S
```

- Environments: development (local), staging (own Supabase project, own Render service, Vercel preview linked to staging API), production. Vercel previews never get production env vars.
- DB connections: runtime uses `kafium_app` through the Supabase pooler in transaction mode; **prepared statements disabled** in the driver (psycopg 3 `prepare_threshold=None`) because transaction-mode pooling does not support them. Migrations use `kafium_owner` over a direct/session connection from CI only.
- Render: one web service for the API. With more than one instance, SSE fan-out needs shared events: we use Postgres `LISTEN/NOTIFY` on a dedicated session connection per instance (no new infra) **[A-3]**. Scheduled work (season activation, token cleanup, preference metrics) runs as a Render cron job calling an internal CLI.
- **Free tiers are not suitable for POS availability** (cold starts, pauses). Decided (Q-6): start on free tiers with a **keep-alive ping**: an external cron on cron-job.org calls `GET /ready` every ~10 minutes (preferred over GitHub Actions schedules, which can run late and are disabled after 60 days without repo activity), which wakes the Render service and runs a DB query so Supabase registers activity. Revisit paid tiers before a café depends on Kafium for real sales (free tiers have no uptime guarantee and limited backups). Nothing is provisioned in Phase 0/1.

## 8. Frontend structure

- One Next.js app with route groups: `(control)`, `(tenant-admin)`, `(staff)`, `(pos)`, `(kitchen)`, `(customer)`. Local paths `/control/...` and `/t/[slug]/...`; production middleware rewrites `{slug}.kafium.com/x` → `/t/{slug}/x` internally so there is **one** route tree.
- Server state via TanStack Query; forms RHF + Zod (Zod schemas generated from or checked against OpenAPI types); i18n `next-intl` with `es-MX` default, `en-US` secondary; tenant branding injected as CSS variables on the tenant layout from `tenant_branding` (validated hex colours; contrast check at save time).
- POS and Kitchen are PWAs with a service worker for shell caching only. **Offline sales are out of scope** for MVP **[Q-4]**.

## 9. Repository structure (proposal)

Follows brief §7 with these adjustments:

```text
kafium/
  apps/web/            Next.js (src/app, features/<module>, lib/api client, messages/es-MX.json, en-US.json)
  apps/api/
    app/core/          config, db, logging, errors, idempotency, outbox, security headers
    app/modules/<m>/   models.py, schemas.py, repository.py, service.py, router.py, permissions.py
    app/integrations/  storage/ (local, supabase), email/ (smtp), qr/
    app/cli/           migrate, seed, bootstrap-admin, jobs
    tests/             unit/, integration/ (real Postgres), isolation/
  packages/ui  packages/config  packages/types (generated from OpenAPI)  packages/branding (tokens, logo SVGs)
  supabase/migrations/ supabase/tests/ (pgTAP RLS tests)  supabase/config.toml
  scripts/ (ps1 + cross-platform)  docs/ docs/adr/  tests/e2e/ (Playwright)
  compose.yaml  render.yaml  vercel.json  .env.example  CLAUDE.md  README.md  CHANGELOG.md
```

Change vs brief: business logic lives under `app/modules/<module>/` instead of global `models/ services/ repositories/` folders, so each module's boundary is visible. `supabase/functions/` is omitted (no Edge Functions needed). `supabase/seed.sql` is not used for demo data; seeding is the idempotent Python seeder so it can hash passwords properly.

## 10. Risk assessment

| Risk | Impact | Likelihood | Mitigation |
|---|---|---|---|
| RLS misconfigured so a tenant sees another's data | Critical | Medium | FORCE RLS everywhere, default deny, composite FKs, pgTAP tests per table, CI check that every `kafium.*` table has RLS enabled + ≥1 policy, isolation test suite (brief §38.3) |
| Tenant context leaks between pooled connections | Critical | Low | Only `SET LOCAL`/`set_config(...,true)`; context set at transaction start; test that runs two tenants on one pooled connection |
| Custom auth bugs (we own the crypto plumbing) | Critical | Medium | Use argon2-cffi, PyJWT, pyotp, `secrets`; no custom crypto; security review gate in Phase 2; test matrix §38.2 |
| 6-digit PINs are brute-forceable offline if hashes leak | High | Low | PIN hash = Argon2id over HMAC(pepper, pin); pepper outside DB; PIN useless without a registered device |
| Free/low tiers cause POS downtime | High | High if unpaid | Decide hosting plan before pilot; document; offline mode later |
| Scope (brief is very large) | High | High | Strict phase gates; MVP list; DoD from brief §41 |
| Supabase pooler + SQLAlchemy prepared statements | Medium | High | Disable prepared statements; integration test against Supabase staging |
| Mexican tax/e-invoicing (CFDI) expectations | Medium | High | Not in brief; flagged **[Q-5]**; data model keeps tax snapshots so CFDI can be added |
| Privacy law (new LFPDPPP, March 2025) | Medium | Medium | Consents table, data export/delete workflows, no legal-compliance claims; counsel review before launch |
| Realtime on multiple API instances | Medium | Medium | Single instance in pilot; `LISTEN/NOTIFY` fan-out designed in |
| Report double counting via joins | Medium | Medium | Order-item snapshots, single collection attribution, report tests with fixtures |
