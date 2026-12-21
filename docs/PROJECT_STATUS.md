# Project status

## Current phase: 1 — Local foundation (in review)

Phase 0 planning pack approved by the owner on 2026-12-21 (answers to Q-1…Q-8 in [PHASE0_README.md](PHASE0_README.md)).

### Phase 1 backlog (docs/BACKLOG.md)

| ID | Item | State |
|---|---|---|
| F-1 | Monorepo scaffold (pnpm workspaces, apps/web, apps/api, packages) | Done (`packages/ui` and `packages/config` deferred until shared code exists) |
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
| Q-8 | Minimal login (I-1…I-4) inside Phase 1 | Agreed, **to be revisited with the owner before it is built** |

### Last verified test run (2026-12-21, Linux container, Docker 29, Node 22, Python 3.13)

`python scripts/kafium_dev.py test` — all passed:

- ruff lint + format (API and scripts)
- pytest: 72 passed (37 unit, 35 integration against PostgreSQL 17 + Mailpit)
- ESLint + colour-token check, `tsc` typecheck
- Vitest: 21 passed
- Playwright: 7 passed (system Chrome via `PLAYWRIGHT_CHANNEL=chrome`)

Also verified by hand: setup from scratch (no `.env`, no volume), setup run twice (no duplicates, no data loss), data persists across stop/start, reset refuses without typed confirmation, port conflict reported with fix, `APP_ENV=production` refuses `DATABASE_MODE=local`.

**Not yet verified:** a run on the owner's Windows machine; the optional API container (`docker compose --profile containers`) build, which failed in the build sandbox only because of its HTTPS proxy.

### Next

1. Run setup on the owner's Windows PC (`C:\Users\juand\Documents\Projects\kafium`).
2. Revisit Q-8 with the owner, then minimal login (I-1…I-4) with `admin` in both tenants.
3. F-15 OpenAPI types; design system doc (brief §3.3) before Phase 3 UI.
