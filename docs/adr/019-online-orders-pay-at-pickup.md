# ADR-019 · Orders from the customer's link, pay at pickup

- Status: Accepted (owner, 2026-12-21: "Sí, versión simple ahora")
- Phase: 7 (O-1/O-2, simple version) pulled forward

## Context

Customers open the cafeteria's menu link (`/t/{slug}/menu`) and want to order from it. The owner chose the simple version: no online payment (no payment provider, no fees), the customer pays at the counter.

## Decision

- `POST /api/v1/t/{slug}/public/orders` is anonymous. The tenant comes from the URL, never the body. The body carries products, quantities, size, options, a name and an optional pickup time; the API prices everything with the same code as the POS and ignores anything else (`extra="forbid"`).
- The order is stored with `source = 'ONLINE'`, `payment_status = 'UNPAID'`, no staff author (`created_by_user_id` and the first status-history rows are NULL). The DB transaction runs in **tenant scope with an anonymous actor**: forced RLS still limits every row to that cafeteria.
- `Idempotency-Key` is required. The tracking token is an HMAC of that key with the server's signing key, so a retried request returns the same link. Only the token's SHA-256 is stored; `GET …/public/orders/track/{token}` shows the status.
- A cafeteria turns it on in Configuración (`tenant_settings.online_ordering_enabled`, off by default; the demo Casa Café starts on).
- The kitchen can't hand over (COMPLETED) an unpaid order. The cashier charges it at pickup (`POST /pos/orders/{id}/charge`, Idempotency-Key stored on the payment) or cancels a no-show (`/cancel`, unpaid online orders only).
- Sales, reports and the cash drawer count an order once it is **paid**.

## Limits and follow-ups

- Abuse guard for now: at most 30 unpaid online orders open per branch, pickup 5 min to 24 h ahead. A per-IP rate limit and a CAPTCHA/phone check must land before the app is on the internet (same list as ADR-016).
- Not yet: business hours / pickup slots per branch (O-1 full), table QR (O-3), Club stamps for online orders, online payment.
