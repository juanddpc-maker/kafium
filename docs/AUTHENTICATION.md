# Kafium Identity — Custom authentication design (Phase 0 proposal)

Status: **APPROVED by owner 2026-12-21** · Date: 2026-12-21

Kafium Identity is implemented in FastAPI + PostgreSQL. **No Supabase Auth** in any form: no `auth.users`, no `auth.uid()`, no Supabase Auth SDK, sessions, invitations or recovery (brief §5.5).

---

## 1. Scopes and portals

| Scope | Accounts | Portal (prod) | Portal (local) | API prefix |
|---|---|---|---|---|
| PLATFORM | `platform_users` | `control.kafium.com` | `localhost:3000/control` | `/api/v1/control/auth/*` |
| TENANT · staff | `tenant_users kind=STAFF` | `{slug}.kafium.com/admin`, `/staff` | `localhost:3000/t/{slug}/admin`, `/staff` | `/api/v1/t/{slug}/auth/*` |
| TENANT · POS device + PIN | `registered_devices` + `employee_pins` | `{slug}.kafium.com/pos`, `/kitchen` | `/t/{slug}/pos`, `/kitchen` | `/api/v1/t/{slug}/pos-auth/*` |
| TENANT · customer | `tenant_users kind=CUSTOMER` + `customers` | `{slug}.kafium.com/login`, `/register` | `/t/{slug}/login`, `/register` | `/api/v1/t/{slug}/auth/*` |

- `admin` at Casa Café and `admin` at Café Origen are different rows (`UNIQUE (tenant_id, username_normalized)`), different passwords, sessions, roles.
- Staff and customer accounts share the table but a login on the customer portal only matches `kind=CUSTOMER` and the admin/staff portal only `kind=STAFF` (portal → `kind` is decided server-side by the endpoint, not by a client flag).
- Customer self-registration can only create `kind=CUSTOMER` with the `customer` role. No API path lets a customer account gain staff roles (role assignment endpoints reject `kind=CUSTOMER` targets).

## 2. Libraries (no home-made crypto)

| Need | Library |
|---|---|
| Password + PIN hashing | `argon2-cffi` (Argon2id). Start: `time_cost=3, memory_cost=64 MiB, parallelism=1` (configurable; re-hash on login when parameters change). Benchmarked on the Render instance size in Phase 2; target ~100–250 ms. |
| Access tokens | `PyJWT`, HS256 with `AUTH_SIGNING_KEY` (≥256-bit), `kid` header to allow key rotation (`AUTH_SIGNING_KEYS` = current + previous) |
| TOTP | `pyotp` (RFC 6238, 30 s, 6 digits, ±1 step window) |
| Secret encryption (TOTP secrets) | `cryptography` AES-256-GCM, key `MFA_ENCRYPTION_KEY` |
| Random tokens | `secrets.token_urlsafe(32)` |
| Token hashing | SHA-256 for high-entropy tokens (refresh, reset, invitation, device, QR, stream tickets) |

## 3. Passwords

- Length 10–128 characters for staff, 8–128 for customers **[A-18]**; no composition rules; check against a bundled list of common passwords (top ~100k, offline).
- Unicode normalised (NFKC) before hashing.
- Never logged, never returned, never in error messages. Pydantic models use `SecretStr`; a logging filter redacts keys named `password|pin|token|secret|code`.
- Change password requires current password (or a fresh reset token) and revokes all other sessions of that user.

## 4. Login flow (password)

```mermaid
sequenceDiagram
  participant W as Web
  participant A as API
  participant D as DB
  W->>A: POST /t/casacafe/auth/login {username, password}
  A->>D: resolve_tenant('casacafe') → ACTIVE
  A->>D: scope=auth, throttle check (tenant+username, IP)
  A->>D: find tenant_user by (tenant_id, username_normalized, kind)
  A->>A: argon2 verify (dummy hash if not found: equal timing)
  alt bad credentials or locked
    A->>D: record failed attempt, maybe lock
    A-->>W: 401 auth.invalid_credentials (generic)
  else MFA required
    A->>D: create session (mfa_satisfied=false, 5 min)
    A-->>W: 200 {mfa_required: true} + pre-auth cookie
    W->>A: POST /auth/mfa/verify {code}
    A->>D: verify TOTP or recovery code, mark mfa_satisfied
  end
  A->>D: create user_session + refresh_token (hashed)
  A-->>W: Set-Cookie access, refresh, csrf and 200 with user + permissions
```

Generic errors: unknown user, wrong password, disabled user and locked user all return `401 auth.invalid_credentials` with the same timing. Lockout is communicated by email to the account owner (security notification), not in the response.

## 5. Sessions and tokens

### 5.1 Model

- **`user_sessions`**: one row per login (device). Fields: `scope`, `tenant_id`, `user_id`, `auth_method`, `device_id`, `ip`, `user_agent`, `created_at`, `last_seen_at`, `idle_expires_at`, `expires_at` (absolute), `mfa_satisfied`, `mfa_at`, `revoked_at`, `revoke_reason`.
- **Access token** (JWT, 15 min): `iss=kafium`, `aud=platform|tenant`, `sub=user_id`, `sid=session_id`, `tid=tenant_id|null`, `kind=STAFF|CUSTOMER|PLATFORM|DEVICE`, `av=auth_version`, `iat`, `exp`, `kid`. **No roles or permissions in the token.**
- **Refresh token**: opaque 256-bit, stored as SHA-256 in `refresh_tokens`, rotated on every use.

### 5.2 Every authenticated request

1. Verify JWT signature, `exp`, `aud` matches route scope, `tid` matches resolved tenant.
2. Load `user_sessions` by `sid` + the user's `status` and `auth_version` + permission set in one query (indexed). Reject if session revoked/expired, user not `ACTIVE`, or `auth_version` differs.
3. This DB read on every request is deliberate: role changes and deactivations take effect on the next request, not after 15 minutes (brief §8.5). Cost is one indexed query per request; an in-process cache of ≤5 s may be added after measuring **[A-19]**.

### 5.3 Rotation and reuse detection

- `POST /auth/refresh`: look up token hash. If unused and session valid → mark `used_at`, issue new refresh token (`replaced_by_id`), new access token, extend `idle_expires_at` (never past `expires_at`).
- If the token was **already used**: if within a 10-second grace window and the replacement is unused, return the replacement's successor (handles two tabs refreshing at once); otherwise treat as theft → revoke the whole session, audit `auth.refresh.reuse_detected`, notify the user.

### 5.4 Lifetimes **[Q-7: confirm]**

| Account type | Idle timeout | Absolute max | MFA |
|---|---|---|---|
| Platform Super Admin / Support | 30 min | 8 h | mandatory |
| Platform Analyst | 2 h | 12 h | mandatory **[A-20]** |
| Tenant Owner / privileged Admin | 2 h | 7 days | mandatory |
| Other staff (admin portal) | 12 h | 14 days | configurable by tenant |
| POS / Kitchen device registration | — | 180 days (renewable by admin) | n/a |
| POS employee PIN session | 5 min idle (configurable) | end of shift / 12 h | n/a |
| Customer | 30 days | 90 days | optional |

### 5.5 Cookies

All API calls go through the web origin (`/api/*` rewrite, ADR-005), so cookies are first-party and host-only (no `Domain` attribute): a cookie set on `casacafe.kafium.com` is never sent to `cafeorigen.kafium.com`.

| Cookie | Content | Attributes |
|---|---|---|
| `kf_at` | access JWT | `HttpOnly; Secure; SameSite=Lax; Path=/api/v1/t/{slug}` (or `/api/v1/control`); Max-Age 15 min |
| `kf_rt` | refresh token | `HttpOnly; Secure; SameSite=Strict; Path=/api/v1/t/{slug}/auth/refresh`; Max-Age = session absolute |
| `kf_csrf` | random CSRF token | **not** HttpOnly (read by JS); `Secure; SameSite=Lax; Path=/` |
| `kf_dev` | POS/kitchen device secret | `HttpOnly; Secure; SameSite=Strict; Path=/api/v1/t/{slug}/pos-auth`; long-lived |

- Path scoping by slug also keeps local path-based tenants (`localhost:3000/t/casacafe` vs `/t/cafeorigen`) separate on one host, so local and production behave the same.
- `Secure` is off only when `APP_ENV=development` on `http://localhost`.
- Nothing goes to `localStorage`/`sessionStorage`.

### 5.6 CSRF, Origin, CORS

- State-changing requests require header `X-CSRF-Token` equal to `kf_csrf` cookie (double submit) **and** an `Origin` (or `Referer`) whose host is the tenant's own host / `control` host / allowed local origin.
- JSON-only bodies (`Content-Type: application/json`), rejecting form posts on API routes.
- CORS: because traffic is same-origin through the rewrite, the API allows **no** cross-origin credentialed requests except the explicit `ALLOWED_ORIGINS` list (local dev, staging). SSE uses stream tickets, not cookies, so it needs no credentialed CORS.

## 6. MFA (TOTP)

- Enrollment: `POST /auth/mfa/enroll` → secret (encrypted at rest) + otpauth URI for QR; `POST /auth/mfa/confirm {code}` activates and returns 10 recovery codes once (stored Argon2id-hashed).
- Mandatory roles (Super Admin, privileged Support, tenant Owner, privileged Admin): after first password login, the session is limited to the enrollment endpoints until MFA is confirmed.
- Replay guard: reject a TOTP step ≤ `last_used_step`.
- **Step-up**: permissions flagged `is_sensitive` (refund over threshold, role edits, payment method config, data export, support grant approval) require `mfa_at` within the last 15 min for accounts with MFA, else `403 auth.step_up_required`.
- MFA reset: by a higher-privilege user (owner resets admin, platform resets owner) with audit and email notice; never via email link alone.

## 7. Throttling and lockout (no Redis)

- `login_attempts` rows keyed by `scope`, `tenant_id`, `identifier_hash` (HMAC of normalised username) and `ip`.
- Per account: after 5 failures in 15 min → lock 1 min; then 5, 15, 60 min (progressive) → `tenant_users.locked_until`. Successful login resets the counter.
- Per IP: 30 failed attempts / 15 min across accounts → 429 for that IP for 15 min.
- Global per endpoint: simple token bucket in Postgres (`rate_limits` table with `UPSERT ... RETURNING`) for register, forgot-password, verify-email (5/hour per identifier). Old rows pruned by job.
- All counters live in Postgres, so they hold across multiple API instances.

## 8. Recovery, verification, invitations

All use `auth_tokens(purpose, token_hash, expires_at, consumed_at)`; the raw token goes only in the email link.

| Flow | Expiry | Notes |
|---|---|---|
| Password reset | 30 min, single use | `POST forgot-password` always returns 202 (no account enumeration). Consuming it sets new password, bumps `auth_version`, revokes all sessions, sends security email. |
| Email verification (customers, staff with email) | 48 h | Required before email can be used to log in or recover. Unverified email never links to or unlocks an existing account. |
| Invitation (owner, admin, staff) | 72 h | Created by authorised user with role + branches. Acceptance sets username/password (and MFA if required). Revocable. Owner invitation is created by Kafium Control during tenant onboarding. |

Local: emails go to Mailpit (`localhost:8025`); tests read Mailpit's API to click links.

## 9. POS devices and employee PINs

```mermaid
sequenceDiagram
  participant T as POS tablet
  participant A as API
  participant M as Manager (full login)
  T->>A: POST /pos-auth/devices/request {name, branch}
  A-->>T: pairing code (8 chars, 10 min) + pending device id
  M->>A: POST /devices/{id}/approve {pairing_code} (perm pos.device.manage, MFA-fresh)
  T->>A: POST /pos-auth/devices/claim {pairing_code}
  A-->>T: Set-Cookie kf_dev (device secret), device ACTIVE
  Note over T,A: Daily use
  T->>A: GET /pos-auth/staff (device cookie) → employee tiles for this branch
  T->>A: POST /pos-auth/pin {employee_id, pin}
  A-->>T: PIN session (short), bound to device + branch
```

- A PIN works **only** with a valid, active device cookie for that tenant and branch (brief §8.9). On any other device, the PIN endpoints return 401.
- Employee is picked from a tile list, then PIN; PINs therefore do not need to be unique and do not leak who has which PIN.
- PIN hash: Argon2id over `HMAC-SHA256(PIN_PEPPER, pin)`; the pepper lives in the secret store, not the DB, so a DB dump alone does not allow brute-forcing 10⁶ PINs.
- Limits: 5 wrong PINs → employee PIN locked 5 min; 3 locks in a day → PIN disabled until manager reset. Per device: 20 failures / 10 min → device challenge (manager password).
- Fast switching: PIN sessions are cheap; switching user ends the current PIN session (no logout of the device). Every order stores `created_by_user_id` from the PIN session and `device_id`.
- **Supervisor approval**: sensitive POS actions (refund, void, discount override, cash pay-out, reopen order) accept `supervisor_employee_id + supervisor_pin` in the same request; the API verifies the supervisor's PIN and permission and stores `approved_by` + audit row. No standing elevated session.
- Device revocation: admin revokes → all PIN sessions on that device die at next request.

## 10. Account creation hierarchy

| Account | Created by | How |
|---|---|---|
| Platform Super Admin | bootstrap | `python -m app.cli bootstrap-admin` (reads password from prompt, refuses if any super admin exists unless `--force-additional`, requires MFA at first login) |
| Platform Support / Analyst | Super Admin | Control UI invitation |
| Tenant Owner | Kafium Control | Tenant onboarding creates tenant (`PENDING`) + owner invitation; tenant becomes `ACTIVE` when owner accepts and enrolls MFA |
| Tenant Administrator | Owner | Invitation |
| Managers / employees | Admin with `staff.manage` | Invitation (email) or direct creation with temporary password + forced change, or PIN-only POS staff without email |
| Customers | Self-registration or in-store enrollment | In-store: cashier creates `customers` row (+ optional invite email to set password); no password set by staff |

## 11. Endpoints (tenant scope; control scope mirrors where relevant)

| Method | Path (`/api/v1/t/{slug}` prefix) | Notes |
|---|---|---|
| POST | `/auth/login` | staff portal |
| POST | `/auth/customer/login` | customer portal |
| POST | `/auth/customer/register` | creates CUSTOMER + customers row + loyalty account; sends verification |
| POST | `/auth/logout` | revokes current session |
| POST | `/auth/refresh` | rotation |
| GET | `/auth/me` | user, kind, roles, permissions, branches, tenant branding summary |
| POST | `/auth/password/forgot`, `/auth/password/reset`, `/auth/password/change` | |
| POST | `/auth/email/verify`, `/auth/email/resend` | |
| POST | `/auth/mfa/enroll`, `/auth/mfa/confirm`, `/auth/mfa/verify`, `/auth/mfa/disable` | |
| GET / DELETE | `/auth/sessions`, `/auth/sessions/{id}` | list / revoke own sessions; admins can revoke others' with `staff.manage` |
| POST / GET | `/staff/invitations`, `/auth/invitations/{token}/accept` | |
| POST | `/pos-auth/devices/request`, `/pos-auth/devices/claim` | |
| POST | `/devices/{id}/approve`, `/devices/{id}/revoke` | admin |
| GET / POST | `/pos-auth/staff`, `/pos-auth/pin`, `/pos-auth/switch`, `/pos-auth/lock` | |
| POST | `/stream-tickets` | for SSE |

## 12. Audit events (minimum)

`auth.login.succeeded|failed`, `auth.lockout`, `auth.logout`, `auth.refresh.reuse_detected`, `auth.password.changed|reset_requested|reset_completed`, `auth.mfa.enrolled|disabled|reset|failed`, `auth.session.revoked`, `auth.invitation.created|accepted|revoked`, `auth.device.requested|approved|revoked`, `auth.pin.failed|locked|reset`, `auth.supervisor_approval`, `access.role.changed`, `access.user.disabled`, `support.grant.*`.

## 13. Environment variables (auth)

`AUTH_SIGNING_KEYS` (JSON `{kid: key}`, first = current), `AUTH_ACCESS_TOKEN_MINUTES=15`, `AUTH_REFRESH_TOKEN_DAYS=30`, `ARGON2_TIME_COST`, `ARGON2_MEMORY_KIB`, `ARGON2_PARALLELISM`, `PIN_PEPPER`, `MFA_ENCRYPTION_KEY`, `CSRF_TRUSTED_ORIGINS`. `scripts/setup.ps1` generates local values; production values come from Render's secret store and differ per environment.
