# Kafium — Roadmap and phased backlog (Phase 0 proposal)

Status: **APPROVED by owner 2026-12-21** · Date: 2026-12-21

Priorities: **P0** = needed for the phase's exit demo, **P1** = in phase if time allows, **P2** = later. Size: S (≤1 day), M (2–3 days), L (~1 week) for one developer working with Claude. Sizes are rough and only for ordering.

Every item's "done" follows the brief's Definition of Done (§41): frontend + backend + persistence + authorization + tenant isolation + validation + errors + responsive UI + tests written **and executed** + docs updated + locally demonstrable.

---

> **2026-12-21 (ADR-017):** thin slices of Phases 3, 4, 5 and 7 are pulled forward into three deliveries (Entrega 1 catalog, Entrega 2 POS + kitchen, Entrega 3 customers + Club). See `PROJECT_STATUS.md`.

## Roadmap at a glance

```mermaid
gantt
  dateFormat  YYYY-MM-DD
  axisFormat  %b
  section Foundation
  Phase 0 Planning (approval)        :active,  p0, 2026-12-21, 7d
  Phase 1 Local foundation           :         p1, after p0, 14d
  Phase 2 Identity + multi-tenancy   :         p2, after p1, 28d
  section Core product (MVP)
  Phase 3 Catalog + menu             :         p3, after p2, 21d
  Phase 4 POS                        :         p4, after p3, 28d
  Phase 5 Club + Smart Profile       :         p5, after p4, 21d
  Phase 6 Seasons                    :         p6, after p5, 14d
  Phase 7 Online ordering + kitchen  :         p7, after p6, 21d
  Phase 8 Stock + recipes (basic)    :         p8, after p7, 14d
  Phase 9 Insights (basic)           :         p9, after p8, 14d
  section Launch
  Phase 10 Commercial readiness      :         p10, after p9, 21d
```

Durations are placeholders to show order and relative weight, not commitments **[A-21]**.

Exit gate for every phase: isolation test suite green, no open critical security issue, `docs/PROJECT_STATUS.md` updated with real test results.

---

## Phase 0 — Architecture and planning (this pack)

| ID | Item | Status |
|---|---|---|
| P0-1 | Architecture, module map, deployment (ARCHITECTURE.md) | drafted |
| P0-2 | ERD + data dictionary (DATABASE.md) | drafted |
| P0-3 | Tenant isolation + RLS (MULTI_TENANCY.md) | drafted |
| P0-4 | Kafium Identity (AUTHENTICATION.md) | drafted |
| P0-5 | Backlog + acceptance criteria (this file) | drafted |
| P0-6 | CLAUDE.md | drafted |
| P0-7 | Design system doc (tokens, components, logo exploration) | **not started**, proposed before Phase 3 UI work |
| P0-8 | Environment inspection on the dev machine (OS, Docker, Node, pnpm, Python, ports) | **not started**, needs the repo/machine |
| P0-9 | Answer open questions Q-1…Q-8, approve pack | done 2026-12-21 (Q-8 to revisit) |

**Exit:** owner approves architecture + database model (brief §42).

---

## Phase 1 — Local foundation

**Goal:** clone → `scripts/setup.ps1` → Kafium runs locally with no cloud accounts.

| ID | Pri | Size | Item | Acceptance criteria |
|---|---|---|---|---|
| F-1 | P0 | M | Monorepo scaffold (pnpm workspaces, frontend, backend, packages/*) | `pnpm install` and `pip install -e backend[dev]` succeed on a clean Windows machine; lint (ESLint, Prettier, Ruff) passes on empty scaffold |
| F-2 | P0 | S | `compose.yaml`: Postgres 17 + Mailpit with healthchecks and named volume | `docker compose up -d` → both healthy; `docker compose down` keeps data; ports overridable via `.env` |
| F-3 | P0 | M | API skeleton: config (pydantic-settings), structured JSON logging, request id, problem+json errors, `/health`, `/ready`, `/docs` | `/ready` returns 503 when DB is down and 200 when migrations are current; logs never contain values of redacted keys (unit test) |
| F-4 | P0 | M | DB config modes + safety | `DATABASE_MODE=local` without Supabase vars works; `APP_ENV=production` with missing DB config refuses to start (test); dev refuses non-local host without `ALLOW_REMOTE_DB_IN_DEV` (test); no code path falls back silently |
| F-5 | P0 | M | Migration runner + first migrations (schemas, context functions, roles grants skeleton) | Applies on clean DB and on already-migrated DB (no-op); checksum change on an applied file → error; records in `kafium_meta.schema_migrations` |
| F-6 | P0 | S | DB role bootstrap script for local (`kafium_owner`, `kafium_app`) | API connects as `kafium_app`; test asserts `kafium_app` is not superuser, has no BYPASSRLS, owns no tables |
| F-7 | P0 | M | Storage port + `LocalStorageProvider` (public/private split, signed URLs) | Upload/download/delete/exists/public URL/signed URL unit-tested; private file not reachable without valid signature (test) |
| F-8 | P0 | S | Email port + SMTP adapter → Mailpit | Test sends mail and reads it back through Mailpit API |
| F-9 | P0 | M | Next.js app skeleton: App Router, Tailwind, shadcn/ui, next-intl (es-MX default, en-US), design tokens as CSS vars, light/dark | `/` renders in Spanish; switching locale works; no hardcoded colours (lint rule) ; `/api/*` rewrite to API works |
| F-10 | P0 | M | Path-based tenant routing shell (`/control`, `/t/[slug]/...`) + middleware | Unknown slug → branded 404; layouts exist for control, admin, pos, kitchen, menu, club |
| F-11 | P0 | M | Scripts: setup, start-local, stop-local, reset-local, seed-local, test, status (ps1 + cross-platform) | setup is idempotent (run twice → no errors, no duplicates); reset asks for typed confirmation and refuses non-local DB; status shows URLs + service health; port conflicts reported with a fix |
| F-12 | P0 | M | Seed framework (idempotent, dev-only) + tenants Casa Café (Centro, Otay) and Café Origen (Principal) at structure level | Running seed twice yields the same row counts; seed refuses when `APP_ENV` is not development/test; generated credentials written to `./data/dev-credentials.txt` (gitignored) |
| F-13 | P0 | M | Test foundation: Pytest with real Postgres (transaction-per-test), Vitest, Playwright smoke, pgTAP runner | `scripts/test.ps1` runs all four and reports real results |
| F-14 | P1 | S | GitHub Actions CI: lint, typecheck, unit, integration (service container Postgres), RLS catalog check | CI green on main |
| F-15 | P1 | S | OpenAPI → `packages/types` generation | Web build fails if types are stale |

**Exit demo (brief §42):** local startup, DB persistence across restart, API connectivity from web, two demo cafeterias present. Login demo: I-1…I-4 were pulled into Phase 1 (Q-8, ADR-016).

---

## Phase 2 — Identity and multi-tenancy

### 2-A Identity core

| ID | Pri | Size | Item | Acceptance criteria |
|---|---|---|---|---|
| I-1 | P0 | M | Identity tables + RLS (tenant_users, platform_users, sessions, refresh_tokens, auth_tokens, login_attempts) | pgTAP: default deny, tenant A/B isolation, `auth` scope sees only identity tables |
| I-2 | P0 | M | Argon2id hashing service, password policy, common-password check | Hash is PHC Argon2id; parameters from env; rehash on parameter change; plaintext never logged (test with log capture) |
| I-3 | P0 | L | Tenant + platform login, logout, refresh rotation, `/me` | Brief §38.2: valid/invalid login, same `admin` username in both tenants logs into its own tenant only, Casa Café token rejected on Café Origen (401), refresh rotates, reused refresh revokes session, expired session rejected |
| I-4 | P0 | M | Cookies, CSRF double-submit, Origin check, CORS | POST without CSRF header → 403; wrong Origin → 403; cookies HttpOnly/Secure(prod)/SameSite as specified (test asserts headers) |
| I-5 | P0 | M | Throttling + progressive lockout (Postgres-backed) | 5 failures → lock; generic error unchanged; IP limit → 429; counters work across two API processes (integration test) |
| I-6 | P0 | M | Password reset + email verification via Mailpit | No enumeration (same 202); token single-use and expires; reset revokes sessions; unverified email cannot be used to recover |
| I-7 | P0 | M | TOTP MFA + recovery codes + mandatory enrollment for privileged roles + step-up | Owner without MFA can only reach enrollment; replayed TOTP rejected; recovery code single-use |
| I-8 | P0 | S | Session list + revoke; deactivation effective immediately | Disabled user's next request → 401 even with unexpired access token |
| I-9 | P0 | S | Bootstrap super admin CLI | Refuses second run without flag; forces MFA at first login |
| I-10 | P0 | M | Invitations (owner, admin, staff) | Expired/revoked invitation rejected; acceptance creates account with invited role only |
| I-11 | P1 | M | Customer registration + login (portal) | Same customer username in both tenants = two accounts, two passwords; registration never yields staff permissions (test) |

### 2-B Access control and tenancy

| ID | Pri | Size | Item | Acceptance criteria |
|---|---|---|---|---|
| T-1 | P0 | M | Permission catalog, system roles seeded per tenant, `require_permission` dependency, branch scoping | Every non-public route declares a permission (test enumerates routes); hidden UI ≠ authorization: API returns 403 without permission |
| T-2 | P0 | M | Custom roles (owner/admin) | Custom role cannot include platform permissions; owner role not editable; role change effective on next request |
| T-3 | P0 | L | Kafium Control: tenant create/activate/suspend/archive, onboarding initializer (settings, branding defaults, roles, owner invite, loyalty default, optional first branch, subscription) | Suspended tenant: staff login blocked, public menu shows "unavailable", data intact; onboarding is atomic (failure leaves no partial tenant) |
| T-4 | P0 | M | Plans, entitlements, manual subscriptions, feature flags | Module disabled by plan → its routes 403 with `plan.feature_unavailable`; branch limit enforced |
| T-5 | P0 | M | Branch management + business hours | Branch-scoped staff cannot act on other branches (test) |
| T-6 | P0 | M | Tenant branding (colours, logo, favicon) applied to tenant portals; Control always Kafium-branded | Invalid colour or low-contrast combo rejected; logo stored under tenant path |
| T-7 | P0 | M | Support access grants + audited support sessions | Support without grant gets 403 on tenant data; with READ grant cannot write; every call audited; grant expiry ends access |
| T-8 | P0 | M | Audit log write path + Control and tenant audit views | Login, role change, support access appear with actor, IP, request id |
| T-9 | P0 | L | **Isolation test suite** (brief §38.3) + pool-leakage test + RLS catalog CI check | All listed checks pass and run in CI |
| T-10 | P1 | S | Seed: owners, admins, managers, cashiers, baristas, customers per tenant (independent, same `admin` username) | Seeded credentials documented in dev-credentials file |

**Exit demo:** Control creates a tenant; owner accepts invite with MFA; Casa Café `admin` and Café Origen `admin` log in independently; cross-tenant attempts fail; support access is visible in audit.

---

## Phase 3 — Catalog and menu

| ID | Pri | Size | Item | Acceptance criteria |
|---|---|---|---|---|
| C-1 | P0 | M | Categories CRUD (i18n, order, active) | es-MX name required |
| C-2 | P0 | L | Products + variants + media (upload, crop, alt text, order) | Price/description/photo changes visible on menu without deploy; image re-encoded, EXIF stripped |
| C-3 | P0 | L | Modifier groups + modifiers + product linkage (min/max, defaults, multi-quantity) | Invalid config rejected (min > max, required group with no options); 2× extra shot priced correctly |
| C-4 | P0 | M | Branch overrides (price, availability, sold-out) | Sold-out at Otay still orderable at Centro |
| C-5 | P0 | M | Pricing engine (rules in DATABASE §4.4) as pure, fully unit-tested module | Property tests: totals never negative, integer cents only, precedence deterministic |
| C-6 | P0 | L | Public digital menu (mobile-first, branded, search, branch select, allergens, hours) | Lighthouse a11y ≥ 95; ISR/cache revalidated on catalog change |
| C-7 | P0 | M | Menu QR codes (tenant, branch, table) PNG/SVG, print card, regenerate, deactivate | Deactivated QR shows friendly page; QR stays valid after price edits |
| C-8 | P1 | M | Design system pages (tokens, components, empty/error/loading states) | Storybook or `/dev/ui` page **[A-22]** |

## Phase 4 — POS

| ID | Pri | Size | Item | Acceptance criteria |
|---|---|---|---|---|
| P-1 | P0 | M | Device registration + pairing + revocation | Unregistered device cannot use PIN (test) |
| P-2 | P0 | M | Employee PIN login, switching, lockout, supervisor approval | §38.2 PIN attempt limits; every sale attributed to the PIN employee |
| P-3 | P0 | M | Cash registers + sessions (open with float, close with count, variance) | Only one open session per register; close produces reconciliation summary |
| P-4 | P0 | L | POS UI: categories, search, barcode, customisation sheet, cart, notes, dine-in/takeaway, table | Common drink sold in ≤ 4 taps; keyboard/scanner input works |
| P-5 | P0 | L | Sale transaction (brief §27 steps 1–18) with idempotency | Same Idempotency-Key twice → one order; totals computed server-side only; snapshots stored |
| P-6 | P0 | M | Payments: cash (change), manual card, other methods, split, tips | No card number accepted in reference field |
| P-7 | P0 | M | Refunds (full/partial) + cancellations with supervisor approval | Partial refund quantity cannot exceed sold; cash movement recorded |
| P-8 | P0 | M | Receipts (printable HTML, digital link, email) | Branding on receipt; link token unguessable |
| P-9 | P1 | M | Discounts and promotions at POS | Permission-gated; audited |

## Phase 5 — Club and Smart Profile

| ID | Pri | Size | Item | Acceptance criteria |
|---|---|---|---|---|
| L-1 | P0 | M | Customer profiles, in-store enrollment, consents (privacy notice version) | Consent stored with version and timestamp |
| L-2 | P0 | M | Customer QR (opaque, revocable, regenerate) + scanner input (USB, camera, manual) | QR contains no PII; revoked QR rejected; other tenant's QR rejected (§38.5) |
| L-3 | P0 | L | Loyalty program config + ledger + earn on paid order + redeem + reversals | All §15.1 examples and §38.5 tests pass, including concurrent double-redeem (two parallel requests → one succeeds) |
| L-4 | P0 | M | Digital loyalty card (web, downloadable PNG/PDF, printable) | Shows all §15.3 fields; "Powered by Kafium" |
| L-5 | P0 | L | Smart Profile panel: last 5/10/20, favourites, metrics with evidence, "Add usual" / "Repeat last" with revalidation and confirmation | §38.6 tests; insufficient history → last order shown, labelled |
| L-6 | P1 | M | Preference metrics job + on-order incremental update | Cancelled orders excluded; refunded items subtracted |

## Phase 6 — Seasons

| ID | Pri | Size | Item | Acceptance criteria |
|---|---|---|---|---|
| S-1 | P0 | L | Collections CRUD, lifecycle states, media, branches, channels, i18n | State transitions validated |
| S-2 | P0 | M | Seasonal pricing + precedence + single attribution | Overlapping collections → one deterministic price and one attribution (test) |
| S-3 | P0 | M | Live availability check in validator (no cron dependency) + display-status job | Expired exclusive product rejected at order time even if job didn't run |
| S-4 | P0 | M | Seasonal menu pages + collection QR + expired-QR friendly page | |
| S-5 | P1 | M | Duplicate collection as draft with new dates | Transactions never copied |

## Phase 7 — Online ordering and kitchen

| ID | Pri | Size | Item | Acceptance criteria |
|---|---|---|---|---|
| O-1 | P0 | M | Ordering settings + pickup slot generation + hours validation | Order outside hours rejected with clear code |
| O-2 | P0 | L | Customer cart + checkout (logged-in and guest) + pay at counter | Backend recomputes everything; client totals ignored |
| O-3 | P0 | M | Table QR ordering | Revoked table QR rejected |
| O-4 | P0 | L | Kitchen display (queue, details, transitions, timers, scheduled indicators) | Invalid transitions rejected; three state machines independent |
| O-5 | P0 | M | SSE realtime with stream tickets (kitchen, POS, customer tracking) | Customer only receives own order events; guest only via tracking token |
| O-6 | P0 | S | Loyalty earn on qualifying completion for online orders | |
| O-7 | P1 | M | Unpaid order reservation/release policy | Defined timeout; released orders cancel cleanly |

## Phase 8 — Stock and recipes (MVP: basic)

| ID | Pri | Size | Item | Acceptance criteria |
|---|---|---|---|---|
| K-1 | P0 | M | Units, conversions, ingredients | |
| K-2 | P0 | M | Recipes + versions + modifier consumption | Extra shot consumes extra coffee |
| K-3 | P0 | M | Movement ledger + balances; sale consumption in sale transaction; refund return | Retry does not duplicate movements |
| K-4 | P1 | M | Receipts, adjustments, waste, counts, low-stock alerts | |
| K-5 | P2 | L | Suppliers, purchase orders, lots, transfers | |

## Phase 9 — Insights (MVP: basic)

| ID | Pri | Size | Item | Acceptance criteria |
|---|---|---|---|---|
| R-1 | P0 | M | KPI definitions doc + report query layer with tenant/branch time zones | Gross/discount/refund/net/tax/tips distinct; rewards separated |
| R-2 | P0 | L | Best-selling products (rank modes, top N, comparisons, drill-down) | §38.9 tests incl. no join duplication |
| R-3 | P0 | M | Sales by branch, by category; date filters incl. custom range | |
| R-4 | P0 | M | Basic seasonal analytics | No duplicate seasonal revenue |
| R-5 | P0 | M | CSV + XLSX export with formula-injection protection, permission-checked | Cells starting with `= + - @` escaped |
| R-6 | P1 | M | PDF export, more reports from §24.4 | |

## Phase 10 — Commercial readiness

Keep-alive for free-tier staging: cron-job.org job every 10 min → `/ready` (set up by the owner with the first staging deploy; `/ready` must stay cheap and unauthenticated). Security review (external if budget allows), load test of POS sale path, WCAG 2.2 AA audit, backup/restore drill on Supabase, staging deployment, production configuration (only with authorisation), runbooks, privacy workflows (access/correction/deletion), subscription operations, RPO/RTO targets.

---

## MVP cut line

The brief's MVP (§37) = Phases 1–7 P0 items + Phase 8 K-1…K-3 + Phase 9 R-1…R-5. Everything marked P1/P2 above, plus online payments, wallets, native apps, delivery, automated billing, advanced analytics, is post-MVP.
