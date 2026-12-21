# Kafium — Beyond the Cup

Coffee Business Management Platform: a multi-tenant, white-label SaaS for coffee shops (Mexico first, es-MX, MXN).

**Status:** Phase 1 (local foundation). See [docs/PROJECT_STATUS.md](docs/PROJECT_STATUS.md).

## Inicio rápido (Windows)

Requisitos: **Docker Desktop** (abierto), **Node.js 22+** (luego `corepack enable`), **Python 3.12+** y **Git**.

```powershell
git clone https://github.com/juanddpc-maker/kafium.git
cd kafium
.\scripts\setup.ps1        # instala todo, crea .env, base de datos, datos demo y arranca Kafium
```

Después abre <http://localhost:3000>. Scripts útiles:

| Script | Qué hace |
|---|---|
| `.\scripts\start-local.ps1` | Arranca Docker (Postgres, Mailpit), la API y la web |
| `.\scripts\stop-local.ps1` | Detiene todo; los datos se conservan |
| `.\scripts\status.ps1` | Muestra URLs y el estado de cada servicio |
| `.\scripts\test.ps1` | Corre lint, pruebas unitarias, de integración y end-to-end |
| `.\scripts\seed-local.ps1` | Carga los datos demo (se puede repetir sin duplicar) |
| `.\scripts\reset-local.ps1` | Borra y recrea la base local (pide confirmación) |

Si PowerShell bloquea los scripts: `Set-ExecutionPolicy -Scope CurrentUser RemoteSigned`.

## Quick start (macOS / Linux)

```bash
python3 scripts/kafium_dev.py setup     # then: start | stop | status | test | seed | reset
```

## Local services

| Service | URL |
|---|---|
| Web (Next.js) | http://localhost:3000 |
| Casa Café demo | http://localhost:3000/t/casacafe/menu |
| Café Origen demo | http://localhost:3000/t/cafeorigen/menu |
| Kafium Control | http://localhost:3000/control |
| API (FastAPI) | http://localhost:8000 · docs at `/docs` · `/health` · `/ready` |
| Mailpit (all local email) | http://localhost:8025 |
| PostgreSQL 17 | localhost:5432 (`kafium_dev`, tests use `kafium_test`) |
| Files | `./data/storage/{public,private}` |

### Cuentas demo (solo locales)

| Dónde | Usuario | Contraseña |
|---|---|---|
| Casa Café · http://localhost:3000/t/casacafe/login | `admin` (propietario) | `CasaCafe-Demo-2026` |
| Casa Café | `cajero` (punto de venta; ve productos sin poder cambiarlos) | `Cajero-Demo-2026` |
| Casa Café | `barista` (cocina) | `Barista-Demo-2026` |

Tarjetas demo del Club (Casa Café): http://localhost:3000/t/casacafe/club/tarjeta#demo-casacafe-ana-tarjeta-2026 (Ana, 9 sellos, código `ANA7-K3QM`) y http://localhost:3000/t/casacafe/club/tarjeta#demo-casacafe-luis-tarjeta-2026 (Luis, código `LPZ4-H8WX`).
| Café Origen · http://localhost:3000/t/cafeorigen/login | `admin` (otra cuenta, mismo nombre) | `CafeOrigen-Demo-2026` |
| Kafium Control · http://localhost:3000/control/login | `superadmin` | `Control-Demo-2026` |

The seeder creates them only in local databases. The menu and Club are public; the admin panel, POS, kitchen and Control need a session.

All ports are configurable in `.env`; the scripts report port conflicts with the fix. No Supabase, Vercel, Render or any other cloud account is needed.

## Repository layout

```text
backend/             FastAPI modular monolith (app/core, app/modules/<module>, app/integrations, app/cli, tests/)
frontend/            Next.js App Router + Tailwind + shadcn/ui + next-intl (es-MX default, en-US)
packages/branding/   Kafium palette, design tokens (CSS variables), tenant colour helpers
supabase/migrations/ SQL migrations: the only schema source of truth, applied by our runner
tests/e2e/           Playwright smoke tests
scripts/             setup/start/stop/status/test/seed/reset (.ps1 wrappers over kafium_dev.py)
docs/                Architecture, database, tenancy, auth, backlog, ADRs, project status
```

## Security model in one paragraph

Every tenant row carries `tenant_id`; the API resolves the tenant from the URL (never from the client body) and opens each transaction with `tenant_tx()`, which sets transaction-local context (`set_config(..., true)`). PostgreSQL Row Level Security is enabled **and forced** on every table, and the API connects as `kafium_app`, which is not a superuser, has no BYPASSRLS and owns nothing. No context means no rows. Details: [docs/MULTI_TENANCY.md](docs/MULTI_TENANCY.md).

See [CLAUDE.md](CLAUDE.md) for the non-negotiable rules.
