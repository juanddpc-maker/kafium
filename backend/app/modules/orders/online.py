"""Orders from the customer's link (simple version: pay at the counter).

* The customer is anonymous: the tenant comes from the URL, never from the body.
* Prices come from the catalog exactly as at the POS (shared ``_insert_sale``).
* The order is UNPAID until a cashier charges it at pickup; the kitchen can't
  hand it over (COMPLETED) before that.
* The tracking link token is derived from the request's Idempotency-Key with a
  server secret, so a retried request gets the same link back; only its
  SHA-256 is stored.
"""

from __future__ import annotations

import hashlib
import hmac
import uuid
from datetime import UTC, datetime, timedelta

from sqlalchemy import text
from sqlalchemy.exc import IntegrityError

from app.core.config import get_settings
from app.core.db import ActorType, DbContext, Scope, tenant_tx
from app.modules.identity.service import AuthenticatedUser, tenant_context
from app.modules.orders.schemas import (
    CancelIn,
    ChargeIn,
    OnlineOrderIn,
    OnlineOrderPlaced,
    OnlineStatus,
    OrderOut,
    TrackedOrder,
)
from app.modules.orders.service import (
    _by_key,
    _history,
    _insert_sale,
    _load_orders,
    _problem,
    _replay,
    _uuid_or,
    request_hash,
)

# Unpaid online orders a branch can have open at once: stops a flood of fake orders.
MAX_OPEN_ONLINE = 30
PICKUP_MIN = timedelta(minutes=5)
PICKUP_MAX = timedelta(hours=24)


def _anon(tenant_id: uuid.UUID) -> DbContext:
    return DbContext(scope=Scope.TENANT, tenant_id=tenant_id, actor_type=ActorType.ANON)


def _tracking_token(key: uuid.UUID) -> str:
    secret = get_settings().auth_signing_key
    raw = secret.get_secret_value().encode() if secret else b"kafium-local"
    return hmac.new(raw, b"online-order:" + key.bytes, hashlib.sha256).hexdigest()[:40]


def _token_hash(token: str) -> bytes:
    return hashlib.sha256(token.encode()).digest()


def online_status(tenant_id: uuid.UUID) -> OnlineStatus:
    with tenant_tx(_anon(tenant_id)) as s:
        enabled = s.execute(
            text("SELECT online_ordering_enabled FROM kafium.tenant_settings")
        ).scalar_one()
        branches = s.execute(
            text(
                "SELECT code, name FROM kafium.branches WHERE status = 'ACTIVE' "
                "AND archived_at IS NULL ORDER BY name"
            )
        ).all()
    return OnlineStatus(
        enabled=bool(enabled), branches=[{"code": b.code, "name": b.name} for b in branches]
    )


def place_online_order(
    tenant_id: uuid.UUID, body: OnlineOrderIn, key: uuid.UUID
) -> OnlineOrderPlaced:
    digest = request_hash(body)  # type: ignore[arg-type]
    token = _tracking_token(key)
    ctx = _anon(tenant_id)
    try:
        with tenant_tx(ctx) as s:
            found = _by_key(s, key)
            if found:
                return OnlineOrderPlaced(number=_replay(found, digest).number, tracking_token=token)
            if not s.execute(
                text("SELECT online_ordering_enabled FROM kafium.tenant_settings")
            ).scalar_one():
                raise _problem(409, "online.disabled", "This cafeteria isn't taking online orders")
            now = datetime.now(UTC)
            if body.pickup_at is not None:
                at = body.pickup_at
                if at.tzinfo is None:
                    raise _problem(422, "online.pickup_invalid", "Pickup time needs a time zone")
                if not (now + PICKUP_MIN <= at <= now + PICKUP_MAX):
                    raise _problem(
                        422, "online.pickup_invalid", "Pick a time from 5 minutes to 24 hours ahead"
                    )
            busy = s.execute(
                text(
                    "SELECT count(*) FROM kafium.orders o JOIN kafium.branches b "
                    "ON b.id = o.branch_id WHERE b.code = :code AND o.source = 'ONLINE' "
                    "AND o.payment_status = 'UNPAID' AND o.order_status = 'PLACED'"
                ),
                {"code": body.branch_code},
            ).scalar_one()
            if busy >= MAX_OPEN_ONLINE:
                raise _problem(
                    429, "online.busy", "Too many orders waiting. Please order at the counter."
                )
            order_id = _insert_sale(
                s,
                tenant_id,
                None,
                body,
                key,
                digest,
                pickup_at=body.pickup_at,
                token_hash=_token_hash(token),
            )
            number = s.execute(
                text("SELECT order_number FROM kafium.orders WHERE id = :id"), {"id": order_id}
            ).scalar_one()
            return OnlineOrderPlaced(number=number, tracking_token=token)
    except IntegrityError:
        with tenant_tx(ctx) as s:
            found = _by_key(s, key)
            if not found:
                raise
            return OnlineOrderPlaced(number=_replay(found, digest).number, tracking_token=token)


def track_order(tenant_id: uuid.UUID, token: str) -> TrackedOrder:
    not_found = _problem(404, "online.not_found", "Order not found")
    if not token or len(token) > 64:
        raise not_found
    with tenant_tx(_anon(tenant_id)) as s:
        row = s.execute(
            text(
                "SELECT id, ready_at FROM kafium.orders "
                "WHERE tracking_token_hash = :h AND source = 'ONLINE'"
            ),
            {"h": _token_hash(token)},
        ).one_or_none()
        if row is None:
            raise not_found
        o = _load_orders(s, "WHERE o.id = :id", {"id": row.id})[0]
        branch = s.execute(
            text(
                "SELECT b.address, b.phone FROM kafium.orders o "
                "JOIN kafium.branches b ON b.id = o.branch_id WHERE o.id = :id"
            ),
            {"id": row.id},
        ).one()
    return TrackedOrder(
        number=o.number,
        branch_name=o.branch_name,
        branch_address={k: v for k, v in (branch.address or {}).items() if v not in (None, "")},
        branch_phone=branch.phone,
        customer_label=o.customer_label,
        order_status=o.order_status,
        payment_status=o.payment_status,
        fulfillment_status=o.fulfillment_status,
        currency=o.currency,
        total_minor=o.total_minor,
        items=o.items,
        placed_at=datetime.fromisoformat(o.placed_at),
        pickup_at=datetime.fromisoformat(o.pickup_at) if o.pickup_at else None,
        ready_at=row.ready_at,
    )


def waiting_online(user: AuthenticatedUser, branch_code: str) -> list[OrderOut]:
    """Online orders still to be charged at this branch, oldest first."""
    with tenant_tx(tenant_context(user)) as s:
        return _load_orders(
            s,
            "WHERE b.code = :code AND o.source = 'ONLINE' AND o.payment_status = 'UNPAID' "
            "AND o.order_status = 'PLACED' ORDER BY o.placed_at",
            {"code": branch_code},
        )


def charge_online(
    user: AuthenticatedUser, order_id: str, body: ChargeIn, key: uuid.UUID
) -> OrderOut:
    not_found = _problem(404, "orders.not_found", "Order not found")
    oid = _uuid_or(order_id, not_found)
    with tenant_tx(tenant_context(user)) as s:
        done = s.execute(
            text("SELECT order_id FROM kafium.payments WHERE idempotency_key = :k"), {"k": key}
        ).one_or_none()
        if done is not None:  # retried request: the same charge
            if done.order_id != oid:
                raise _problem(422, "idempotency.key_reused", "This key was used for another order")
            return _load_orders(s, "WHERE o.id = :id", {"id": oid})[0]
        row = s.execute(
            text(
                "SELECT source, order_status, payment_status, total_minor, version "
                "FROM kafium.orders WHERE id = :id FOR UPDATE"
            ),
            {"id": oid},
        ).one_or_none()
        if row is None:
            raise not_found
        if row.payment_status == "PAID":
            raise _problem(409, "orders.already_paid", "This order is already paid")
        if row.order_status != "PLACED":
            raise _problem(409, "orders.not_open", "This order was cancelled")
        if row.version != body.version:
            raise _problem(
                409, "orders.version_conflict", "Someone else changed this order. Reload."
            )
        pay = body.payment
        total = row.total_minor
        tendered = None
        if pay.method == "CASH":
            tendered = pay.tendered_minor if pay.tendered_minor is not None else total
            if tendered < total:
                raise _problem(
                    422, "orders.cash_insufficient", "Cash received is less than the total"
                )
        reference = pay.reference if pay.method == "CARD" else None
        if reference and sum(ch.isdigit() for ch in reference) >= 13:
            raise _problem(422, "orders.reference_invalid", "Never type a card number")
        if total > 0:
            s.execute(
                text(
                    "INSERT INTO kafium.payments (tenant_id, order_id, method_code, amount_minor, "
                    "tendered_minor, change_minor, reference, confirmed_by, idempotency_key) "
                    "VALUES (:tid, :oid, :m, :amt, :tend, :chg, :ref, :uid, :k)"
                ),
                {
                    "tid": user.tenant_id,
                    "oid": oid,
                    "m": pay.method,
                    "amt": total,
                    "tend": tendered,
                    "chg": (tendered - total) if tendered is not None else 0,
                    "ref": reference,
                    "uid": user.id,
                    "k": key,
                },
            )
        s.execute(
            text(
                "UPDATE kafium.orders SET payment_status = 'PAID', version = version + 1 "
                "WHERE id = :id"
            ),
            {"id": oid},
        )
        _history(s, user, oid, "PAYMENT", "UNPAID", "PAID")
        return _load_orders(s, "WHERE o.id = :id", {"id": oid})[0]


def cancel_online(user: AuthenticatedUser, order_id: str, body: CancelIn) -> OrderOut:
    """An unpaid online order nobody picked up. Paid orders need a refund (not built yet)."""
    not_found = _problem(404, "orders.not_found", "Order not found")
    oid = _uuid_or(order_id, not_found)
    with tenant_tx(tenant_context(user)) as s:
        row = s.execute(
            text(
                "SELECT source, order_status, payment_status, fulfillment_status, version "
                "FROM kafium.orders WHERE id = :id FOR UPDATE"
            ),
            {"id": oid},
        ).one_or_none()
        if row is None:
            raise not_found
        if row.source != "ONLINE" or row.payment_status != "UNPAID" or row.order_status != "PLACED":
            raise _problem(
                409, "orders.cannot_cancel", "Only unpaid online orders can be cancelled"
            )
        if row.version != body.version:
            raise _problem(
                409, "orders.version_conflict", "Someone else changed this order. Reload."
            )
        s.execute(
            text(
                "UPDATE kafium.orders SET order_status = 'CANCELLED', "
                "fulfillment_status = 'CANCELLED', version = version + 1 WHERE id = :id"
            ),
            {"id": oid},
        )
        _history(s, user, oid, "ORDER", "PLACED", "CANCELLED")
        _history(s, user, oid, "FULFILLMENT", row.fulfillment_status, "CANCELLED")
        return _load_orders(s, "WHERE o.id = :id", {"id": oid})[0]
