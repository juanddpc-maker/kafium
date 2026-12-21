# ADR-016 · Minimal Kafium Identity in Phase 1

Date: 2026-12-21 · Status: Accepted (owner asked for login in Phase 1, Q-8)

## Context
Q-8 agreed to a minimal login in Phase 1 (backlog I-1…I-4). The full design is
`AUTHENTICATION.md`. Some parts of it only make sense once invitations, MFA and
a deployed environment exist.

## Decision
Built now (migration `0004_identity.sql`, `backend/app/modules/identity/`):

- Tables `tenant_users`, `roles`, `role_permissions`, `tenant_user_roles`,
  `permissions` (global catalog), `platform_users`, `platform_role_permissions`,
  `user_sessions`, `refresh_tokens`, `login_attempts`, all with forced RLS.
  Session tables hold tenant rows and platform rows (`tenant_id NULL`) under
  `kafium_private.apply_identity_rls`.
- Argon2id (argon2-cffi, parameters from env, rehash on login), NFKC passwords.
- Staff login per cafeteria and Kafium Control login, `/me`, logout, refresh
  rotation with reuse detection, 15-minute access JWT (HS256, no roles inside),
  DB check of session + user on every request.
- Path-scoped HttpOnly cookies, CSRF double submit, Origin check, JSON-only.
- Per-account lockout: 5 failures in 15 minutes, same generic 401.
- `require_permission` / `require_platform_permission` in the API.
- Dev seed: `admin` in both cafeterias (different passwords), `cajero` at Casa Café, `superadmin` in Control.

Deferred, with the reason:

| Item | Why later | When |
|---|---|---|
| MFA (mandatory for owners and super admins) | Needs enrollment UI and recovery codes | Before any non-local deploy |
| Full ~100k common-password list | Only demo accounts exist; nobody sets a password yet | With invitations / password change |
| Refresh 10-second grace window | Needs the successor token, which is stored only as a hash. The web client serialises refreshes per prefix instead | If two-tab logouts show up |
| Per-IP throttle across tenants | RLS keeps attempts per tenant; a cross-tenant counter needs a system-scope job or a security-definer function | Before any non-local deploy |
| `platform_roles` / `platform_user_roles` tables | One role per Control user is enough today; stored in `platform_users.role` | When a user needs two roles |
| Key ring `AUTH_SIGNING_KEYS` | `AUTH_SIGNING_KEY` + optional `AUTH_SIGNING_KEY_PREVIOUS` gives the same rotation | — |
| Customers, invitations, password reset, POS PINs, audit log | Phase 2 backlog (I-5…I-11) | Phase 2 |

## Consequences
The local app has real logins and real authorization. It must not be exposed
on the internet until MFA and the per-IP throttle land.
