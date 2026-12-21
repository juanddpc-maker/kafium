"""Pedidos: look up orders already placed, with their payment and change.

Read-only. Owners and administrators (orders.read) search any date; a cashier
(pos.access only) sees today's orders, to answer "how much change did I give?"
at the counter. Everything runs under the tenant's RLS.
"""

from __future__ import annotations

import datetime as dt
import uuid
from typing import Any, Literal

from sqlalchemy import text

from app.core.db import tenant_tx
from app.core.errors import ProblemError
from app.modules.club.service import fold
from app.modules.identity.service import AuthenticatedUser, tenant_context
from app.modules.orders.schemas import OrderDetail, OrderList, OrderRow, TimelineEntry
from app.modules.orders.service import _load_orders

StatusFilter = Literal["open", "completed", "cancelled"]
MethodFilter = Literal["CASH", "CARD"]
PAGE_SIZE = 100
MAX_RANGE_DAYS = 366

_ACCENTS_FROM = "áàäâéèëêíìïîóòöôúùüûñç"
_ACCENTS_TO = "aaaaeeeeiiiioooouuuunc"
_FOLDED_NAME = f"translate(lower(c.display_name), '{_ACCENTS_FROM}', '{_ACCENTS_TO}')"
_FOLDED_LABEL = (
    f"translate(lower(coalesce(o.customer_label, '')), '{_ACCENTS_FROM}', '{_ACCENTS_TO}')"
)

_STATUS_SQL = {
    "open": "o.order_status = 'PLACED' AND o.fulfillment_status <> 'COMPLETED'",
    "completed": "o.order_status <> 'CANCELLED' AND o.fulfillment_status = 'COMPLETED'",
    "cancelled": "o.order_status = 'CANCELLED'",
}

# Who charged the order: the user who created it.
_CASHIER = "coalesce(u.display_name, u.username)"


def _problem(status: int, code: str, title: str) -> ProblemError:
    return ProblemError(status, code, title)


def _search(q: str, params: dict[str, Any]) -> str:
    """Order number, amount ($45 / 45.50), customer name, card code or the name on the cup."""
    term = q.strip()[:80]
    if not term:
        return ""
    parts: list[str] = []
    bare = term.lstrip("#").strip()
    if bare.isdigit() and len(bare) <= 9:
        params["num"] = int(bare)
        parts.append("o.order_number = :num")
    money = bare.lstrip("$").replace(",", "").strip()
    try:
        amount = round(float(money) * 100) if money and len(money) <= 12 else None
    except ValueError:
        amount = None
    if amount is not None and amount > 0:
        params["amount"] = amount
        parts.append("o.total_minor = :amount")
    words = [w.replace("%", "").replace("_", "") for w in fold(term).split()][:5]
    words = [w for w in words if w]
    if words:
        for i, w in enumerate(words):
            params[f"w{i}"] = f"%{w}%"
        parts.append(
            "(" + " AND ".join(f"{_FOLDED_NAME} LIKE :w{i}" for i in range(len(words))) + ")"
        )
        parts.append(
            "(" + " AND ".join(f"{_FOLDED_LABEL} LIKE :w{i}" for i in range(len(words))) + ")"
        )
    compact = "".join(ch for ch in term.upper() if ch.isalnum())
    if len(compact) >= 3:
        params["code"] = compact + "%"
        parts.append("replace(c.customer_code, '-', '') LIKE :code")
    return "AND (" + " OR ".join(parts) + ") " if parts else "AND false "


def list_orders(
    user: AuthenticatedUser,
    date_from: dt.date | None,
    date_to: dt.date | None,
    branch: str | None,
    q: str | None,
    status: StatusFilter | None,
    method: MethodFilter | None,
    customer_id: str | None,
    page: int,
) -> OrderList:
    with tenant_tx(tenant_context(user)) as s:
        settings = s.execute(
            text(
                "SELECT currency, (now() AT TIME ZONE time_zone)::date AS today "
                "FROM kafium.tenant_settings"
            )
        ).one()
        today: dt.date = settings.today
        today_only = not user.has("orders.read")
        if today_only:
            date_from = date_to = today
        date_to = date_to or today
        date_from = date_from or date_to
        if date_from > date_to:
            raise _problem(422, "orders.range_invalid", "From must be before to")
        if (date_to - date_from).days > MAX_RANGE_DAYS:
            raise _problem(422, "orders.range_too_long", "Pick at most one year")
        params: dict[str, Any] = {"from": date_from, "to": date_to}
        where = "WHERE o.business_date BETWEEN :from AND :to "
        if branch:
            params["branch"] = branch
            where += "AND b.code = :branch "
        if status:
            where += f"AND {_STATUS_SQL[status]} "
        if method:
            params["method"] = method
            where += "AND p.method_code = :method "
        if customer_id:
            try:
                params["cid"] = uuid.UUID(customer_id)
            except ValueError as exc:
                raise _problem(404, "customers.not_found", "Customer not found") from exc
            where += "AND o.customer_id = :cid "
        where += _search(q or "", params)
        base = (
            "FROM kafium.orders o JOIN kafium.branches b ON b.id = o.branch_id "
            "LEFT JOIN kafium.payments p ON p.order_id = o.id "
            "LEFT JOIN kafium.customers c ON c.id = o.customer_id "
            "LEFT JOIN kafium.tenant_users u ON u.id = o.created_by_user_id "
        )
        agg = s.execute(
            text(
                "SELECT count(*) AS n, COALESCE(sum(o.total_minor) FILTER "
                "(WHERE o.order_status <> 'CANCELLED'), 0) AS total " + base + where
            ),
            params,
        ).one()
        params["limit"] = PAGE_SIZE + 1
        params["offset"] = max(0, page - 1) * PAGE_SIZE
        rows = s.execute(
            text(
                "SELECT o.id, o.order_number, b.code AS branch_code, b.name AS branch_name, "  # noqa: S608
                "o.business_date, o.placed_at, o.fulfillment_status, o.order_status, "
                "c.display_name AS customer_name, c.customer_code, o.customer_label, "
                "o.total_minor, p.method_code, p.tendered_minor, "
                "COALESCE(p.change_minor, 0) AS change_minor, "
                f"{_CASHIER} AS cashier, "
                "(SELECT COALESCE(sum(i.quantity), 0) FROM kafium.order_items i "
                "WHERE i.order_id = o.id) AS items "
                + base
                + where
                + "ORDER BY o.placed_at DESC, o.order_number DESC LIMIT :limit OFFSET :offset"
            ),
            params,
        ).all()
    return OrderList(
        date_from=date_from.isoformat(),
        date_to=date_to.isoformat(),
        today=today.isoformat(),
        today_only=today_only,
        currency=settings.currency,
        count=agg.n,
        total_minor=int(agg.total),
        has_more=len(rows) > PAGE_SIZE,
        orders=[
            OrderRow(
                id=str(r.id),
                number=r.order_number,
                branch_code=r.branch_code,
                branch_name=r.branch_name,
                business_date=r.business_date.isoformat(),
                placed_at=r.placed_at.isoformat(),
                fulfillment_status=r.fulfillment_status,
                order_status=r.order_status,
                customer_name=r.customer_name,
                customer_code=r.customer_code,
                customer_label=r.customer_label,
                items=int(r.items),
                total_minor=r.total_minor,
                method=r.method_code,
                tendered_minor=r.tendered_minor,
                change_minor=r.change_minor,
                cashier=r.cashier,
            )
            for r in rows[:PAGE_SIZE]
        ],
    )


def order_detail(user: AuthenticatedUser, order_id: str) -> OrderDetail:
    not_found = _problem(404, "orders.not_found", "Order not found")
    try:
        oid = uuid.UUID(order_id)
    except ValueError as exc:
        raise not_found from exc
    with tenant_tx(tenant_context(user)) as s:
        head = s.execute(
            text(
                f"SELECT o.order_status, o.business_date, {_CASHIER} AS cashier, "  # noqa: S608
                "(now() AT TIME ZONE ts.time_zone)::date AS today "
                "FROM kafium.orders o CROSS JOIN kafium.tenant_settings ts "
                "LEFT JOIN kafium.tenant_users u ON u.id = o.created_by_user_id "
                "WHERE o.id = :id"
            ),
            {"id": oid},
        ).one_or_none()
        # A cashier only opens today's orders; same answer as a missing one.
        if head is None or (not user.has("orders.read") and head.business_date != head.today):
            raise not_found
        order = _load_orders(s, "WHERE o.id = :id", {"id": oid})[0]
        timeline = s.execute(
            text(
                f"SELECT h.machine, h.from_status, h.to_status, h.at, {_CASHIER} AS by "  # noqa: S608
                "FROM kafium.order_status_history h "
                "LEFT JOIN kafium.tenant_users u ON u.id = h.actor_user_id "
                "WHERE h.order_id = :id ORDER BY h.at, "
                "CASE h.machine WHEN 'ORDER' THEN 0 WHEN 'PAYMENT' THEN 1 ELSE 2 END, h.id"
            ),
            {"id": oid},
        ).all()
    return OrderDetail(
        order=order,
        order_status=head.order_status,
        cashier=head.cashier,
        timeline=[
            TimelineEntry(
                machine=t.machine,
                from_status=t.from_status,
                to_status=t.to_status,
                at=t.at.isoformat(),
                by=t.by,
            )
            for t in timeline
        ],
    )
