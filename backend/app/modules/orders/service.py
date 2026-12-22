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
from datetime import datetime
from typing import Any

from sqlalchemy import text
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core.db import tenant_tx
from app.core.errors import ProblemError
from app.modules.catalog.modifiers import load_groups, load_links
from app.modules.catalog.variants import load_variants
from app.modules.club.service import loyalty_settings_in, post_ledger
from app.modules.identity.service import AuthenticatedUser, tenant_context
from app.modules.orders.schemas import (
    CustomerActivity,
    CustomerHabits,
    FavouriteProduct,
    MethodTotal,
    OnlineOrderIn,
    OrderCustomer,
    OrderItemModifierOut,
    OrderItemOut,
    OrderOut,
    PaymentOut,
    PosOrderIn,
    RecentOrder,
    RepeatLine,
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
    order_ids = [r.id for r in rows]
    mods: dict[uuid.UUID, list[OrderItemModifierOut]] = defaultdict(list)
    for m in s.execute(
        text(
            "SELECT m.order_item_id, m.group_name_snapshot, m.option_name_snapshot, "
            "m.price_delta_minor FROM kafium.order_item_modifiers m "
            "JOIN kafium.order_items i ON i.id = m.order_item_id "
            "WHERE i.order_id = ANY(:ids) ORDER BY m.order_item_id, m.position"
        ),
        {"ids": order_ids},
    ):
        mods[m.order_item_id].append(
            OrderItemModifierOut(
                group=m.group_name_snapshot,
                name=m.option_name_snapshot,
                price_delta_minor=m.price_delta_minor,
            )
        )
    items: dict[uuid.UUID, list[OrderItemOut]] = defaultdict(list)
    for it in s.execute(
        text(
            "SELECT id, order_id, product_name_snapshot, variant_name_snapshot, quantity, "
            "unit_price_minor, "
            "modifiers_total_minor, line_total_minor, note FROM kafium.order_items "
            "WHERE order_id = ANY(:ids) ORDER BY order_id, line_no"
        ),
        {"ids": order_ids},
    ):
        items[it.order_id].append(
            OrderItemOut(
                name=it.product_name_snapshot,
                variant=it.variant_name_snapshot,
                quantity=it.quantity,
                unit_price_minor=it.unit_price_minor,
                modifiers_total_minor=it.modifiers_total_minor,
                line_total_minor=it.line_total_minor,
                modifiers=mods[it.id],
                note=it.note,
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
            source=r.source,
            payment_status=r.payment_status,
            order_status=r.order_status,
            pickup_at=r.pickup_at.isoformat() if r.pickup_at else None,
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
            order_id = _insert_sale(s, user.tenant_id, user.id, body, key, digest)
            return _load_orders(s, "WHERE o.id = :id", {"id": order_id})[0], True
    except IntegrityError:
        # A concurrent request with the same key won the race: replay it.
        with tenant_tx(ctx) as s:
            found = _by_key(s, key)
            if not found:
                raise
            return _replay(found, digest), False


def _insert_sale(
    s: Session,
    tenant_id: uuid.UUID,
    actor_id: uuid.UUID | None,
    body: PosOrderIn | OnlineOrderIn,
    key: uuid.UUID,
    digest: str,
    *,
    pickup_at: datetime | None = None,
    token_hash: bytes | None = None,
) -> uuid.UUID:
    """Prices and stores a sale. A POS sale is paid now; an online one (no actor) is UNPAID."""
    online = isinstance(body, OnlineOrderIn)
    pay = None if online else body.payment
    customer_id = None if online else body.customer_id
    redeem_reward = False if online else body.redeem_reward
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

    groups = load_groups(s, active_only=True)
    links = load_links(s)
    sizes = load_variants(s)
    lines = []
    for pid, line in zip(ids, body.items, strict=True):
        variant = _choose_variant(line.variant_id, sizes.get(pid, []))
        chosen = _choose_options(
            line.option_ids, [groups[g] for g in links.get(pid, []) if g in groups]
        )
        mod_total = sum(delta for _, _, delta in chosen)
        unit = variant.price_minor if variant else products[pid].base_price_minor
        lines.append(
            (
                products[pid],
                line.quantity,
                (unit + mod_total) * line.quantity,
                chosen,
                variant,
                unit,
            )
        )
    subtotal = sum(line[2] for line in lines)

    # Club: stamps for each eligible unit; a reward makes the dearest one free.
    customer = None
    if customer_id:
        bad_customer = _problem(422, "orders.customer_invalid", "Unknown or blocked customer")
        customer = s.execute(
            text(
                "SELECT c.id, c.status, a.id AS account_id, a.balance_stamps "
                "FROM kafium.customers c JOIN kafium.loyalty_accounts a ON a.customer_id = c.id "
                "WHERE c.id = :id FOR UPDATE OF a"
            ),
            {"id": _uuid_or(customer_id, bad_customer)},
        ).one_or_none()
        if customer is None or customer.status != "ACTIVE":
            raise bad_customer
    if redeem_reward and customer is None:
        raise _problem(422, "loyalty.reward_needs_customer", "Choose the Club customer first")
    club = loyalty_settings_in(s, tenant_id) if customer else None
    club_active = bool(club and club.is_active)
    eligible = [
        total // qty for p, qty, total, *_ in lines if p.is_loyalty_eligible for _ in range(qty)
    ]
    discount = 0
    if redeem_reward:
        if not club_active:
            raise _problem(422, "loyalty.inactive", "The Club is not active")
        if customer.balance_stamps < club.stamps_required:  # type: ignore[union-attr]
            raise _problem(422, "loyalty.not_enough_stamps", "Not enough stamps for a reward")
        if not eligible:
            raise _problem(422, "loyalty.no_eligible_item", "No item in the order earns stamps")
        discount = max(eligible)
    stamps_earned = max(0, len(eligible) - (1 if redeem_reward else 0)) if club_active else 0

    total = subtotal - discount
    settings = s.execute(
        text("SELECT currency, prices_include_tax FROM kafium.tenant_settings")
    ).one()
    tax = included_tax(total) if settings.prices_include_tax else 0

    tendered: int | None = None
    if pay is not None and pay.method == "CASH":
        tendered = pay.tendered_minor if pay.tendered_minor is not None else total
        if tendered < total:
            raise _problem(422, "orders.cash_insufficient", "Cash received is less than the total")
    reference = pay.reference if pay is not None and pay.method == "CARD" else None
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
        {"tid": tenant_id, "bid": branch.id, "d": branch.business_date},
    ).scalar_one()

    order_id = s.execute(
        text(
            "INSERT INTO kafium.orders (tenant_id, branch_id, order_number, business_date, "
            "fulfillment_type, customer_label, notes, created_by_user_id, currency, "
            "prices_include_tax, subtotal_minor, discount_minor, tax_minor, total_minor, "
            "idempotency_key, request_hash, payment_status, customer_id, loyalty_reward_applied, "
            "source, pickup_at, tracking_token_hash) "
            "VALUES (:tid, :bid, :num, :d, :ft, :label, :notes, :uid, :cur, :pit, :sub, :disc, "
            ":tax, :total, :key, :hash, :paid, :cid, :redeem, :source, :pickup, :token) "
            "RETURNING id"
        ),
        {
            "tid": tenant_id,
            "bid": branch.id,
            "num": number,
            "paid": "UNPAID" if online else "PAID",
            "source": "ONLINE" if online else "POS",
            "pickup": pickup_at,
            "token": token_hash,
            "d": branch.business_date,
            "ft": "TAKEAWAY" if online else body.fulfillment_type,
            "label": body.customer_label,
            "notes": body.notes,
            "uid": actor_id,
            "cur": settings.currency,
            "pit": settings.prices_include_tax,
            "sub": subtotal,
            "disc": discount,
            "cid": customer.id if customer else None,
            "redeem": redeem_reward,
            "tax": tax,
            "total": total,
            "key": key,
            "hash": digest,
        },
    ).scalar_one()

    for line_no, (p, qty, line_total, chosen, variant, unit) in enumerate(lines, start=1):
        item_id = s.execute(
            text(
                "INSERT INTO kafium.order_items (tenant_id, order_id, product_id, "
                "category_id_snapshot, product_name_snapshot, sku_snapshot, quantity, "
                "unit_price_minor, modifiers_total_minor, line_total_minor, "
                "is_loyalty_eligible, line_no, note, variant_id, variant_name_snapshot) "
                "VALUES (:tid, :oid, :pid, :cid, CAST(:name AS jsonb), :sku, :qty, :unit, "
                ":mods, :lt, :loyal, :no, :note, :vid, CAST(:vname AS jsonb)) RETURNING id"
            ),
            {
                "tid": tenant_id,
                "oid": order_id,
                "pid": p.id,
                "cid": p.category_id,
                "name": json.dumps(p.name_i18n, ensure_ascii=False),
                "sku": p.sku,
                "qty": qty,
                "unit": unit,
                "mods": sum(delta for _, _, delta in chosen),
                "lt": line_total,
                "loyal": p.is_loyalty_eligible,
                "no": line_no,
                "note": body.items[line_no - 1].note,
                "vid": uuid.UUID(variant.id) if variant else None,
                "vname": json.dumps(variant.name, ensure_ascii=False) if variant else None,
            },
        ).scalar_one()
        for position, (group, option, delta) in enumerate(chosen):
            s.execute(
                text(
                    "INSERT INTO kafium.order_item_modifiers (tenant_id, order_item_id, "
                    "option_id, group_name_snapshot, option_name_snapshot, price_delta_minor, "
                    "position) VALUES (:tid, :iid, :opt, CAST(:g AS jsonb), "
                    "CAST(:o AS jsonb), :d, :pos)"
                ),
                {
                    "tid": tenant_id,
                    "iid": item_id,
                    "opt": uuid.UUID(option.id),
                    "g": json.dumps(group.name, ensure_ascii=False),
                    "o": json.dumps(option.name, ensure_ascii=False),
                    "d": delta,
                    "pos": position,
                },
            )

    if pay is not None and total > 0:
        s.execute(
            text(
                "INSERT INTO kafium.payments (tenant_id, order_id, method_code, amount_minor, "
                "tendered_minor, change_minor, reference, confirmed_by) "
                "VALUES (:tid, :oid, :m, :amt, :tend, :chg, :ref, :uid)"
            ),
            {
                "tid": tenant_id,
                "oid": order_id,
                "m": pay.method,
                "amt": total,
                "tend": tendered,
                "chg": (tendered - total) if tendered is not None else 0,
                "ref": reference,
                "uid": actor_id,
            },
        )
    if customer is not None:
        ledger = {"tenant_id": tenant_id, "account_id": customer.account_id, "actor": actor_id}
        if redeem_reward:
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
    for machine, to in (
        ("ORDER", "PLACED"),
        ("PAYMENT", "UNPAID" if online else "PAID"),
        ("FULFILLMENT", "PENDING"),
    ):
        _log(s, tenant_id, actor_id, order_id, machine, None, to)
    return order_id


def _choose_variant(raw_id: str | None, variants: list[Any]) -> Any:
    """The size sold: the one asked for, else the product's default size.
    Products without sizes are sold as themselves (None)."""
    if not variants:
        if raw_id:
            raise _problem(422, "orders.variant_invalid", "This product has no sizes")
        return None
    if raw_id is None:
        return next((v for v in variants if v.is_default), variants[0])
    found = next((v for v in variants if v.id == raw_id), None)
    if found is None:
        raise _problem(422, "orders.variant_invalid", "That size isn't sold for this product")
    return found


def _choose_options(raw_ids: list[str], product_groups: list[Any]) -> list[tuple[Any, Any, int]]:
    """Validate chosen sizes/extras against the product's groups; returns
    (group, option, price delta) with prices from the catalog."""
    invalid = _problem(422, "orders.option_invalid", "An option doesn't belong to this product")
    wanted: list[str] = []
    for raw in raw_ids:
        if str(_uuid_or(raw, invalid)) not in wanted:
            wanted.append(str(_uuid_or(raw, invalid)))
    by_id = {o.id: (g, o) for g in product_groups for o in g.options}
    if any(w not in by_id for w in wanted):
        raise invalid
    chosen = [(by_id[w][0], by_id[w][1], by_id[w][1].price_delta_minor) for w in wanted]
    for g in product_groups:
        n = sum(1 for cg, _, _ in chosen if cg.id == g.id)
        if n > g.max_select:
            raise _problem(422, "orders.option_too_many", "Too many options in one group")
        if g.is_required and g.options and n == 0:
            # A required group with a default (e.g. size "Chico") uses it when nothing is chosen.
            default = next((o for o in g.options if o.is_default), None)
            if default is None:
                raise _problem(422, "orders.option_required", "A required option is missing")
            chosen.append((g, default, default.price_delta_minor))
    # Snapshot in menu order (size, milk, extras…), whatever order the client sent.
    rank = {o.id: i for i, (_, o) in enumerate(by_id.values())}
    return sorted(chosen, key=lambda c: rank[c[1].id])


def _history(
    s: Session, user: AuthenticatedUser, order_id: uuid.UUID, machine: str, frm: str | None, to: str
) -> None:
    _log(s, user.tenant_id, user.id, order_id, machine, frm, to)  # type: ignore[arg-type]


def _log(
    s: Session,
    tenant_id: uuid.UUID,
    actor_id: uuid.UUID | None,
    order_id: uuid.UUID,
    machine: str,
    frm: str | None,
    to: str,
) -> None:
    s.execute(
        text(
            "INSERT INTO kafium.order_status_history "
            "(tenant_id, order_id, machine, from_status, to_status, actor_user_id) "
            "VALUES (:tid, :oid, :m, :f, :t, :uid)"
        ),
        {"tid": tenant_id, "oid": order_id, "m": machine, "f": frm, "t": to, "uid": actor_id},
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
            text(
                "SELECT fulfillment_status, payment_status, version FROM kafium.orders "
                "WHERE id = :id FOR UPDATE"
            ),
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
        if body.to == "COMPLETED" and row.payment_status != "PAID":
            raise _problem(409, "orders.unpaid", "Charge the order before handing it over")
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
                "AND o.payment_status = 'PAID' "
                "GROUP BY p.method_code ORDER BY p.method_code"
            ),
            params,
        ).all()
        agg = s.execute(
            text(
                "SELECT count(*) AS n, COALESCE(sum(total_minor), 0) AS total "
                "FROM kafium.orders WHERE business_date = :d AND order_status <> 'CANCELLED' "
                "AND payment_status = 'PAID'"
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


RECENT_ORDERS = 5
DAYPARTS = ("morning", "afternoon", "evening")
# Repeat at least this often before a weekday or part of day counts as "usual".
MIN_ORDERS_FOR_HABIT = 3


def _habits(s: Session, cid: uuid.UUID, year: int | None = None) -> CustomerHabits:
    """All time (months = last 12 with orders) or one calendar year (months = Jan-Dec)."""
    rows = s.execute(
        text(
            "WITH local AS (SELECT o.placed_at AT TIME ZONE ts.time_zone AS at "
            "FROM kafium.orders o CROSS JOIN kafium.tenant_settings ts "
            "WHERE o.customer_id = :id AND o.order_status <> 'CANCELLED' "
            "AND (CAST(:y AS int) IS NULL OR "
            "extract(year FROM o.placed_at AT TIME ZONE ts.time_zone) = :y)) "
            "SELECT 'w' AS k, (extract(isodow FROM at)::int - 1)::text AS v, count(*) AS n "
            "FROM local GROUP BY 2 "
            "UNION ALL SELECT 'p', CASE WHEN extract(hour FROM at) < 12 THEN 'morning' "
            "WHEN extract(hour FROM at) < 18 THEN 'afternoon' ELSE 'evening' END, count(*) "
            "FROM local GROUP BY 2 "
            "UNION ALL SELECT 'm', to_char(at, 'YYYY-MM'), count(*) FROM local "
            "WHERE at >= date_trunc('month', (SELECT max(at) FROM local)) - interval '11 months' "
            "GROUP BY 2"
        ),
        {"id": cid, "y": year},
    ).all()
    weekday = [0] * 7
    parts = dict.fromkeys(DAYPARTS, 0)
    months: dict[str, int] = {}
    for r in rows:
        if r.k == "w":
            weekday[int(r.v)] = int(r.n)
        elif r.k == "p":
            parts[r.v] = int(r.n)
        else:
            months[r.v] = int(r.n)
    total = sum(weekday)
    by_month: list[tuple[str, int]] = []
    if year is not None and months:
        by_month = [
            (f"{year:04d}-{m:02d}", months.get(f"{year:04d}-{m:02d}", 0)) for m in range(1, 13)
        ]
    elif months:
        y, m = map(int, max(months).split("-"))
        for _ in range(12):
            key = f"{y:04d}-{m:02d}"
            by_month.append((key, months.get(key, 0)))
            y, m = (y, m - 1) if m > 1 else (y - 1, 12)
        by_month.reverse()

    def usual(counts: list[int]) -> int | None:
        # Only a clear habit: enough orders and one single most frequent value.
        best = max(counts)
        if total < MIN_ORDERS_FOR_HABIT or counts.count(best) > 1:
            return None
        return counts.index(best)

    part = usual([parts[p] for p in DAYPARTS])
    return CustomerHabits(
        orders=total,
        by_weekday=weekday,
        by_daypart=parts,
        by_month=by_month,
        top_weekday=usual(weekday),
        top_daypart=DAYPARTS[part] if part is not None else None,
    )


def customer_habits(
    user: AuthenticatedUser, customer_id: str, year: int | None = None
) -> CustomerHabits:
    not_found = _problem(404, "customers.not_found", "Customer not found")
    cid = _uuid_or(customer_id, not_found)
    with tenant_tx(tenant_context(user)) as s:
        found = s.execute(
            text("SELECT 1 FROM kafium.customers WHERE id = :id"), {"id": cid}
        ).one_or_none()
        if found is None:
            raise not_found
        habits = _habits(s, cid, year)
        # Same year filter, in the cafeteria's time zone, for money and rewards.
        in_year = (
            "(CAST(:y AS int) IS NULL OR extract(year FROM {col} AT TIME ZONE "
            "(SELECT time_zone FROM kafium.tenant_settings)) = :y)"
        )
        extra = s.execute(
            text(
                "SELECT (SELECT COALESCE(sum(total_minor), 0) FROM kafium.orders "  # noqa: S608 - fixed SQL fragments, values bound
                "WHERE customer_id = :id AND order_status <> 'CANCELLED' AND "
                + in_year.format(col="placed_at")
                + ") AS spent, "
                "(SELECT count(*) FROM kafium.loyalty_transactions t "
                "JOIN kafium.loyalty_accounts a ON a.id = t.account_id "
                "WHERE a.customer_id = :id AND t.type = 'REDEEM' AND "
                + in_year.format(col="t.created_at")
                + ") AS rewards, "
                "(SELECT max(t.created_at) FROM kafium.loyalty_transactions t "
                "JOIN kafium.loyalty_accounts a ON a.id = t.account_id "
                "WHERE a.customer_id = :id AND t.type = 'REDEEM' AND "
                + in_year.format(col="t.created_at")
                + ") AS last_at, "
                "(SELECT currency FROM kafium.tenant_settings) AS currency, "
                "(SELECT array_agg(DISTINCT extract(year FROM o.placed_at AT TIME ZONE "
                "ts.time_zone)::int) FROM kafium.orders o CROSS JOIN kafium.tenant_settings ts "
                "WHERE o.customer_id = :id AND o.order_status <> 'CANCELLED') AS years"
            ),
            {"id": cid, "y": year},
        ).one()
    habits.year = year
    habits.years = sorted(extra.years or [], reverse=True)
    habits.currency = extra.currency
    habits.spent_minor = int(extra.spent)
    habits.rewards_redeemed = int(extra.rewards)
    habits.last_reward_at = extra.last_at.isoformat() if extra.last_at else None
    return habits


def customer_activity(user: AuthenticatedUser, customer_id: str) -> CustomerActivity:
    """Last orders (to repeat), favourites and totals for one customer of this cafeteria.

    Cancelled orders are left out. Every query runs under the tenant's RLS, so
    a customer id from another cafeteria simply is not found.
    """
    not_found = _problem(404, "customers.not_found", "Customer not found")
    cid = _uuid_or(customer_id, not_found)
    with tenant_tx(tenant_context(user)) as s:
        if (
            s.execute(
                text("SELECT 1 FROM kafium.customers WHERE id = :id"), {"id": cid}
            ).one_or_none()
            is None
        ):
            raise not_found
        agg = s.execute(
            text(
                "SELECT count(*) AS visits, COALESCE(sum(total_minor), 0) AS spent, "
                "max(placed_at) AS last_at FROM kafium.orders "
                "WHERE customer_id = :id AND order_status <> 'CANCELLED'"
            ),
            {"id": cid},
        ).one()
        habits = _habits(s, cid)
        rewards = s.execute(
            text(
                "SELECT COALESCE(max(a.rewards_redeemed), 0) AS n, max(t.created_at) AS last_at "
                "FROM kafium.loyalty_accounts a LEFT JOIN kafium.loyalty_transactions t "
                "ON t.account_id = a.id AND t.type = 'REDEEM' WHERE a.customer_id = :id"
            ),
            {"id": cid},
        ).one()
        favourites = [
            FavouriteProduct(product_id=str(r.product_id), name=r.name, quantity=int(r.qty))
            for r in s.execute(
                text(
                    "SELECT i.product_id, (array_agg(i.product_name_snapshot "
                    "ORDER BY o.placed_at DESC))[1] AS name, sum(i.quantity) AS qty "
                    "FROM kafium.order_items i JOIN kafium.orders o ON o.id = i.order_id "
                    "WHERE o.customer_id = :id AND o.order_status <> 'CANCELLED' "
                    "GROUP BY i.product_id ORDER BY qty DESC, max(o.placed_at) DESC LIMIT 3"
                ),
                {"id": cid},
            )
        ]
        orders = s.execute(
            text(
                "SELECT o.id, o.order_number, o.placed_at, o.total_minor, "
                "o.loyalty_reward_applied, b.name AS branch_name FROM kafium.orders o "
                "JOIN kafium.branches b ON b.id = o.branch_id "
                "WHERE o.customer_id = :id AND o.order_status <> 'CANCELLED' "
                "ORDER BY o.placed_at DESC LIMIT :n"
            ),
            {"id": cid, "n": RECENT_ORDERS},
        ).all()
        ids = [o.id for o in orders]
        options: dict[uuid.UUID, list[tuple[str, dict[str, str]]]] = defaultdict(list)
        for m in s.execute(
            text(
                "SELECT m.order_item_id, m.option_id, m.option_name_snapshot "
                "FROM kafium.order_item_modifiers m "
                "JOIN kafium.order_items i ON i.id = m.order_item_id "
                "WHERE i.order_id = ANY(:ids) ORDER BY m.order_item_id, m.position"
            ),
            {"ids": ids},
        ):
            options[m.order_item_id].append((str(m.option_id), m.option_name_snapshot))
        lines: dict[uuid.UUID, list[RepeatLine]] = defaultdict(list)
        for it in s.execute(
            text(
                "SELECT id, order_id, product_id, product_name_snapshot, quantity, "
                "variant_id, variant_name_snapshot, "
                "line_total_minor, note FROM kafium.order_items "
                "WHERE order_id = ANY(:ids) ORDER BY order_id, line_no"
            ),
            {"ids": ids},
        ):
            chosen = options[it.id]
            lines[it.order_id].append(
                RepeatLine(
                    product_id=str(it.product_id),
                    name=it.product_name_snapshot,
                    variant_id=str(it.variant_id) if it.variant_id else None,
                    variant=it.variant_name_snapshot,
                    quantity=it.quantity,
                    option_ids=[o[0] for o in chosen],
                    options=[o[1] for o in chosen],
                    note=it.note,
                    line_total_minor=it.line_total_minor,
                )
            )
    visits = int(agg.visits)
    spent = int(agg.spent)
    return CustomerActivity(
        visits=visits,
        spent_minor=spent,
        avg_ticket_minor=spent // visits if visits else 0,
        last_visit_at=agg.last_at.isoformat() if agg.last_at else None,
        rewards_redeemed=int(rewards.n),
        last_reward_at=rewards.last_at.isoformat() if rewards.last_at else None,
        usual_weekday=habits.top_weekday,
        usual_daypart=habits.top_daypart,
        favourites=favourites,
        recent=[
            RecentOrder(
                id=str(o.id),
                number=o.order_number,
                placed_at=o.placed_at.isoformat(),
                branch_name=o.branch_name,
                total_minor=o.total_minor,
                reward_redeemed=o.loyalty_reward_applied,
                lines=lines[o.id],
            )
            for o in orders
        ],
    )
