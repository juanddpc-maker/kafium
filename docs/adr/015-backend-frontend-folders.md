# ADR-015 · `backend/` and `frontend/` at the repository root

Date: 2026-12-21 · Status: Accepted (owner decision)

## Context
The pack proposed `apps/api` and `apps/web`. The owner prefers the layout of their other projects: `backend/` and `frontend/` at the root, each deployable on its own (Render root dir `backend`, Vercel root dir `frontend`).

## Decision
`apps/api` → `backend/`, `apps/web` → `frontend/`. Stack unchanged (FastAPI, Next.js). Package names (`@kafium/web`, `kafium-api`) unchanged. `packages/branding`, `tests/e2e`, `supabase/migrations` and `scripts/` stay at the root.

## Consequences
Paths in docs that still say `apps/api` or `apps/web` mean `backend/` and `frontend/`.
