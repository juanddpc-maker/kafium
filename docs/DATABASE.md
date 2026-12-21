# Kafium — Database model and data dictionary (Phase 0 proposal)

Status: **APPROVED by owner 2026-12-21** · Date: 2026-12-21

The brief's §25 table list is treated as conceptual. This model keeps what is needed, merges what overlaps, and defers what the MVP does not use. Phase 1–2 tables have full column definitions; later-phase tables are defined to the level needed to approve the shape.

---

## 1. Conventions

| Rule | Detail |
|---|---|
| Schemas | `kafium` (all business tables), `kafium_private` (helper / security-definer functions, not granted to app except EXECUTE where listed), `kafium_meta` (migration ledger). Nothing in `public`. |
| Keys | `id UUID PRIMARY KEY DEFAULT gen_random_uuid()` (UUIDv7 generated in app is fine too **[A-4]**: better index locality; Postgres 18 has `uuidv7()`). |
| Tenant column | Every tenant-owned table has `tenant_id UUID NOT NULL` **directly** (no "through a relationship" exceptions: simpler RLS, cheaper policies). |
| Tenant-aware FKs | Every tenant table has `UNIQUE (tenant_id, id)`. Child FKs are composite: `FOREIGN KEY (tenant_id, product_id) REFERENCES kafium.products (tenant_id, id)`. A row can never point at another tenant's row, even with RLS off. |
| Naming | snake_case, plural tables, `_id` FKs, `_at` timestamps, `_minor` money, `is_` booleans, enums as `TEXT` + `CHECK` (easier to evolve than PG enums). |
| Time | `TIMESTAMPTZ`, stored UTC. Business-local concepts (business day, hours) use branch `time_zone` (IANA name). |
| Money | `BIGINT` minor units (centavos), `CHECK (x >= 0)` where meaningful. Currency is per tenant (`tenant_settings.currency`, default `MXN`) and snapshotted on orders. |
| Quantities | `NUMERIC(14,4)` for ingredient quantities; `INTEGER` for item counts and stamps. |
| Audit fields | `created_at`, `updated_at` (trigger), `created_by`, `updated_by` (actor UUID, nullable). Ledgers have only `created_at`/`created_by`. |
| Soft delete | `archived_at TIMESTAMPTZ NULL` for catalog/config entities. Never on ledgers or orders. Uniqueness constraints are partial: `WHERE archived_at IS NULL`. |
| Append-only | `loyalty_transactions`, `inventory_movements`, `cash_movements`, `order_status_history`, `audit_logs`: `UPDATE`/`DELETE` revoked from `kafium_app` + trigger that raises. |
| Normalised identifiers | `username_normalized = lower(nfkc(trim(username)))`, `email_normalized = lower(trim(email))`, computed in the API and checked by `CHECK (username_normalized = lower(username_normalized))`. |
| Versioning | Editable config rows carry `version INTEGER NOT NULL DEFAULT 1` for optimistic locking. |

---

## 2. ERD

Split by domain for readability. Columns shown are the important ones; `tenant_id`, timestamps and audit fields are omitted from boxes unless relevant.

### 2.1 Platform and tenancy

```mermaid
erDiagram
  platform_users ||--o{ platform_user_roles : has
  platform_roles ||--o{ platform_user_roles : grants
  platform_users ||--o{ support_access_grants : requests
  tenants ||--|| tenant_settings : has
  tenants ||--|| tenant_branding : has
  tenants ||--o{ tenant_domains : has
  tenants ||--o{ subscriptions : has
  plans ||--o{ subscriptions : "priced by"
  plans ||--o{ plan_entitlements : includes
  tenants ||--o{ tenant_feature_overrides : has
  tenants ||--o{ branches : has
  branches ||--o{ business_hours : has
  tenants ||--o{ support_access_grants : "accessed via"

  tenants {
    uuid id PK
    text slug UK "lowercase, 3-40 chars"
    text legal_name
    text commercial_name
    text status "PENDING ACTIVE SUSPENDED ARCHIVED"
  }
  platform_users {
    uuid id PK
    text username_normalized UK
    text email_normalized UK
    text password_hash
    text status
  }
  branches {
    uuid id PK
    uuid tenant_id FK
    text code "unique per tenant"
    text name
    text time_zone
    text status
  }
  subscriptions {
    uuid id PK
    uuid tenant_id FK
    uuid plan_id FK
    text status "TRIAL ACTIVE PAST_DUE GRACE SUSPENDED CANCELLED"
    timestamptz current_period_end
  }
  support_access_grants {
    uuid id PK
    uuid tenant_id FK
    uuid platform_user_id FK
    text scope "READ or READ_WRITE"
    text reason
    timestamptz expires_at
  }
```

### 2.2 Identity and access (tenant scope)

```mermaid
erDiagram
  tenants ||--o{ tenant_users : owns
  tenant_users ||--o{ tenant_user_roles : has
  roles ||--o{ tenant_user_roles : grants
  roles ||--o{ role_permissions : contains
  permissions ||--o{ role_permissions : "is in"
  tenant_users ||--o{ branch_memberships : "works at"
  branches ||--o{ branch_memberships : staffs
  tenant_users ||--o| employee_pins : has
  tenant_users ||--o| user_mfa : has
  tenant_users ||--o{ invitations : "accepts"
  branches ||--o{ registered_devices : hosts
  tenant_users ||--o| customers : "is profile of"

  tenant_users {
    uuid id PK
    uuid tenant_id FK
    text kind "STAFF or CUSTOMER"
    text username_normalized "UK per tenant"
    text email_normalized "UK per tenant, nullable"
    bool email_verified
    text password_hash "nullable for PIN-only staff"
    text status "INVITED ACTIVE LOCKED DISABLED"
  }
  roles {
    uuid id PK
    uuid tenant_id FK
    text key "owner, administrator, custom..."
    bool is_system
  }
  permissions {
    text code PK "catalog.product.write"
    text scope "PLATFORM or TENANT"
  }
  branch_memberships {
    uuid tenant_id FK
    uuid tenant_user_id FK
    uuid branch_id FK
  }
  registered_devices {
    uuid id PK
    uuid tenant_id FK
    uuid branch_id FK
    text kind "POS KITCHEN"
    text secret_hash
    text status "PENDING ACTIVE REVOKED"
  }
```

Sessions, tokens and attempts (shared by both scopes, discriminated by `scope`):

```mermaid
erDiagram
  user_sessions ||--o{ refresh_tokens : "rotates"
  registered_devices ||--o{ user_sessions : "PIN sessions on"
  user_sessions {
    uuid id PK
    text scope "PLATFORM or TENANT"
    uuid tenant_id "null for PLATFORM"
    uuid user_id "platform_users or tenant_users"
    text auth_method "PASSWORD PIN"
    uuid device_id FK "nullable"
    bool mfa_satisfied
    timestamptz expires_at
    timestamptz idle_expires_at
    timestamptz revoked_at
  }
  refresh_tokens {
    uuid id PK
    uuid session_id FK
    bytea token_hash UK
    timestamptz used_at
    uuid replaced_by_id
  }
  auth_tokens {
    uuid id PK
    text purpose "PASSWORD_RESET EMAIL_VERIFY INVITATION"
    text scope
    uuid tenant_id
    uuid user_id
    bytea token_hash UK
    timestamptz expires_at
    timestamptz consumed_at
  }
  login_attempts {
    uuid id PK
    text scope
    uuid tenant_id
    text identifier_hash
    inet ip
    bool success
  }
```

### 2.3 Catalog, pricing and seasons

```mermaid
erDiagram
  categories ||--o{ products : groups
  products ||--o{ product_variants : has
  products ||--o{ product_media : shows
  files ||--o{ product_media : "is"
  products ||--o{ product_modifier_groups : uses
  modifier_groups ||--o{ product_modifier_groups : "applies to"
  modifier_groups ||--o{ modifiers : contains
  branches ||--o{ branch_product_settings : overrides
  products ||--o{ branch_product_settings : "is overridden"
  modifiers ||--o{ branch_modifier_settings : "is overridden"
  seasonal_collections ||--o{ seasonal_collection_products : lists
  products ||--o{ seasonal_collection_products : "featured in"
  seasonal_collections ||--o{ seasonal_collection_branches : "limited to"
  promotions ||--o{ promotion_targets : targets

  products {
    uuid id PK
    uuid category_id FK
    text sku "UK per tenant, nullable"
    text barcode
    jsonb name_i18n "es-MX, en-US"
    bigint base_price_minor
    text tax_code
    text lifecycle "PERMANENT or SEASONAL_EXCLUSIVE"
    bool is_active
    bool is_loyalty_eligible
    text_array channels "POS ONLINE TABLE_QR MENU"
  }
  product_variants {
    uuid id PK
    uuid product_id FK
    jsonb name_i18n
    bigint price_delta_minor
    bool is_default
  }
  modifier_groups {
    uuid id PK
    jsonb name_i18n
    text selection "SINGLE MULTI"
    int min_select
    int max_select
  }
  modifiers {
    uuid id PK
    uuid modifier_group_id FK
    jsonb name_i18n
    bigint price_minor
    int max_quantity
    bool is_default
  }
  branch_product_settings {
    uuid branch_id FK
    uuid product_id FK
    uuid variant_id "nullable"
    bigint price_minor "nullable override"
    bool is_available
    bool is_sold_out
  }
  seasonal_collections {
    uuid id PK
    text slug "UK per tenant"
    text status "DRAFT SCHEDULED ACTIVE PAUSED EXPIRED ARCHIVED"
    timestamptz starts_at
    timestamptz ends_at
    int priority
  }
  seasonal_collection_products {
    uuid collection_id FK
    uuid product_id FK
    uuid variant_id "nullable"
    bigint seasonal_price_minor "nullable"
    int display_order
    bool is_featured
  }
```

### 2.4 Orders, POS and payments

```mermaid
erDiagram
  branches ||--o{ orders : receives
  customers ||--o{ orders : places
  cash_sessions ||--o{ orders : "rings up"
  orders ||--o{ order_items : contains
  order_items ||--o{ order_item_modifiers : "customised by"
  orders ||--o{ payments : "paid by"
  orders ||--o{ refunds : "refunded by"
  refunds ||--o{ refund_items : lists
  order_items ||--o{ refund_items : "refunded in"
  orders ||--o{ order_status_history : logs
  orders ||--o| receipts : issues
  branches ||--o{ cash_registers : has
  cash_registers ||--o{ cash_sessions : opens
  cash_sessions ||--o{ cash_movements : records

  orders {
    uuid id PK
    uuid branch_id FK
    text order_number "per branch per business day"
    text source "POS ONLINE TABLE_QR ADMIN"
    text fulfillment_type "DINE_IN TAKEAWAY PICKUP SCHEDULED_PICKUP"
    text order_status "OPEN PLACED ACCEPTED COMPLETED CANCELLED"
    text payment_status "UNPAID PARTIALLY_PAID PAID PARTIALLY_REFUNDED REFUNDED"
    text fulfillment_status "PENDING CONFIRMED PREPARING READY COMPLETED CANCELLED"
    uuid customer_id "nullable"
    uuid created_by_user_id "actual employee"
    bigint total_minor
    text currency
    uuid idempotency_key "UK per tenant"
  }
  order_items {
    uuid id PK
    uuid order_id FK
    uuid product_id FK
    uuid variant_id
    text product_name_snapshot
    text variant_name_snapshot
    int quantity
    bigint unit_price_minor
    bigint line_total_minor
    bool is_loyalty_reward
    uuid seasonal_collection_id "single attribution"
    uuid recipe_version_id
  }
  payments {
    uuid id PK
    uuid order_id FK
    text method_code
    bigint amount_minor
    bigint tip_minor
    text status "PENDING CONFIRMED VOIDED"
  }
  cash_sessions {
    uuid id PK
    uuid cash_register_id FK
    uuid opened_by
    bigint opening_float_minor
    bigint counted_close_minor
    text status "OPEN CLOSED"
  }
```

### 2.5 Customers and loyalty (Club)

```mermaid
erDiagram
  customers ||--o{ customer_qr_identifiers : "identified by"
  customers ||--o{ customer_consents : gives
  customers ||--o{ customer_favorites : saves
  customers ||--o| customer_preference_metrics : "summarised by"
  loyalty_programs ||--o{ loyalty_program_targets : "eligible/reward items"
  loyalty_programs ||--o{ loyalty_accounts : has
  customers ||--o{ loyalty_accounts : holds
  loyalty_accounts ||--o{ loyalty_transactions : "ledger of"
  loyalty_accounts ||--o{ reward_redemptions : redeems
  order_items ||--o{ loyalty_transactions : "earns from"

  customers {
    uuid id PK
    uuid tenant_user_id "nullable: guest or in-store enrolled"
    text display_name
    text phone_e164
    text email_normalized
    text customer_code "UK per tenant, human-readable"
  }
  customer_qr_identifiers {
    uuid id PK
    uuid customer_id FK
    bytea token_hash UK
    text status "ACTIVE REVOKED"
  }
  loyalty_programs {
    uuid id PK
    int stamps_required "default 10"
    bool extras_covered
    int stamp_expiry_days "nullable"
    text refund_policy
    text status
  }
  loyalty_accounts {
    uuid id PK
    uuid customer_id FK
    uuid program_id FK
    int stamp_balance
    int lifetime_earned
    int lifetime_redeemed_rewards
  }
  loyalty_transactions {
    uuid id PK
    uuid account_id FK
    text type "EARN REDEEM REFUND_REVERSAL REDEMPTION_REVERSAL MANUAL_ADJUSTMENT PROMOTION_BONUS EXPIRATION"
    int stamps "signed"
    uuid order_id
    uuid order_item_id
    uuid redemption_id
    uuid branch_id
    uuid actor_user_id
    uuid idempotency_key UK
    text reason
  }
```

### 2.6 Stock and recipes

```mermaid
erDiagram
  units_of_measure ||--o{ ingredients : "measured in"
  ingredients ||--o{ recipe_items : "used in"
  recipes ||--o{ recipe_versions : versions
  recipe_versions ||--o{ recipe_items : lists
  products ||--o| recipes : "made by"
  modifiers ||--o{ modifier_recipe_items : consumes
  ingredients ||--o{ inventory_movements : moves
  branches ||--o{ inventory_movements : "at"
  ingredients ||--o{ inventory_balances : "on hand"
  suppliers ||--o{ purchase_orders : supplies
  purchase_orders ||--o{ purchase_order_lines : lists

  inventory_movements {
    uuid id PK
    uuid branch_id FK
    uuid ingredient_id FK
    text type "RECEIPT SALE_CONSUMPTION REFUND_RETURN ADJUSTMENT WASTE TRANSFER_OUT TRANSFER_IN COUNT_CORRECTION"
    numeric quantity "signed, base unit"
    bigint unit_cost_minor
    text source_type
    uuid source_id
    uuid idempotency_key UK
  }
  inventory_balances {
    uuid branch_id FK
    uuid ingredient_id FK
    numeric on_hand
    bigint avg_cost_minor
  }
```

### 2.7 Platform infrastructure

`audit_logs`, `files`, `idempotency_keys`, `outbox_events`, `notifications`, `menu_qr_codes` (covers tenant, branch, table and collection QR via `kind`), `ordering_settings`, `pickup_time_slots`, `saved_report_filters`, `report_exports`. Defined in §4.

---

## 3. Merges and deviations from the brief's list

| Brief list | This model | Reason |
|---|---|---|
| `employees` + `tenant_users` + `employee_credentials` | `tenant_users (kind=STAFF)` + `employee_pins` | One credential store per tenant (brief §8.2 "centralize"); employee profile fields live on `tenant_users` |
| `password_reset_tokens`, `email_verification_tokens`, `invitations` tokens | `auth_tokens (purpose)` + `invitations` (business record: role, branch, inviter) | Same lifecycle (hash, expiry, single use) |
| `platform_roles` + `roles` | Kept separate | Platform and tenant scopes must never mix (brief §8.1) |
| `product_availability`, `branch_product_prices` | `branch_product_settings` | One row per (branch, product, variant?) carries price override, availability, sold-out |
| `modifier_price_overrides` | `branch_modifier_settings` | Same pattern for modifiers |
| `modifier_group_items` | `modifiers.modifier_group_id` | A modifier belongs to exactly one group **[A-5]**; reuse = duplicate the modifier |
| `seasonal_product_availability`, `seasonal_product_prices` | Columns on `seasonal_collection_products` | Availability = collection window × product link; one price per link |
| `seasonal_collection_channels`, `_translations`, `_media`, `_qr_codes` | `channels TEXT[]` + `*_i18n JSONB` on the collection; media via `files`; QR via `menu_qr_codes(kind=COLLECTION)` | Fewer tables, no loss of capability |
| `table_qr_codes`, `menu_qr_codes` | `menu_qr_codes(kind: TENANT BRANCH TABLE COLLECTION)` | One opaque/revocable code mechanism |
| `loyalty_program_rules`, `_eligible_products`, `loyalty_reward_products` | Rule columns on `loyalty_programs` + `loyalty_program_targets(role: ELIGIBLE/REWARD/EXCLUDED, target: product/category/variant/branch)` | One flexible target table |
| `report_definitions` | Deferred | Reports are code-defined in MVP; definitions table arrives with the report builder (future) |
| `webhook_events` | Deferred to online payments phase | No webhooks in MVP |
| `customer_saved_orders` | `customer_favorites (kind: PRODUCT_CONFIG or ORDER)` | One favourites mechanism |
| (new) `support_access_grants` | Added | Brief §9: platform support access must be explicit, limited, audited |
| (new) `inventory_balances` | Added | Cached on-hand per branch×ingredient, maintained in the same transaction as the ledger insert |

Translations use `JSONB` maps (`{"es-MX": "...", "en-US": "..."}`) with a `CHECK (name_i18n ? 'es-MX')` so the default locale is always present **[A-6]**.

---

## 4. Data dictionary

### 4.1 Platform

**`tenants`** — one row per cafeteria/organization. Not RLS-tenant-scoped (it *is* the tenant); readable by platform scope and by the owning tenant (own row only).

| Column | Type | Null | Notes |
|---|---|---|---|
| id | uuid | no | PK |
| slug | text | no | `UNIQUE`, `CHECK (slug ~ '^[a-z0-9](?:[a-z0-9-]{1,38}[a-z0-9])$')`, reserved words blocked (`control`, `api`, `app`, `www`, `admin`) |
| legal_name / commercial_name | text | no | |
| status | text | no | `PENDING` (created, owner not activated), `ACTIVE`, `SUSPENDED`, `ARCHIVED` |
| suspended_reason | text | yes | |
| created_at / updated_at / created_by | | | platform user id |

**`tenant_settings`** (1:1) — `currency` (default `MXN`), `default_locale` (`es-MX`), `enabled_locales text[]`, `time_zone` (default `America/Mexico_City`; demo Casa Café uses `America/Tijuana` **[A-7]**), `prices_include_tax bool default true` **[A-8]**, `tax_rates jsonb` (e.g. IVA 16%, border-zone 8%), `rounding_mode`, `pos_settings jsonb`, `mfa_policy jsonb`.

**`tenant_branding`** (1:1) — `logo_file_id`, `favicon_file_id`, `color_primary/secondary/accent/background` (hex, `CHECK ~ '^#[0-9A-Fa-f]{6}$'`), `login_*`, `menu_*`, `card_*`, `receipt_*` (`jsonb`), `contact jsonb`, `social_links jsonb`.

**`tenant_domains`** — `hostname UNIQUE`, `kind (SUBDOMAIN|CUSTOM)`, `verified_at`, `is_primary`. Custom domains are future; the table exists so resolution logic is final from day one.

**`plans` / `plan_entitlements` / `subscriptions` / `tenant_feature_overrides`** — plans have `code`, `name`, no hardcoded prices (price fields optional, informational). Entitlements: `(plan_id, key, value jsonb)` e.g. `module.seasons=true`, `limit.branches=3`. Overrides per tenant win over plan. Subscription status machine: `TRIAL → ACTIVE → PAST_DUE → GRACE → SUSPENDED`, any → `CANCELLED`; never deletes data.

**`platform_users`** — `username`, `username_normalized UNIQUE`, `email_normalized UNIQUE`, `password_hash`, `status`, `mfa_required bool default true`, `last_login_at`. **`platform_roles`** (`SUPER_ADMIN`, `SUPPORT`, `ANALYST`), **`platform_user_roles`**, **`platform_role_permissions`** (to platform-scope `permissions`).

**`support_access_grants`** — `tenant_id`, `platform_user_id`, `scope (READ|READ_WRITE)`, `reason text not null`, `ticket_ref`, `approved_by` (super admin; or tenant owner if consent mode is chosen **[Q-3]**), `starts_at`, `expires_at` (`CHECK expires_at <= starts_at + interval '8 hours'`), `revoked_at`.

**`audit_logs`** (append-only) — `id`, `occurred_at`, `scope`, `tenant_id null`, `actor_type (PLATFORM_USER|TENANT_USER|DEVICE|SYSTEM)`, `actor_id`, `on_behalf_via_grant_id`, `action` (e.g. `auth.login.failed`, `order.refund.created`), `entity_type`, `entity_id`, `branch_id`, `ip inet`, `user_agent`, `request_id`, `data jsonb` (redacted diff). Partitioned by month later if volume requires.

### 4.2 Identity (tenant)

**`tenant_users`**

| Column | Type | Null | Notes |
|---|---|---|---|
| id, tenant_id | uuid | no | `UNIQUE (tenant_id, id)` |
| kind | text | no | `STAFF` or `CUSTOMER`. A person who is both staff and customer at the same cafe has two accounts **[A-9]** |
| username | text | no | as typed (display) |
| username_normalized | text | no | `UNIQUE (tenant_id, username_normalized)` |
| email / email_normalized | text | yes | `UNIQUE (tenant_id, email_normalized) WHERE email_normalized IS NOT NULL` |
| email_verified_at | timestamptz | yes | unverified email never grants access to an existing account |
| password_hash | text | yes | Argon2id PHC string. Null only for STAFF using invitation-pending or PIN-only roles |
| display_name, given_name, family_name, phone_e164 | text | yes | |
| locale | text | yes | |
| status | text | no | `INVITED`, `ACTIVE`, `LOCKED`, `DISABLED` |
| locked_until | timestamptz | yes | progressive lockout |
| password_changed_at, last_login_at | timestamptz | yes | |
| auth_version | integer | no | bumped on password change, disable, role change → invalidates cached auth |

**`roles`** — tenant-owned: `key`, `name_i18n`, `is_system` (system roles seeded at onboarding: owner, administrator, branch_manager, cashier, barista, inventory_manager, analyst, customer; `owner` and `customer` are not editable), `UNIQUE (tenant_id, key)`.

**`permissions`** — global catalog, seeded by migration, not tenant-owned: `code` PK (`catalog.product.write`, `pos.refund.create`, `pos.discount.override`, `reports.export`, ...), `scope`, `is_sensitive` (requires MFA-fresh session or supervisor approval), `description`.

**`role_permissions`** — `(tenant_id, role_id, permission_code)` PK.

**`tenant_user_roles`** — `(tenant_id, tenant_user_id, role_id)` PK; optional `branch_id` to scope a role to one branch.

**`branch_memberships`** — `(tenant_id, tenant_user_id, branch_id)` PK. Staff without a membership can only act in branches their role scope allows (owner/admin: all).

**`employee_pins`** — `tenant_id`, `tenant_user_id UNIQUE`, `pin_hash` (Argon2id over HMAC-SHA256(PIN_PEPPER, pin)), `failed_count`, `locked_until`, `rotated_at`.

**`user_mfa`** — `scope`, `tenant_id null`, `user_id`, `totp_secret_enc bytea` (AES-256-GCM, key `MFA_ENCRYPTION_KEY`), `confirmed_at`, `last_used_step bigint` (replay guard). **`mfa_recovery_codes`** — hashed codes, `used_at`.

**`invitations`** — `tenant_id`, `email_normalized`, `role_id`, `branch_ids uuid[]`, `invited_by`, `token_id → auth_tokens`, `status (PENDING ACCEPTED REVOKED EXPIRED)`.

**`registered_devices`** — `tenant_id`, `branch_id`, `kind (POS|KITCHEN)`, `name`, `secret_hash` (SHA-256 of 256-bit secret), `approved_by`, `status`, `last_seen_at`, `revoked_at`.

**`user_sessions`**, **`refresh_tokens`**, **`auth_tokens`**, **`login_attempts`** — see `AUTHENTICATION.md` §5. Token hashes are SHA-256 of 256-bit random values (fast hash is correct for high-entropy tokens).

### 4.3 Business structure

**`branches`** — `code` (`UNIQUE (tenant_id, code)`), `name`, `address jsonb`, `contact jsonb`, `time_zone`, `status (ACTIVE|INACTIVE|ARCHIVED)`, `ordering_enabled`.
**`business_hours`** — `branch_id`, `weekday 0-6`, `opens_at time`, `closes_at time`, `closes_next_day bool`; **`business_hour_exceptions`** — date, closed or special hours.
**`cash_registers`** — `branch_id`, `name`, `is_active`. **`cash_sessions`** — `UNIQUE (cash_register_id) WHERE status='OPEN'` (one open session per register), counted totals per method at close, `variance_minor`. **`cash_movements`** (append-only) — `type (OPENING_FLOAT SALE REFUND PAY_IN PAY_OUT CLOSING_COUNT)`, `amount_minor` signed, `order_id`, `actor`, `approved_by`.
**`payment_methods`** — per tenant: `code`, `name_i18n`, `kind (CASH CARD_MANUAL TRANSFER OTHER)`, `requires_reference`, `is_active`.

### 4.4 Catalog

**`categories`** — `name_i18n`, `slug`, `parent_id` (one level), `display_order`, `is_active`, `archived_at`.

**`products`** — `category_id`, `sku` (`UNIQUE (tenant_id, sku) WHERE sku IS NOT NULL AND archived_at IS NULL`), `barcode`, `name_i18n`, `short_description_i18n`, `description_i18n`, `base_price_minor`, `tax_code`, `lifecycle (PERMANENT|SEASONAL_EXCLUSIVE)`, `is_active`, `is_featured`, `is_loyalty_eligible`, `channels text[]`, `allergens text[]`, `dietary_tags text[]`, `prep_instructions_i18n`, `display_order`, `available_schedule jsonb` (day/time windows), `version`, `archived_at`.

**`product_variants`** — `name_i18n` (e.g. Chico/Mediano/Grande), `sku`, `price_delta_minor` *or* absolute `price_minor` **[A-10: absolute price per variant, nullable → base price]**, `is_default` (`UNIQUE (product_id) WHERE is_default`), `display_order`, `is_active`. A product with no variants is sold as itself.

**`modifier_groups`** — `name_i18n`, `selection (SINGLE|MULTI)`, `is_required`, `min_select`, `max_select` (`CHECK (min_select <= max_select)`), `display_order`, `is_active`.
**`modifiers`** — `modifier_group_id`, `name_i18n`, `description_i18n`, `price_minor` (0 allowed), `max_quantity` (e.g. extra shot ×3), `is_default`, `prep_instructions_i18n`, `is_active`.
**`product_modifier_groups`** — `(product_id, modifier_group_id)`, `display_order`, optional per-product `min_select/max_select` overrides, optional `variant_ids uuid[]` (group only for some sizes).
**`branch_product_settings`** — `UNIQUE (tenant_id, branch_id, product_id, variant_id)` (`variant_id` null = product-level), `price_minor` null, `is_available`, `is_sold_out`, `sold_out_until`.
**`branch_modifier_settings`** — same for modifiers.
**`product_media`** — `product_id`, `file_id`, `role (MAIN|GALLERY)`, `alt_i18n`, `display_order`; `UNIQUE (product_id) WHERE role='MAIN'`.

**Price resolution (deterministic)** — for (branch, channel, product, variant, at time *t*):
1. Start with variant `price_minor` if set, else product `base_price_minor`.
2. If `branch_product_settings.price_minor` exists for (branch, product, variant) → replace; else for (branch, product, null) → replace.
3. If the product is in one or more **ACTIVE** collections valid at *t* for this branch and channel and the link has `seasonal_price_minor` → take the one from the collection with highest `priority`, tie → latest `starts_at`, tie → lowest `id`. That collection becomes the item's `seasonal_collection_id` attribution (even when it has no price override, the highest-priority containing collection is attributed).
4. Modifiers: branch override else modifier price, × quantity.
5. Promotions apply **after** as discounts (separate line `discount_minor`), never by changing unit price; at most one automatic promotion per item unless the promotion is `stackable` **[A-11]**.
6. Loyalty reward: the reward item's base beverage price is discounted 100% (up to `max_reward_value_minor`); extras charged unless `extras_covered`.

### 4.5 Seasons

**`seasonal_collections`** — `slug` (`UNIQUE (tenant_id, slug)`), `name_i18n`, `short_description_i18n`, `description_i18n`, `cover_file_id`, `banner_file_id`, `mobile_banner_file_id`, `accent_color`, `background_color`, `starts_at`, `ends_at` (`CHECK (ends_at > starts_at)`), `time_zone`, `channels text[]`, `all_branches bool`, `status`, `priority int`, `show_on_home`, `show_in_pos`, `show_online`, `seo jsonb`, `duplicated_from_id`, `version`.
Effective state is computed (`status in (SCHEDULED, ACTIVE)` and `now()` within window and not paused) by `kafium.collection_is_live(collection, now)` and used by the order validator, so expiry does **not** depend on a cron job (brief §19.4). A cron only flips stored `status` for display.
**`seasonal_collection_products`** — `(collection_id, product_id, variant_id null)`, `seasonal_price_minor`, `display_order`, `is_featured`.
**`seasonal_collection_branches`** — when `all_branches = false`.
`SEASONAL_EXCLUSIVE` products are orderable only while at least one live collection contains them.

### 4.6 Orders and payments

**`orders`**

| Column | Type | Notes |
|---|---|---|
| branch_id | uuid | composite FK |
| order_number | text | `UNIQUE (tenant_id, branch_id, business_date, order_number)`, short sequential per branch/day from a `branch_counters` row locked `FOR UPDATE` |
| business_date | date | in branch time zone |
| source, fulfillment_type | text | brief §21, §22 |
| order_status | text | `OPEN` (POS cart being built, optional server-side), `PLACED`, `ACCEPTED`, `COMPLETED`, `CANCELLED` |
| payment_status | text | `UNPAID`, `PARTIALLY_PAID`, `PAID`, `PARTIALLY_REFUNDED`, `REFUNDED` |
| fulfillment_status | text | `PENDING`, `CONFIRMED`, `PREPARING`, `READY`, `COMPLETED`, `CANCELLED` |
| customer_id | uuid | nullable |
| guest_name, guest_phone | text | guest orders |
| guest_tracking_token_hash | bytea | for guest order tracking links |
| table_label | text | from table QR |
| scheduled_for | timestamptz | `SCHEDULED_PICKUP` |
| cash_session_id, device_id | uuid | POS |
| created_by_user_id | uuid | the actual employee (PIN session) or customer |
| currency | text | snapshot |
| subtotal_minor, discount_minor, tax_minor, tip_minor, total_minor | bigint | `CHECK (total_minor = subtotal_minor - discount_minor + tip_minor + (CASE WHEN prices_include_tax THEN 0 ELSE tax_minor END))` enforced in service + test |
| prices_include_tax | bool | snapshot |
| idempotency_key | uuid | `UNIQUE (tenant_id, idempotency_key)` |
| notes | text | |
| placed_at, accepted_at, completed_at, cancelled_at, cancel_reason | | |

**`order_items`** — snapshots: `product_name_snapshot`, `variant_name_snapshot`, `sku_snapshot`, `category_id_snapshot`, `unit_price_minor`, `modifiers_total_minor`, `discount_minor`, `tax_minor`, `line_total_minor`, `quantity` (`CHECK > 0`), `is_loyalty_reward`, `loyalty_redemption_id`, `seasonal_collection_id`, `promotion_id`, `recipe_version_id`, `notes`, `fulfillment_status` (per-item kitchen tracking, optional).
**`order_item_modifiers`** — `modifier_id`, `group_name_snapshot`, `modifier_name_snapshot`, `quantity`, `unit_price_minor`, `total_minor`.
**`order_status_history`** (append-only) — `machine (ORDER|PAYMENT|FULFILLMENT)`, `from_status`, `to_status`, `actor`, `reason`, `at`.
**`payments`** — `method_code`, `amount_minor > 0`, `tendered_minor`, `change_minor`, `tip_minor`, `reference` (never card numbers/CVV; `CHECK (reference !~ '\d{13,19}')` as a guard), `status`, `confirmed_by`, `cash_session_id`.
**`refunds`** — `order_id`, `reason`, `amount_minor`, `method_code`, `approved_by` (supervisor), `idempotency_key`. **`refund_items`** — `order_item_id`, `quantity`, `amount_minor`; `SUM(refund_items.quantity) <= order_items.quantity` enforced in a locked transaction.
**`receipts`** — `order_id UNIQUE`, `receipt_number`, `file_id` (PDF/HTML render, optional), `sent_to_email`, `public_token_hash` for digital receipt links.

### 4.7 Customers and loyalty

**`customers`** — the commercial profile. `tenant_user_id UNIQUE NULL` (registered customer) or null (guest / in-store enrolled without login). `customer_code` (`UNIQUE (tenant_id, customer_code)`, e.g. `K7F3-9Q2M`, shown on card), `display_name`, `phone_e164`, `email_normalized`, `birthday date` (optional, consent), `avatar_file_id`, `preferred_branch_id`, `marketing_opt_in`, `status`, `deleted_at` (privacy deletion = anonymisation; orders kept with customer link nulled or pseudonymised).
**`customer_consents`** — `purpose (PRIVACY_NOTICE MARKETING PROFILING PHOTO)`, `version`, `granted bool`, `at`, `source`.
**`customer_qr_identifiers`** — QR encodes `https://{host}/c/{opaque}` or just the opaque token; DB stores `SHA-256(token)`; `UNIQUE (token_hash)`; one `ACTIVE` per customer (`UNIQUE (customer_id) WHERE status='ACTIVE'`); revocation sets `REVOKED`.
**`customer_favorites`** — `kind (PRODUCT_CONFIG|ORDER)`, `payload jsonb` (product, variant, modifiers), `name`.
**`customer_preference_metrics`** — recomputed per customer after each completed order (or nightly): `visits_total`, `last_visit_at`, `avg_ticket_minor`, `preferred_branch_id`, `preferred_hour`, `top_configurations jsonb` (config hash → count, last seen), `computed_at`, `sample_size`. "Explicit favourite" vs "inferred" is shown separately in the UI.

**`loyalty_programs`** — `name_i18n`, `status (DRAFT ACTIVE PAUSED ENDED)`, `starts_at`, `ends_at`, `stamps_required` (default 10, `CHECK > 0`), `extras_covered bool default false`, `max_reward_value_minor`, `stamp_expiry_days`, `reward_expiry_days`, `refund_policy` = `REVERSE_CLAMP_AND_FLAG` (decided Q-2: a reversal never takes the balance below 0; the uncovered stamps are recorded on the ledger row and the account is flagged for staff review), `UNIQUE (tenant_id) WHERE status='ACTIVE'` (one active program per tenant in MVP **[A-12]**).
**`loyalty_program_targets`** — `role (ELIGIBLE|EXCLUDED|REWARD)`, `target_type (PRODUCT|CATEGORY|VARIANT|BRANCH)`, `target_id`, `multiplier` (promo bonus).
**`loyalty_accounts`** — `UNIQUE (tenant_id, customer_id, program_id)`, `stamp_balance int` (`CHECK (stamp_balance >= 0)`, always), `needs_review bool`, `lifetime_earned`, `lifetime_rewards_redeemed`, `version`.
**`loyalty_transactions`** (append-only) — as ERD; `UNIQUE (tenant_id, idempotency_key)`; `UNIQUE (order_item_id, type) WHERE type='EARN'` (one earn per order item, so retries can't duplicate stamps); `stamps` signed with `CHECK` per type (EARN > 0, REDEEM < 0, ...).
**`reward_redemptions`** — `account_id`, `order_id`, `order_item_id`, `stamps_consumed`, `status (APPLIED|REVERSED)`, `idempotency_key`.

Concurrency: earn/redeem run `SELECT ... FROM loyalty_accounts WHERE id = $1 FOR UPDATE`, compute, insert ledger row, update cached balance, all in the sale transaction. The `CHECK (stamp_balance >= 0)` is the last line of defence against double redemption. A nightly job re-derives balances from the ledger and alerts on drift.

### 4.8 Stock

**`units_of_measure`** — global seed (g, kg, ml, l, pz) + tenant custom; `dimension (MASS VOLUME COUNT)`, `factor_to_base`.
**`unit_conversions`** — tenant per-ingredient conversions (e.g. 1 pz banana = 120 g).
**`ingredients`** — `name`, `base_unit_id`, `min_stock`, `default_cost_minor`, `tracks_lots bool`, `archived_at`.
**`recipes`** — `product_id`, `variant_id null` (variant-specific recipe overrides product recipe). **`recipe_versions`** — `version_no`, `effective_from`, `is_current`; completed sales reference the version used. **`recipe_items`** — `ingredient_id`, `quantity`, `unit_id`. **`modifier_recipe_items`** — consumption per modifier unit (extra shot = +18 g coffee).
**`inventory_movements`** — ledger as ERD; `UNIQUE (tenant_id, source_type, source_id, ingredient_id, type)` makes sale consumption idempotent. **`inventory_balances`** — `(tenant_id, branch_id, ingredient_id)` PK, updated in the same transaction. **`inventory_lots`** (expiry), **`inventory_counts` / `inventory_count_lines`**, **`inventory_transfers`**, **`waste_records`** (as movements with reason), **`suppliers`**, **`purchase_orders` / `purchase_order_lines`**.
Negative stock policy per tenant: `ALLOW` (default) / `WARN` / `BLOCK` **[A-13]**.

### 4.9 Ordering, menu, reporting, infrastructure

**`menu_qr_codes`** — `kind (TENANT BRANCH TABLE COLLECTION)`, `branch_id`, `collection_id`, `table_label`, `code` (opaque 128-bit, base32, `UNIQUE`; resolved by public endpoint → redirect), `status (ACTIVE REVOKED)`, `style jsonb`. QR target URLs never include prices or product data, so content changes never invalidate them.
**`ordering_settings`** (per tenant, overridable per branch) — brief §21.2 list: `enabled`, `paused_until`, `scheduled_enabled`, `table_orders_enabled`, `min_prep_minutes`, `max_concurrent_orders`, `min_order_minor`, `max_order_minor`, `slot_minutes`, `acceptance (MANUAL|AUTO)`, `payment_method_codes text[]`, `cancellation_policy jsonb`, `guest_checkout_enabled`.
**`pickup_time_slots`** — generated on read from hours + settings in MVP **[A-14]**; table only if capacity per slot must be stored.
**`promotions`**, **`promotion_targets`**, **`coupons`** — Phase 4/7 detail.
**`saved_report_filters`**, **`report_exports`** (`file_id`, `status`, `filters jsonb`, `requested_by`, `expires_at`).
**`files`** — `tenant_id null` (platform assets), `bucket (PUBLIC|PRIVATE)`, `path` (`tenants/{tenant_id}/...`), `content_type`, `size_bytes`, `sha256`, `width`, `height`, `owner_entity`, `uploaded_by`, `deleted_at`.
**`idempotency_keys`** — `(tenant_id, key)` PK, `scope`, `request_hash`, `response_status`, `response_body jsonb`, `locked_until`, `expires_at` (24h).
**`outbox_events`** — `id`, `tenant_id`, `topic` (`order.status_changed`, `email.send`), `payload jsonb`, `available_at`, `attempts`, `processed_at`, `last_error`.
**`notifications`** — in-app notifications per user.

---

## 5. Index and constraint highlights

- Every FK column indexed, leading with `tenant_id` (`(tenant_id, branch_id, placed_at DESC)` on orders; `(tenant_id, customer_id, placed_at DESC)` for Smart Profile last-N orders).
- Reports: `(tenant_id, business_date)` on orders and a covering index on `order_items (tenant_id, order_id) INCLUDE (product_id, quantity, line_total_minor, is_loyalty_reward, seasonal_collection_id)`.
- Partial uniques for soft-deleted rows; one open cash session per register; one active QR per customer; one default variant per product.
- `EXCLUDE` constraints not needed in MVP.

## 6. Migration plan (first files)

1. `0001_extensions_schemas_roles.sql` — `pgcrypto`, `citext` (optional), schemas, grants skeleton (roles themselves created by environment bootstrap, see MULTI_TENANCY §2).
2. `0002_context_functions.sql` — `kafium_private.current_tenant_id()`, `current_scope()`, `current_user_id()`, `resolve_tenant()`, append-only trigger function, `updated_at` trigger function.
3. `0003_platform.sql` — tenants, settings, branding, domains, plans, subscriptions, platform users/roles, support grants, audit_logs.
4. `0004_identity.sql` — tenant_users, roles, permissions (+ seed rows), role assignments, memberships, sessions, tokens, MFA, devices, pins, login_attempts.
5. `0005_branches.sql` — branches, hours, registers, payment methods.
6. `0006_rls_policies_core.sql` — enable + force RLS and policies for 0003–0005.
Later phases add one migration group per module, each including its own RLS policies in the same file (CI rejects a table without RLS).
