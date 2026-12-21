# ADR-012 · Synchronous SQLAlchemy + psycopg 3

Date: 2026-12-21 · Status: Accepted (Phase 1)

## Context
FastAPI supports both sync and async database access. Async psycopg on Windows needs the selector event loop, which conflicts with uvicorn's default Proactor loop on Windows, the main development machine.

## Decision
The API uses synchronous SQLAlchemy 2 sessions (`tenant_tx()`); FastAPI runs sync endpoints in its thread pool. Prepared statements are disabled (`prepare_threshold=None`) for Supabase's transaction-mode pooler.

## Consequences
Simple code, works the same on Windows, macOS and Linux. SSE streams (Phase 4+) will be async endpoints that don't hold a DB connection open; if that proves limiting we revisit with measurements.
