# Kafium — Tenant isolation and Row Level Security (Phase 0 proposal)

Status: **APPROVED by owner 2026-12-21** · Date: 2026-12-21

Goal (brief §4, §9, §44): shared infrastructure, independent businesses. A bug in any one layer must not be enough to leak one cafeteria's data to another.

---

## 1. Four layers of isolation

| Layer | What it does | Fails safe how |
|---|---|---|
| **1. Tenant resolution** | Tenant comes from host/path, resolved server-side (`ARCHITECTURE.md` §3). Client-sent `tenant_id` is never trusted. | Unknown tenant → 404 |
| **2. Authentication scope** | Session row and access token carry `scope` + `tenant_id`; must equal resolved tenant. Platform tokens are invalid on tenant routes and vice versa. | Mismatch → 401 |
| **3. Authorization (API)** | Permission checks per endpoint, branch membership checks, ownership checks for customers (own orders, own card). All queries filter by `tenant_id` explicitly in repositories. | Missing permission → 403; not-owned → 404 (avoid IDOR enumeration) |
| **4. Database** | Composite tenant FKs + RLS with `FORCE ROW LEVEL SECURITY`, runtime role without `BYPASSRLS`, default deny when no context set. | No context → zero rows; wrong tenant insert → policy violation |

Layer 3 is the primary control; layer 4 is defence in depth and must still hold if a repository forgets a `WHERE tenant_id`.

---

## 2. Database roles

| Role | Login | Owns tables | BYPASSRLS | Used by |
|---|---|---|---|---|
| `kafium_owner` | yes (CI / admin only) | **yes** | no (owner; RLS forced anyway) | migrations |
| `kafium_app` | yes | no | **no** | FastAPI runtime, all requests |
| `kafium_jobs` | yes | no | no | cron jobs (same RLS; sets context per tenant it iterates) |
| `kafium_readonly` | yes | no | no | ad-hoc support queries, gated by grants (optional, later) |

- `kafium_app` gets `USAGE` on `kafium`, `SELECT/INSERT/UPDATE/DELETE` on tables it needs, **no** `UPDATE/DELETE` on ledgers, `EXECUTE` on specific `kafium_private` functions, nothing on `kafium_meta` except `SELECT` (for `/ready`).
- No role used at runtime is a superuser, table owner, or `postgres`. On Supabase, `postgres` and `service_role` bypass RLS and are **never** used by the API.
- Supabase hygiene: tables live in `kafium` schema which is **not** in the Data API "exposed schemas"; `REVOKE ALL ON SCHEMA kafium FROM anon, authenticated, public`. The browser never receives the Supabase anon key for data access (it is not needed at all).
- Role creation is environment bootstrap (a one-off script with passwords from the secret store), not a migration, because Supabase and local Docker differ in who may `CREATE ROLE`. Migrations reference role names only. **[A-15]**

---

## 3. Request context: transaction-local settings

Context is carried in custom GUCs set with `set_config(name, value, is_local => true)`, which lasts only until the end of the current transaction. This is safe with Supabase's transaction-mode pooler and with SQLAlchemy's pool: when the transaction ends, the values are gone.

| Setting | Values |
|---|---|
| `app.scope` | `tenant`, `platform`, `public`, `auth`, `system` |
| `app.tenant_id` | UUID or empty |
| `app.actor_id` | tenant_user / platform_user / device UUID |
| `app.actor_type` | `TENANT_USER`, `PLATFORM_USER`, `DEVICE`, `CUSTOMER`, `ANON`, `SYSTEM` |
| `app.customer_id` | set when the actor is a logged-in customer |
| `app.grant_id` | support access grant in use, if any |

Helper functions (in `kafium_private`, `STABLE`, `PARALLEL SAFE`):

```sql
CREATE FUNCTION kafium_private.current_tenant_id() RETURNS uuid
LANGUAGE sql STABLE AS $$
  SELECT NULLIF(current_setting('app.tenant_id', true), '')::uuid
$$;

CREATE FUNCTION kafium_private.current_scope() RETURNS text
LANGUAGE sql STABLE AS $$
  SELECT COALESCE(NULLIF(current_setting('app.scope', true), ''), 'none')
$$;
```

FastAPI sets them **as the first statement of every transaction**:

```python
# app/core/db.py (sketch, not final code)
async with session.begin():
    await session.execute(
        text("SELECT set_config('app.scope', :scope, true),"
             "       set_config('app.tenant_id', :tid, true),"
             "       set_config('app.actor_id', :aid, true),"
             "       set_config('app.actor_type', :atype, true)"),
        ctx.as_params(),
    )
    ...  # all work in this transaction
```

Rules:
- One request = one transaction by default (unit of work). Endpoints that need several transactions call the context setter again for each; a helper `tenant_tx(ctx)` is the only way to open a transaction, enforced by a lint rule / code review.
- `SET` (session-level) is forbidden; only `set_config(..., true)`.
- A pool `checkout`/`reset` hook runs `RESET ALL` defensively (belt and braces) where the pooler allows it.
- Test: two concurrent requests for tenants A and B forced onto one connection (pool size 1) must each see only their own rows; a query after a transaction ends must see zero tenant rows.

---

## 4. Policies

### 4.1 Standard tenant table

Every table with `tenant_id` gets the same template (generated by a SQL helper in migrations so it can't be forgotten):

```sql
ALTER TABLE kafium.products ENABLE ROW LEVEL SECURITY;
ALTER TABLE kafium.products FORCE ROW LEVEL SECURITY;

CREATE POLICY tenant_isolation ON kafium.products
  AS PERMISSIVE FOR ALL TO kafium_app, kafium_jobs
  USING      (kafium_private.current_scope() IN ('tenant','system')
              AND tenant_id = kafium_private.current_tenant_id())
  WITH CHECK (kafium_private.current_scope() IN ('tenant','system')
              AND tenant_id = kafium_private.current_tenant_id());
```

- No context → `current_tenant_id()` is NULL → `tenant_id = NULL` is never true → **default deny**.
- `WITH CHECK` stops writing a row for another tenant even if the API computed the wrong `tenant_id`.
- `system` scope is for jobs and still requires a tenant id: jobs iterate tenants and set context per tenant.

### 4.2 Public (unauthenticated) reads

Menu, collections, branches and hours are readable without login, but still only for the resolved tenant:

```sql
CREATE POLICY public_menu_read ON kafium.products
  AS PERMISSIVE FOR SELECT TO kafium_app
  USING (kafium_private.current_scope() = 'public'
         AND tenant_id = kafium_private.current_tenant_id()
         AND is_active AND archived_at IS NULL);
```

Public policies exist only on the tables the menu needs (categories, products, variants, modifier groups, modifiers, branch settings, product media, collections and their joins, branches, hours, branding, ordering settings). Customers, orders, loyalty and identity tables have **no** public policy. Guest order tracking goes through a `SECURITY DEFINER` function `kafium_private.track_guest_order(tenant_id, token)` that returns a fixed, minimal column set.

### 4.3 Customer self-access (extra restriction)

For tables holding customer-private data, a **restrictive** policy narrows access when the actor is a customer:

```sql
CREATE POLICY customer_own_rows ON kafium.orders
  AS RESTRICTIVE FOR SELECT TO kafium_app
  USING (current_setting('app.actor_type', true) <> 'CUSTOMER'
         OR customer_id = NULLIF(current_setting('app.customer_id', true),'')::uuid);
```

Applied to `orders`, `order_items` (through `customer_id` denormalised onto items **[A-16]**), `loyalty_accounts`, `loyalty_transactions`, `customer_qr_identifiers`, `customer_favorites`, `customers`. Staff permissions (which staff can see which customer) stay in the API, because RBAC rules change and are complex; RLS only guarantees tenant boundary + customer-own-data.

### 4.4 Platform tables

`plans`, `platform_users`, `platform_roles`, `support_access_grants`, `subscriptions`, `tenant_domains`, `tenants`:

```sql
CREATE POLICY platform_only ON kafium.platform_users
  FOR ALL TO kafium_app
  USING (kafium_private.current_scope() = 'platform')
  WITH CHECK (kafium_private.current_scope() = 'platform');
```

`tenants`, `tenant_settings`, `tenant_branding`, `subscriptions` additionally allow `SELECT` of the tenant's **own** row in `tenant`/`public` scope (`id = current_tenant_id()`), so the admin can read its settings.

Tenant resolution happens **before** any context exists, so it uses:

```sql
CREATE FUNCTION kafium_private.resolve_tenant(p_slug text)
RETURNS TABLE (id uuid, slug text, status text)
LANGUAGE sql STABLE SECURITY DEFINER SET search_path = '' AS $$
  SELECT t.id, t.slug, t.status FROM kafium.tenants t WHERE t.slug = lower(p_slug)
$$;
REVOKE ALL ON FUNCTION kafium_private.resolve_tenant(text) FROM public;
GRANT EXECUTE ON FUNCTION kafium_private.resolve_tenant(text) TO kafium_app;
```

(owned by `kafium_owner`; returns no business data.)

### 4.5 Shared and cross-scope tables

| Table | Policy |
|---|---|
| `permissions`, global `units_of_measure` | `SELECT` for any scope; writes only by migrations |
| `tenant_users`, `employee_pins`, `registered_devices` | Tenant policy, plus an `auth`-scope policy (see below) |
| `user_sessions`, `refresh_tokens`, `user_mfa`, `auth_tokens`, `login_attempts` | `auth`-scope policy for the resolved tenant, plus two policies: `scope='platform' AND row.scope='PLATFORM'`; `scope='tenant' AND row.scope='TENANT' AND tenant_id = current_tenant_id()` |
| `audit_logs` | Insert in any authenticated scope for own tenant; select: platform scope (all, for super admin/audit permission) or tenant scope (own tenant) |
| `files` | Tenant rows by tenant policy; `tenant_id IS NULL` (platform assets) readable by all, writable by platform scope |

**`auth` scope.** Login, refresh, password reset, invitation acceptance and PIN login run before an actor is known. They use `app.scope='auth'` with the resolved `tenant_id` (or no tenant for platform login). Only identity tables have `auth`-scope policies, so an unauthenticated request can never read catalog, orders or customers, even through a bug in the login code.

### 4.6 Platform support access to tenant data

Brief §9: explicit, limited, audited.

1. Support user requests access in Kafium Control with reason + ticket ref; a Super Admin approves (or tenant owner, see **[Q-3]**). Row in `support_access_grants` with `expires_at` ≤ 8 h.
2. While the grant is active, Control shows an "Enter tenant as support" action. The API creates a **separate** short session (`scope = TENANT`, `actor_type = PLATFORM_USER`, `grant_id`), max 1 h, MFA-fresh required.
3. API sets `app.scope='tenant'`, `app.tenant_id`, `app.grant_id`. The tenant RLS policies then apply normally. Write operations are blocked by the API unless grant `scope = READ_WRITE`.
4. Every request under a grant writes an `audit_logs` row with `on_behalf_via_grant_id`. Tenant owners see support access in their audit view.
5. Platform analytics (usage counts across tenants) never read tenant rows directly: they use `SECURITY DEFINER` aggregate functions returning counts only (`kafium_private.platform_usage_summary()`), callable only in platform scope.

---

## 5. Composite foreign keys (structural isolation)

```sql
CREATE TABLE kafium.products (
  id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  tenant_id uuid NOT NULL REFERENCES kafium.tenants(id),
  category_id uuid NOT NULL,
  ...,
  UNIQUE (tenant_id, id),
  FOREIGN KEY (tenant_id, category_id) REFERENCES kafium.categories (tenant_id, id)
);
```

Even a migration script running as owner cannot link Casa Café's order to Café Origen's product. This is cheap and catches bugs RLS would not (RLS checks the row's own `tenant_id`, not its references).

---

## 6. Storage isolation

- Paths: `tenants/{tenant_id}/{area}/{entity_id}/{file_id}.{ext}`; `{tenant_id}` is taken from the resolved context, never from the client.
- Two buckets: `kafium-public` (menu images, logos, collection banners: served directly/CDN) and `kafium-private` (avatars, report exports, receipts: only via API-issued signed URLs, 5-minute expiry, after a permission check).
- Locally, `LocalStorageProvider` mirrors this with `./data/storage/public` (served by the API under `/media/public/...`) and `./data/storage/private` (served only through `/api/v1/t/{slug}/files/{id}/download?sig=...`). Private files are never under a statically served directory.
- Supabase Storage is accessed only from the backend with the secret key. Storage RLS (`storage.objects`) stays default-deny because no browser client uses Supabase Storage directly.
- Uploads: content-type sniffing, size limits per plan, images re-encoded (Pillow) to strip metadata, SVG only for logos and sanitised (or rasterised) **[A-17]**.

---

## 7. Realtime isolation

- SSE endpoint `GET /api/v1/t/{slug}/stream?ticket=...`. Ticket = 256-bit random, stored hashed with `(tenant_id, actor, channels, expires_at = now()+60s)`, single use, issued by an authenticated call.
- Channels are server-derived: kitchen device → `tenant:{id}:branch:{id}:kitchen`; customer → `tenant:{id}:customer:{id}:orders`; guest → `tenant:{id}:order:{id}` (from tracking token). Clients cannot name arbitrary channels.
- Event payloads are minimal (ids + statuses); the client refetches details through normal authorised endpoints.

---

## 8. Testing isolation (gate for every phase)

- **pgTAP** (`supabase/tests/`): for each table, as `kafium_app`: no context → 0 rows; tenant A context → only A rows; insert with B's `tenant_id` under A → error; customer actor sees only own rows; public scope sees only public tables.
- **Catalog check** in CI: query `pg_class` for every table in `kafium` → assert `relrowsecurity AND relforcerowsecurity` and ≥1 policy; assert `kafium_app` has no `BYPASSRLS` and owns nothing.
- **API isolation suite** (brief §38.3), seeded with Casa Café and Café Origen: every list/detail/update endpoint called with tenant A credentials against B's ids and B's slug → 401/403/404, never 200.
- **Pool leakage test** described in §3.
- **Token swap test**: A's cookies replayed against B's slug → 401.
