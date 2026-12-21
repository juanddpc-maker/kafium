# ADR-018: Cafeterias manage their own settings and staff

- Status: accepted (2026-12-21, owner asked for Configuración: café data, colours, branches, staff accounts)
- Context: Phase 0 kept every write to `kafium.tenants` in the platform scope. Owners need to change their trading name, tagline, colours, time zone and branches, and create staff accounts without Kafium support.

## Decision

- New sensitive permission `settings.manage` (owner, administrator). Staff accounts use the existing `staff.manage`.
- Migration 0010 adds policy `own_tenant_update` on `kafium.tenants` (tenant scope, own row only) plus the trigger `guard_tenant_update`: outside the platform scope, `slug`, `legal_name`, `status`, `suspended_reason` and `created_by` cannot change. Branding, settings and branches were already writable in tenant scope through `tenant_isolation`.
- Staff rules live in the API (`app/modules/staff/service.py`): only an owner creates, changes or resets an owner; nobody disables themselves or changes their own role; at least one active owner remains. Disabling, a role change or a password reset bumps `auth_version` and revokes that person's sessions.
- Passwords follow the existing policy (≥ 10 chars, not common), are hashed with Argon2id and are never returned or logged.

## Consequences

- Existing cafeterias get `settings.manage` on their owner/administrator roles through the dev seed. Before production, role permissions for new permissions must come from a provisioning step, not the dev seed (tracked with Kafium Control tenant creation).
- Changing the slug (the cafeteria's address) stays a support action in Kafium Control.
