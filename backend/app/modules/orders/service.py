"""POS sales and kitchen flow.

* The API prices every line from the catalog; client totals are ignored.
* A sale needs an Idempotency-Key: a retry with the same key and body returns
  the same order, a different body with the same key is refused.
* Orders snapshot names and prices; items, payments and status history are
  append-only (database triggers).
"""

from __future__ import annotations

import hashlib
import json
import uuid
from collections import defaultdict
from typing import Any

from sqlalchemy import text
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core.db import tenant_tx
from app.core.errors import ProblemError
from app.modules.club.service import loyalty_settings_in, post_ledger
from app.modules.identity.service import AuthenticatedUser, tenant_context
from app.modules.orders.schemas import (
    MethodTotal,
    OrderCustomer,
    OrderItemOut,
    OrderOut,
    PaymentOut,
    PosOrderIn,
    SalesToday,
    StatusChangeIn,
)

# Mexico's general IVA rate. Prices are IVA-inclusive by default (tenant
# setting); the tax part is shown, never added. Per-tenant rates come later.
IVA_RATE_PERCENT = 16

# Kitchen flow; each step can only move forward.
NEXT_STATUS = {"PENDING": "PREPARING", "PREPARING": "READY", "READY": "COMPLETED"}
OPEN_STATUSES = ("PENDING", "PREPARING", "READY")
_STATUS_TIMESTAMP = {"PREPARING": "preparing_at", "READY": "ready_at", "COMPLETED": "completed_at"}


def included_tax(total_minor: int, rate_percent: int = IVA_RATE_PERCENT) -> int:
    """Tax contained in an IVA-inclusive amount, rounded half up, integer only."""
    return (total_minor * rate_percent * 2 + (100 + rate_percent)) // ((100 + rate_percent) * 2)


def request_hash(body: PosOrderIn) -> str:
    canonical = json.dumps(body.model_dump(mode="json"), sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(canonical.encode()).hexdigest()


def _problem(status: int, code: str, title: str) -> ProblemError:
    return ProblemError(status, code, title)


def _uuid_or(value: str, error: ProblemError) -> uuid.UUID:
    try:
        return uuid.UUID(value)
    except ValueError as exc:
        raise error from exc


def parse_idempotency_key(value: str | None) -> uuid.UUID:
    if not value:
        raise _problem(400, "idempotency.key_required", "An Idempotency-Key header is required")
    return _uuid_or(
        value, _problem(400, "idempotency.key_invalid", "Idempotency-Key must be a UUID")
    )


_ORDER_SELECT = (
    "SELECT o.*, b.code AS branch_code, b.name AS branch_name, "
    "p.method_code, p.amount_minor, p.tendered_minor, p.change_minor, "
    "c.display_name AS customer_name, c.customer_code, la.balance_stamps "
    "FROM kafium.orders o JOIN kafium.branches b ON b.id = o.branch_id "
    "LEFT JOIN kafium.payments p ON p.order_id = o.id "
    "LEFT JOIN kafium.customers c ON c.id = o.customer_id "
    "LEFT JOIN kafium.loyalty_accounts la ON la.customer_id = o.customer_id "
)


def _load_orders(s: Session, where: str, params: dict[str, Any]) -> list[OrderOut]:
    rows = s.execute(text(_ORDER_SELECT + where), params).all()
    if not rows:
        return []
    items: dict[uuid.UUID, list[OrderItemOut]] = defaultdict(list)
    for it in s.execute(
        text(
            "SELECT order_id, product_name_snapshot, quantity, unit_price_minor, "
            "line_total_minor FROM kafium.order_items WHERE order_id = ANY(:ids) "
            "ORDER BY order_id, line_no"
        ),
        {"ids": [r.id for r in rows]},
    ):
        items[it.order_id].append(
            OrderItemOut(
                name=it.product_name_snapshot,
                quantity=it.quantity,
                unit_price_minor=it.unit_price_minor,
                line_total_minor=it.line_total_minor,
            )
        )
    earned: dict[uuid.UUID, int] = {
        r.order_id: r.stamps
        for r in s.execute(
            text(
                "SELECT order_id, stamps FROM kafium.loyalty_transactions "
                "WHERE order_id = ANY(:ids) AND type = 'EARN'"
            ),
            {"ids": [r.id for r in rows]},
        )
    }
    return [
        OrderOut(
            id=str(r.id),
            number=r.order_number,
            branch_code=r.branch_code,
            branch_name=r.branch_name,
            business_date=r.business_date.isoformat(),
            fulfillment_type=r.fulfillment_type,
            fulfillment_status=r.fulfillment_status,
            customer_label=r.customer_label,
            notes=r.notes,
            currency=r.currency,
            subtotal_minor=r.subtotal_minor,
            discount_minor=r.discount_minor,
            customer=(
                OrderCustomer(
                    id=str(r.customer_id),
                    display_name=r.customer_name,
                    customer_code=r.customer_code,
                    balance_stamps=r.balance_stamps,
                )
                if r.customer_id
                else None
            ),
            stamps_earned=earned.get(r.id, 0),
            reward_redeemed=r.loyalty_reward_applied,
            tax_minor=r.tax_minor,
            total_minor=r.total_minor,
            items=items[r.id],
            payment=(
                PaymentOut(
                    method=r.method_code,
                    amount_minor=r.amount_minor,
                    tendered_minor=r.tendered_minor,
                    change_minor=r.change_minor,
                )
                if r.method_code
                else None
            ),
            placed_at=r.placed_at.isoformat(),
            version=r.version,
        )
        for r in rows
    ]


def _by_key(s: Session, key: uuid.UUID) -> tuple[str, OrderOut] | None:
    row = s.execute(
        text("SELECT id, request_hash FROM kafium.orders WHERE idempotency_key = :k"), {"k": key}
    ).one_or_none()
    if row is None:
        return None
    return row.request_hash, _load_orders(s, "WHERE o.id = :id", {"id": row.id})[0]


def _replay(found: tuple[str, OrderOut], digest: str) -> OrderOut:
    stored_hash, order = found
    if stored_hash != digest:
        raise _problem(
            422, "idempotency.key_reused", "This Idempotency-Key was used for a different sale"
        )
    return order


def place_pos_order(
    user: AuthenticatedUser, body: PosOrderIn, key: uuid.UUID
) -> tuple[OrderOut, bool]:
    """Returns (order, created). created=False means an idempotent replay."""
    digest = request_hash(body)
    ctx = tenant_context(user)
    try:
        with tenant_tx(ctx) as s:
            found = _by_key(s, key)
            if found:
                return _replay(found, digest), False
            order_id = _insert_sale(s, user, body, key, digest)
            return _load_orders(s, "WHERE o.id = :id", {"id": order_id})[0], True
    except IntegrityError:
        # A concurrent request with the same key won the race: replay it.
        with tenant_tx(ctx) as s:
            found = _by_key(s, key)
            if not found:
                raise
            return _replay(found, digest), False


def _insert_sale(
    s: Session, user: AuthenticatedUser, body: PosOrderIn, key: uuid.UUID, digest: str
) -> uuid.UUID:
    branch = s.execute(
        text(
            "SELECT id, (now() AT TIME ZONE time_zone)::date AS business_date "
            "FROM kafium.branches WHERE code = :code AND status = 'ACTIVE' AND archived_at IS NULL"
        ),
        {"code": body.branch_code},
    ).one_or_none()
    if branch is None:
        raise _problem(422, "orders.branch_invalid", "Unknown or inactive branch")

    unavailable = _problem(422, "orders.product_unavailable", "A product is not available")
    ids = [_uuid_or(line.product_id, unavailable) for line in body.items]
    products = {
        r.id: r
        for r in s.execute(
            text(
                "SELECT p.id, p.category_id, p.name_i18n, p.sku, p.base_price_minor, "
                "p.is_loyalty_eligible FROM kafium.products p "
                "JOIN kafium.categories c ON c.id = p.category_id "
                "WHERE p.id = ANY(:ids) AND p.is_active AND p.archived_at IS NULL "
                "AND c.archived_at IS NULL"
            ),
            {"ids": ids},
        )
    }
    if any(pid not in products for pid in ids):
        raise unavailable

    lines = [
        (products[pid], line.quantity, products[pid].base_price_minor * line.quantity)
        for pid, line in zip(ids, body.items, strict=True)
    ]
    subtotal = sum(total for _, _, total in lines)

    # Club: stamps for each eligible unit; a reward makes the dearest one free.
    customer = None
    if body.customer_id:
        bad_customer = _problem(422, "orders.customer_invalid", "Unknown or blocked customer")
        customer = s.execute(
            text(
                "SELECT c.id, c.status, a.id AS account_id, a.balance_stamps "
                "FROM kafium.customers c JOIN kafium.loyalty_accounts a ON a.customer_id = c.id "
                "WHERE c.id = :id FOR UPDATE OF a"
            ),
            {"id": _uuid_or(body.customer_id, bad_customer)},
        ).one_or_none()
        if customer is None or customer.status != "ACTIVE":
            raise bad_customer
    if body.redeem_reward and customer is None:
        raise _problem(422, "loyalty.reward_needs_customer", "Choose the Club customer first")
    club = loyalty_settings_in(s, user.tenant_id) if customer else None  # type: ignore[arg-type]
    club_active = bool(club and club.is_active)
    eligible = [
        p.base_price_minor for p, qty, _ in lines if p.is_loyalty_eligible for _ in range(qty)
    ]
    discount = 0
    if body.redeem_reward:
        if not club_active:
            raise _problem(422, "loyalty.inactive", "The Club is not active")
        if customer.balance_stamps < club.stamps_required:  # type: ignore[union-attr]
            raise _problem(422, "loyalty.not_enough_stamps", "Not enough stamps for a reward")
        if not eligible:
            raise _problem(422, "loyalty.no_eligible_item", "No item in the order earns stamps")
        discount = max(eligible)
    stamps_earned = max(0, len(eligible) - (1 if body.redeem_reward else 0)) if club_active else 0

    total = subtotal - discount
    settings = s.execute(
        text("SELECT currency, prices_include_tax FROM kafium.tenant_settings")
    ).one()
    tax = included_tax(total) if settings.prices_include_tax else 0

    pay = body.payment
    tendered: int | None = None
    if pay.method == "CASH":
        tendered = pay.tendered_minor if pay.tendered_minor is not None else total
        if tendered < total:
            raise _problem(422, "orders.cash_insufficient", "Cash received is less than the total")
    reference = pay.reference if pay.method == "CARD" else None
    if reference and sum(ch.isdigit() for ch in reference) >= 13:
        raise _problem(422, "orders.reference_invalid", "Never type a card number")

    number = s.execute(
        text(
            "INSERT INTO kafium.branch_order_counters "
            "(tenant_id, branch_id, business_date, last_number) "
            "VALUES (:tid, :bid, :d, 1) "
            "ON CONFLICT (tenant_id, branch_id, business_date) "
            "DO UPDATE SET last_number = kafium.branch_order_counters.last_number + 1 "
            "RETURNING last_number"
        ),
        {"tid": user.tenant_id, "bid": branch.id, "d": branch.business_date},
    ).scalar_one()

    order_id = s.execute(
        text(
            "INSERT INTO kafium.orders (tenant_id, branch_id, order_number, business_date, "
            "fulfillment_type, customer_label, notes, created_by_user_id, currency, "
            "prices_include_tax, subtotal_minor, discount_minor, tax_minor, total_minor, "
            "idempotency_key, request_hash, payment_status, customer_id, loyalty_reward_applied) "
            "VALUES (:tid, :bid, :num, :d, :ft, :label, :notes, :uid, :cur, :pit, :sub, :disc, "
            ":tax, :total, :key, :hash, 'PAID', :cid, :redeem) RETURNING id"
        ),
        {
            "tid": user.tenant_id,
            "bid": branch.id,
            "num": number,
            "d": branch.business_date,
            "ft": body.fulfillment_type,
            "label": body.customer_label,
            "notes": body.notes,
            "uid": user.id,
            "cur": settings.currency,
            "pit": settings.prices_include_tax,
            "sub": subtotal,
            "disc": discount,
            "cid": customer.id if customer else None,
            "redeem": body.redeem_reward,
            "tax": tax,
            "total": total,
            "key": key,
            "hash": digest,
        },
    ).scalar_one()

    for line_no, (p, qty, line_total) in enumerate(lines, start=1):
        s.execute(
            text(
                "INSERT INTO kafium.order_items (tenant_id, order_id, product_id, "
                "category_id_snapshot, product_name_snapshot, sku_snapshot, quantity, "
                "unit_price_minor, line_total_minor, is_loyalty_eligible, line_no) "
                "VALUES (:tid, :oid, :pid, :cid, CAST(:name AS jsonb), :sku, :qty, :unit, "
                ":lt, :loyal, :no)"
            ),
            {
                "tid": user.tenant_id,
                "oid": order_id,
                "pid": p.id,
                "cid": p.category_id,
                "name": json.dumps(p.name_i18n, ensure_ascii=False),
                "sku": p.sku,
                "qty": qty,
                "unit": p.base_price_minor,
                "lt": line_total,
                "loyal": p.is_loyalty_eligible,
                "no": line_no,
            },
        )

    if total > 0:
        s.execute(
            text(
                "INSERT INTO kafium.payments (tenant_id, order_id, method_code, amount_minor, "
                "tendered_minor, change_minor, reference, confirmed_by) "
                "VALUES (:tid, :oid, :m, :amt, :tend, :chg, :ref, :uid)"
            ),
            {
                "tid": user.tenant_id,
                "oid": order_id,
                "m": pay.method,
                "amt": total,
                "tend": tendered,
                "chg": (tendered - total) if tendered is not None else 0,
                "ref": reference,
                "uid": user.id,
            },
        )
    if customer is not None:
        ledger = {"tenant_id": user.tenant_id, "account_id": customer.account_id, "actor": user.id}
        if body.redeem_reward:
            post_ledger(
                s,
                **ledger,
                kind="REDEEM",
                stamps=-club.stamps_required,  # type: ignore[union-attr]
                key=uuid.uuid5(key, "REDEEM"),
                order_id=order_id,
            )
        if stamps_earned:
            post_ledger(
                s,
                **ledger,
                kind="EARN",
                stamps=stamps_earned,
                key=uuid.uuid5(key, "EARN"),
                order_id=order_id,
            )
    for machine, to in (("ORDER", "PLACED"), ("PAYMENT", "PAID"), ("FULFILLMENT", "PENDING")):
        _history(s, user, order_id, machine, None, to)
    return order_id


def _history(
    s: Session, user: AuthenticatedUser, order_id: uuid.UUID, machine: str, frm: str | None, to: str
) -> None:
    s.execute(
        text(
            "INSERT INTO kafium.order_status_history "
            "(tenant_id, order_id, machine, from_status, to_status, actor_user_id) "
            "VALUES (:tid, :oid, :m, :f, :t, :uid)"
        ),
        {"tid": user.tenant_id, "oid": order_id, "m": machine, "f": frm, "t": to, "uid": user.id},
    )


def kitchen_orders(user: AuthenticatedUser, branch_code: str) -> list[OrderOut]:
    with tenant_tx(tenant_context(user)) as s:
        return _load_orders(
            s,
            "WHERE b.code = :code AND o.fulfillment_status = ANY(:open) ORDER BY o.placed_at",
            {"code": branch_code, "open": list(OPEN_STATUSES)},
        )


def advance_order(user: AuthenticatedUser, order_id: str, body: StatusChangeIn) -> OrderOut:
    not_found = _problem(404, "orders.not_found", "Order not found")
    oid = _uuid_or(order_id, not_found)
    with tenant_tx(tenant_context(user)) as s:
        row = s.execute(
            text("SELECT fulfillment_status, version FROM kafium.orders WHERE id = :id FOR UPDATE"),
            {"id": oid},
        ).one_or_none()
        if row is None:
            raise not_found
        if row.version != body.version:
            raise _problem(
                409, "orders.version_conflict", "Someone else changed this order. Reload."
            )
        if NEXT_STATUS.get(row.fulfillment_status) != body.to:
            raise _problem(
                409, "orders.invalid_transition", f"Cannot go from {row.fulfillment_status}"
            )
        column = _STATUS_TIMESTAMP[body.to]
        s.execute(
            text(
                f"UPDATE kafium.orders SET fulfillment_status = :to, {column} = now(), "  # noqa: S608
                "order_status = CASE WHEN :to = 'COMPLETED' THEN 'COMPLETED' "
                "ELSE order_status END, version = version + 1 WHERE id = :id"
            ),
            {"to": body.to, "id": oid},
        )
        _history(s, user, oid, "FULFILLMENT", row.fulfillment_status, body.to)
        if body.to == "COMPLETED":
            _history(s, user, oid, "ORDER", "PLACED", "COMPLETED")
        return _load_orders(s, "WHERE o.id = :id", {"id": oid})[0]


def sales_today(user: AuthenticatedUser) -> SalesToday:
    """Today's paid sales in the cafeteria's time zone (cancelled orders excluded)."""
    with tenant_tx(tenant_context(user)) as s:
        settings = s.execute(
            text(
                "SELECT currency, (now() AT TIME ZONE time_zone)::date AS today "
                "FROM kafium.tenant_settings"
            )
        ).one()
        params = {"d": settings.today}
        by_method = s.execute(
            text(
                "SELECT p.method_code, count(*) AS n, sum(p.amount_minor) AS total "
                "FROM kafium.orders o JOIN kafium.payments p ON p.order_id = o.id "
                "WHERE o.business_date = :d AND o.order_status <> 'CANCELLED' "
                "GROUP BY p.method_code ORDER BY p.method_code"
            ),
            params,
        ).all()
        agg = s.execute(
            text(
                "SELECT count(*) AS n, COALESCE(sum(total_minor), 0) AS total "
                "FROM kafium.orders WHERE business_date = :d AND order_status <> 'CANCELLED'"
            ),
            params,
        ).one()
        members = s.execute(
            text("SELECT count(*) FROM kafium.customers WHERE status = 'ACTIVE'")
        ).scalar_one()
        recent = _load_orders(
            s, "WHERE o.business_date = :d ORDER BY o.placed_at DESC LIMIT 10", params
        )
    total = int(agg.total)
    return SalesToday(
        business_date=settings.today.isoformat(),
        currency=settings.currency,
        orders=agg.n,
        sales_minor=total,
        avg_ticket_minor=(total + agg.n // 2) // agg.n if agg.n else 0,
        by_method=[
            MethodTotal(method=r.method_code, orders=r.n, total_minor=int(r.total))
            for r in by_method
        ],
        club_members=members,
        recent=recent,
    )
