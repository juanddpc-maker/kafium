# Kafium Phase 0 planning pack — read me first

Date: 2026-12-21 · Status: **APPROVED by owner 2026-12-21** (Q-8 to be revisited before Phase 1) · No application code written.

## What's here

| File | Brief items covered (§42) |
|---|---|
| [ARCHITECTURE.md](ARCHITECTURE.md) | 1 architecture, 2 component diagram, 7 local architecture, 8 production architecture, 10 module dependency diagram, 14 repo structure, 15 risk assessment, API conventions, tenant resolution |
| [DATABASE.md](DATABASE.md) | 5 ERD (Mermaid), 6 data dictionary, pricing precedence, first migration plan |
| [MULTI_TENANCY.md](MULTI_TENANCY.md) | 3 multi-tenant security model: roles, RLS, context, support access, storage and realtime isolation, tests |
| [AUTHENTICATION.md](AUTHENTICATION.md) | 4 Kafium Identity: login, sessions, cookies, CSRF, MFA, lockout, recovery, POS devices + PINs, endpoints |
| [BACKLOG.md](BACKLOG.md) | 11 roadmap, 12 prioritised backlog, 13 acceptance criteria |
| [../CLAUDE.md](../CLAUDE.md) | 16 CLAUDE.md |

Not yet done: **9 design system** (proposed as a short follow-up before Phase 3 UI work) and **environment inspection** (no repo or dev machine folder is connected yet).

## Decisions that most need your eye

1. **Browser → API through the Next.js origin** (ADR-005). Cookies stay per tenant and first-party; custom domains later won't break login. Cost: one extra hop via Vercel. Realtime (SSE) goes direct to the API with short-lived tickets.
2. **One `tenant_users` table for staff and customers** per tenant, with `kind`. Employees are not a separate account table.
3. **RLS with transaction-local context + runtime role without BYPASSRLS + composite tenant FKs.** Default deny. Separate `auth` and `public` scopes so login and menu code can't read business data.
4. **Fewer tables than the brief's list** (merges listed in DATABASE.md §3). Nothing the brief asks for is lost.
5. **Money in integer centavos**; prices **tax-inclusive** by default (IVA), configurable.

## Open questions

| # | Question | Default / answer (2026-12-21) |
|---|---|---|
| Q-1 | OK to route all browser API calls through the web origin (Vercel → Render) instead of calling `api.kafium.com` directly? | **Answered:** yes, proxy |
| Q-2 | Refund after stamps were already redeemed: let the stamp balance go negative (customer "owes" stamps), or clamp at 0 and flag for review? | **Answered:** clamp at 0 and flag for review |
| Q-3 | Who approves platform support access to a tenant's data: a Kafium Super Admin, or the tenant owner (consent)? | **Answered:** Super Admin approves, owner notified |
| Q-4 | Does the POS need to keep selling when the internet drops (offline mode)? It is a large feature. | **Answered:** not in MVP |
| Q-5 | Do pilot cafeterias need CFDI (factura electrónica) from Kafium, or do they invoice elsewhere? | **Answered:** out of MVP scope |
| Q-6 | Hosting budget for a pilot: free tiers sleep and pause, which a POS can't tolerate. OK to plan paid Render + Supabase tiers before the first real cafeteria (nothing provisioned without your go-ahead)? | **Answered:** free tiers + keep-alive ping from cron-job.org (call to `/ready` every ~10 min, which also touches the DB; same setup as the owner's earlier project) for staging and demos; revisit paid tiers before a café depends on it for real sales |
| Q-7 | Session lifetimes in AUTHENTICATION.md §5.4 (e.g. owners re-login weekly, customers stay logged in 30 days)? | **Answered:** as written |
| Q-8 | The brief's first milestone includes "initial authentication". Pull basic login into Phase 1, or keep Phase 1 pure infrastructure and do auth properly in Phase 2? | **Answered:** minimal login in Phase 1; owner wants to revisit this point before Phase 1 starts |

## Assumptions (change any of them freely)

- A-1 PostgreSQL 17 locally, matched to the Supabase project's major version when it is created.
- A-2 Our own migration runner is the single ledger in all environments; Supabase CLI used for project management, not as a second ledger.
- A-3 Multi-instance realtime fan-out via Postgres LISTEN/NOTIFY when needed.
- A-4 UUIDv7 ids generated in the app (or `gen_random_uuid()`), both acceptable.
- A-5 A modifier belongs to exactly one modifier group.
- A-6 Translations stored as JSONB maps with es-MX required.
- A-7 Default tenant time zone `America/Mexico_City`; demo Casa Café uses `America/Tijuana` (Otay branch).
- A-8 Prices include IVA by default; tax rates are per tenant config (16% general, 8% border region where applicable). Needs accountant confirmation.
- A-9 A person who is both staff and customer at the same cafe has two separate accounts.
- A-10 Variants carry an absolute price (null → product base price).
- A-11 One automatic promotion per item unless marked stackable.
- A-12 One active loyalty program per tenant in MVP.
- A-13 Negative inventory allowed by default (configurable warn/block).
- A-14 Pickup slots are computed, not stored, in MVP.
- A-15 DB roles created by an environment bootstrap script, not by migrations.
- A-16 `customer_id` denormalised onto order items for the customer-own-rows RLS policy.
- A-17 SVG accepted only for logos, sanitised or rasterised.
- A-18 Minimum password length 10 for staff, 8 for customers.
- A-19 Permission set read from DB on every request; short cache only if measured necessary.
- A-20 MFA mandatory for all platform accounts, including Analysts.
- A-21 Roadmap durations are placeholders for ordering, not estimates.
- A-22 UI component catalogue as an internal `/dev/ui` page rather than Storybook, to avoid an extra toolchain.

## How to approve

Reply "approved" (or with changes) in the project thread. After approval, the next step is Phase 1: connect or create the GitHub repository, inspect the dev machine, and build the local foundation. These files move into the repo as `docs/*.md` and `CLAUDE.md` unchanged.
