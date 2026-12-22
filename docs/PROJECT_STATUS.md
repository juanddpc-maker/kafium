# Project status

## Current phase: 1 — Local foundation (in review)

Phase 0 planning pack approved by the owner on 2026-12-21 (answers to Q-1…Q-8 in [PHASE0_README.md](PHASE0_README.md)).

### Phase 1 backlog (docs/BACKLOG.md)

| ID | Item | State |
|---|---|---|
| F-1 | Monorepo scaffold (pnpm workspaces, frontend, backend, packages) | Done (`packages/ui` and `packages/config` deferred until shared code exists) |
| F-2 | compose.yaml: Postgres 17 + Mailpit, healthchecks, named volume | Done |
| F-3 | API skeleton: settings, JSON logging with redaction, request id, problem+json, `/health`, `/ready`, `/docs` | Done |
| F-4 | DB config modes + safety rules | Done (unit-tested) |
| F-5 | Migration runner + first migrations | Done: 0001 schemas/grants, 0002 context functions + RLS helper, 0003 tenants/settings/branding/branches |
| F-6 | DB role bootstrap (`kafium_owner`, `kafium_app`) | Done |
| F-7 | Storage port + LocalStorageProvider (signed private URLs) | Done. SupabaseStorageProvider written but **not yet tested** against a real project |
| F-8 | Email port + SMTP → Mailpit | Done |
| F-9 | Next.js skeleton: Tailwind v4, shadcn/ui, next-intl es-MX/en-US, tokens, light/dark, `/api` rewrite | Done |
| F-10 | Path-based tenant routing (`/control`, `/t/[slug]/…`) + `proxy.ts` for subdomains | Done |
| F-11 | Scripts (ps1 + cross-platform) | Done |
| F-12 | Idempotent dev seed: Casa Café (Centro, Otay), Café Origen (Principal) | Done (structure only; accounts arrive with login) |
| F-13 | Test foundation: pytest (real Postgres), Vitest, Playwright | Done (pgTAP replaced by pytest-as-`kafium_app`, ADR-011) |
| F-14 | GitHub Actions CI | Workflow written (`.github/workflows/ci.yml`), first run happens on push |
| F-15 | OpenAPI → `packages/types` | Not started (next) |
| Q-8 / I-1…I-4 | Minimal login inside Phase 1 | Done (ADR-016): staff login per cafeteria, Kafium Control login, sessions, refresh rotation, CSRF, lockout, permissions. MFA and per-IP throttle deferred |
| UX | Customer view (menu, Club) separated from the staff area (sidebar, needs login) | Done |
| E-1 | Entrega 1 (ADR-017): categories + products CRUD (`/t/[slug]/products`), public menu with prices, migration 0005, permissions `catalog.read`/`catalog.write` | Done, branch `phase-1-flow` |
| E-2 | Entrega 2: POS sale (cash/card recorded, Idempotency-Key, price snapshots), kitchen board PENDING → PREPARING → READY → COMPLETED (5 s polling), today's sales on the dashboard; migration 0006, permission `orders.read`, demo user `barista` | Done, branch `phase-1-sell` |
| E-3 | Entrega 3: customers (per cafeteria), card with QR + secret card link (hash stored, #fragment, POST lookup), Club stamps ledger (append-only, balance ≥ 0), earn/redeem at the POS, manual adjust (`loyalty.adjust`), Club rules; migration 0007 | Done, branch `phase-1-club` |
| E-4 | Sizes and extras: modifier groups (single/multiple, required, max) with options and price deltas, linked per product; POS chooser with defaults, server-side pricing, snapshots per order item (append-only, in menu order); shown in kitchen, dashboard and customer menu; migration 0008 | Done, branch `phase-1-options` |
| E-4b | POS: note per drink (quick chips + free text, shown in Cocina; migration 0009), customer search ignores accents and word order and matches the start of the card code, suggestions while typing; demo milk "Entera" | Done, branch `phase-1-pos`. Customer-first POS redesign waits for the owner's OK on the mockup |
| S-1 | Configuración (ADR-018): trading name, taglines, time zone, colours with live preview, branches (add, rename, close; last open branch protected), staff accounts (add, role, reset password, disable; owner-only rules; sessions end on change); permission `settings.manage`, migration 0010 | Done, branch `phase-1-settings` |
| R-1 | Reportes: sales by business date (today / 7 / 30 days / month, one or all branches): totals, by day (bar chart), hour, product, payment method, sizes/extras. Corte de caja per branch: open with float, live expected cash, close once with counted cash (difference frozen; Idempotency-Key; one open drawer per branch; closed sessions final by trigger); permission `cash.manage` (cashiers + managers), migration 0011 | Done, branch `phase-1-reports` |
| I-1 | Inventario básico: supplies per cafeteria (unit, warn-below minimum), stock per branch = sum of an append-only movement ledger (receipt with unit cost, waste with reason, physical count storing the counted quantity and computed delta), Idempotency-Key on every movement, low-stock filter; permissions `inventory.read` (incl. barista) / `inventory.write`; demo supplies with opening stock; migration 0012. Recipe-based deduction on sale is not built yet | Done, branch `phase-1-stock` |
| P-1 | POS customer panel: after picking a Club customer (scan/code/name/mobile) the POS shows stamps, visits, total spent, average ticket, last visit, favourites (tap to add) and the last 5 orders with options and notes; "Repetir" refills the cart at today's prices and skips archived products/options with a notice. `GET /pos/customers/{id}/activity` (pos.access, RLS-scoped) | Done, branch `phase-1-pos-customer` |
| V-1 | Sizes with their own price per product (`product_variants`, A-10, migration 0013): owner types the price of each size on the product (blank = not sold in that size; sizes used by other products are offered); POS size picker; order lines snapshot `variant_id` + `variant_name_snapshot`; customer menu lists each size's price; kitchen shows the size; Reportes splits products by size; repeat-order keeps the size. Shared groups stay for milk/syrups/extras. Demo Casa Café now uses 12 oz/16 oz sizes; the old shared "Tamaño" demo group is retired by the seed | Done, branch `phase-1-size-prices` |
| G-1 | Assign a milk/syrup/extras group to many drinks at once: "Bebidas" picker on each group (per drink, whole category, all/none) via `PUT /catalog/modifier-groups/{id}/products`; a group on no drink shows "No sale en caja" | Done, branch `phase-1-group-products` |
| R-2 | Reportes → Clientes (`GET /reports/customers`, needs `orders.read` + `customers.read`): Club sales and share of all sales, buyers, new vs returning, top 50 by spend or visits with avg ticket, monthly average (months active in the period), visits/month, last visit, usual order, stamps; customers away 30+ days; CSV export | Done, branch `phase-1-customer-report` |
| O-1 | Pedidos (`GET /orders`, `GET /orders/{id}`; `orders.read` any date, `pos.access` alone = today only): search by number, amount, customer name/code or name on the cup; filters date, branch, status, payment; detail with lines (size, options, note), discount/reward, payment, received, change, who charged, status timeline with who did each step. Links from the POS done screen and the customer's last orders. Read-only | Done, branch `phase-1-order-history` |
| R-2b | Reportes → Productos más vendidos: Gráfica/Tabla toggle (remembered per device); chart = top 10 by amount as ranked bars with units, plus best seller, units sold and top-3 share. CSV export neutralises formula-like cells (R-5) | Done, branch `phase-1-top-products-chart` |
| R-3b | Reportes → Cortes de caja anteriores: list by period (30 días / este mes / año pasado / fechas), branch and "solo con diferencia", totals, CSV, detail with the orders paid in the shift. Owner/admin (`orders.read`); read-only, a closed corte is never edited | Done, branch `phase-1-cash-history` |
| R-3c | Corrections to a closed corte: append-only `cash_corrections` (migration 0014, forced RLS, isolation test), permission `cash.correct` (owner/administrator, sensitive), Idempotency-Key; corrected difference shown in list, detail and CSV | Done, branch `phase-1-cash-history` |
| O-1/O-2 (simple) | Orders from the customer's link, pay at pickup (ADR-019, migration 0015): public order + tracking, POS charge/cancel, kitchen guard, settings switch; sales count once paid | Done, branch `phase-1-online-orders` |
| T-3/T-5/T-6 | Kafium Control cafeteria CRUD: create (tenant, settings, branding, first branch, system roles, owner with one-time temporary password), rename, suspend/reactivate, archive (slug typed back)/restore, owner/admin password reset; append-only `platform_audit_log` (migration 0016, platform-scope RLS) | Done, branch `phase-1-control-tenants` |
| T-4 (slug) | Change a cafeteria address from Kafium Control; old slug kept in `tenant_slug_aliases` (platform RLS) and answered with `tenant.moved` + `X-Kafium-Tenant-Slug`; web redirects to the same page under the new address | Done, branch `phase-1-control-tenants` |
| T-5 (people) | Kafium Control manages owners/administrators: add (one-time temporary password), rename, owner⇄administrator, deactivate/reactivate (sessions revoked; last active owner protected), audited | Done, branch `phase-1-control-tenants` |
| Branch address | Branch address/phone/map pin (existing `branches.address` jsonb + `phone`, no migration); state suggests time zone; Leaflet + OpenStreetMap tiles (free, attribution; heavy production traffic would need a tile provider); customer menu and order tracker show address, map, directions and call links | Done, branch `phase-1-control-tenants` |
| L-3b | Redeemed full cards per customer: POS panel ("Canjes", last date on hover), customer detail, the customer's card page, and Reportes → Clientes (column, CSV, period total). Pedidos shows the branch when listing all branches (each branch numbers its own orders) | Done, branch `phase-1-redeemed-cards` |
| L-5b | Customer habits (`GET /orders/customer-habits/{id}`, customers.read): orders by weekday, by part of day (morning <12, afternoon 12-18, evening 18+, cafeteria time zone) and per month (last 12), with a one-line summary ("Suele venir los sábados por la mañana") in a window (double click a customer, or the "Cuándo viene" button) and in the POS panel; only a clear habit (3+ orders, a single top value) is named | Done, branch `phase-1-customer-habits` |
| UX | Unfinished sections stay visible with "Entrega N" / "Después" badges and a page describing what they will do | Done |

### Last verified test run (2026-12-21, Linux container, Docker 29, Node 22, Python 3.13)

`python scripts/kafium_dev.py test` — all passed:

- ruff lint + format (API and scripts)
- pytest: 277 passed (incl. sizes/extras pricing and validation, catalog and orders: server-side pricing, idempotent sale, cross-tenant isolation, append-only lines/payments/history, forward-only kitchen flow)
- ESLint + colour-token check, `tsc` typecheck
- Vitest: 50 passed
- Playwright: 39 passed (system Chrome via `PLAYWRIGHT_CHANNEL=chrome`), incl. product CRUD → menu, sell → kitchen → dashboard, enrol → card → earn → redeem, and size/extras → kitchen

Also verified by hand: setup from scratch (no `.env`, no volume), setup run twice (no duplicates, no data loss), data persists across stop/start, reset refuses without typed confirmation, port conflict reported with fix, `APP_ENV=production` refuses `DATABASE_MODE=local`.

Owner's Windows PC (2026-12-21, before login): setup, 74 API + 21 web + 8 e2e tests passed.

**Not yet verified:** the login build on the owner's Windows PC; the optional API container (`docker compose --profile containers`) build, which failed in the build sandbox only because of its HTTPS proxy.

### Next

1. Owner runs Entrega 3 on the PC (`phase-1-club`) and says what to keep, change or remove.
2. Next slices: sizes/extras, settings, reports + cash close, basic stock.
3. Known simplifications: no modifiers/sizes, cancellations, refunds, cash sessions or receipts yet; kitchen polls every 5 s (SSE later); IVA fixed at 16 % included; no camera QR scanning in the POS yet (USB scanners type the code).
4. F-15 OpenAPI types; design system doc (brief §3.3) before Phase 3 UI.
