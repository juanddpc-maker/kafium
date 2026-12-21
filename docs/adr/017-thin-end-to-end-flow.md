# ADR-017: Thin end-to-end flow before deep phases

- Status: Accepted (owner decision, 2026-12-21)
- Context: after the login slice (ADR-016) the app had no working business screens; most sections said "available in phase N". The owner wants to run the whole flow early to see what to keep, change or remove.

## Decision

Build a simple but real version of the core flow in three deliveries ("entregas"), pulling thin slices forward from Phases 3, 4, 5 and 7 of `BACKLOG.md`:

1. **Entrega 1 — administrar:** categories and products with CRUD in the staff area; the customer menu shows them with prices.
2. **Entrega 2 — vender:** POS sale (cash or card, payment recorded only), kitchen statuses pending → preparing → ready, real numbers on the dashboard.
3. **Entrega 3 — clientes:** customers, card with QR, Club stamps.

Unfinished sections are **not hidden**: they stay in the navigation with a badge ("Entrega 2", "Después") and a page that says what the section will do and when it arrives.

## Consequences

- The non-negotiables still apply to every slice: RLS + isolation tests per table, permissions in the API, money in minor units, idempotency keys on money/stamp writes, append-only ledgers, order snapshots.
- Simplifications are explicit and documented per slice (no modifiers, variants, images, seasons or price lists yet in Entrega 1). The deeper phases later extend these tables rather than replace them.
