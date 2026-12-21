"""Sales reports (by business date in the cafeteria's time zone) and corte de caja.

All amounts come from the stored orders and payments; nothing is trusted from
the client except the counted cash at close.
"""

from __future__ import annotations

import uuid
from datetime import date, timedelta
from typing import Any

from sqlalchemy import text
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core.db import tenant_tx
from app.core.errors import ProblemError
from app.modules.identity.service import AuthenticatedUser, tenant_context
from app.modules.reports.schemas import (
    CashCloseIn,
    CashOpenIn,
    CashSessionOut,
    CashView,
    DayRow,
    HourRow,
    MethodRow,
    OptionRow,
    ProductRow,
    SalesReport,
    Totals,
)

MAX_DAYS = 366
_PAID = "o.order_status <> 'CANCELLED'"


def _problem(status: int, code: str, title: str) -> ProblemError:
    return ProblemError(status, code, title)


def _branch_id(s: Session, code: str | None) -> uuid.UUID | None:
    if not code:
        return None
    bid = s.execute(
        text("SELECT id FROM kafium.branches WHERE code = :c AND archived_at IS NULL"),
        {"c": code},
    ).scalar()
    if bid is None:
        raise _problem(422, "reports.branch_invalid", "Unknown branch")
    return bid


def sales_report(
    user: AuthenticatedUser, date_from: date | None, date_to: date | None, branch: str | None
) -> SalesReport:
    with tenant_tx(tenant_context(user)) as s:
        st = s.execute(
            text(
                "SELECT currency, time_zone, (now() AT TIME ZONE time_zone)::date AS today "
                "FROM kafium.tenant_settings"
            )
        ).one()
        d_to = date_to or st.today
        d_from = date_from or d_to - timedelta(days=6)
        if d_from > d_to:
            raise _problem(422, "reports.range_invalid", "'from' is after 'to'")
        if (d_to - d_from).days >= MAX_DAYS:
            raise _problem(422, "reports.range_too_long", "Pick at most one year")
        bid = _branch_id(s, branch)
        where = (
            f"o.business_date BETWEEN :f AND :t AND {_PAID} "
            "AND (CAST(:b AS uuid) IS NULL OR o.branch_id = CAST(:b AS uuid))"
        )
        p: dict[str, Any] = {"f": d_from, "t": d_to, "b": bid, "tz": st.time_zone}

        agg = s.execute(
            text(
                "SELECT count(*) AS n, COALESCE(sum(total_minor), 0) AS sales, "  # noqa: S608 - fixed SQL fragments, values bound
                "COALESCE(sum(discount_minor), 0) AS disc, COALESCE(sum(tax_minor), 0) AS tax "
                f"FROM kafium.orders o WHERE {where}"
            ),
            p,
        ).one()
        items = s.execute(
            text(
                "SELECT COALESCE(sum(i.quantity), 0) FROM kafium.order_items i "  # noqa: S608 - fixed SQL fragments, values bound
                f"JOIN kafium.orders o ON o.id = i.order_id WHERE {where}"
            ),
            p,
        ).scalar_one()
        days = {
            r.d: r
            for r in s.execute(
                text(
                    "SELECT o.business_date AS d, count(*) AS n, sum(o.total_minor) AS sales "  # noqa: S608 - fixed SQL fragments, values bound
                    f"FROM kafium.orders o WHERE {where} GROUP BY 1"
                ),
                p,
            )
        }
        hours = s.execute(
            text(
                "SELECT extract(hour FROM o.placed_at AT TIME ZONE :tz)::int AS h, "  # noqa: S608 - fixed SQL fragments, values bound
                "count(*) AS n, sum(o.total_minor) AS sales "
                f"FROM kafium.orders o WHERE {where} GROUP BY 1 ORDER BY 1"
            ),
            p,
        ).all()
        products = s.execute(
            text(
                "SELECT i.product_id, i.variant_id, (array_agg(i.product_name_snapshot "  # noqa: S608 - fixed SQL fragments, values bound
                "ORDER BY o.placed_at DESC))[1] AS name, (array_agg(i.variant_name_snapshot "
                "ORDER BY o.placed_at DESC))[1] AS variant, sum(i.quantity) AS qty, "
                "sum(i.line_total_minor) AS sales FROM kafium.order_items i "
                f"JOIN kafium.orders o ON o.id = i.order_id WHERE {where} "
                "GROUP BY i.product_id, i.variant_id ORDER BY sales DESC, qty DESC LIMIT 20"
            ),
            p,
        ).all()
        options = s.execute(
            text(
                "SELECT m.option_id, (array_agg(m.option_name_snapshot))[1] AS name, "  # noqa: S608 - fixed SQL fragments, values bound
                "sum(i.quantity) AS qty, sum(m.price_delta_minor * i.quantity) AS sales "
                "FROM kafium.order_item_modifiers m "
                "JOIN kafium.order_items i ON i.id = m.order_item_id "
                f"JOIN kafium.orders o ON o.id = i.order_id WHERE {where} "
                "GROUP BY m.option_id ORDER BY qty DESC LIMIT 10"
            ),
            p,
        ).all()
        methods = s.execute(
            text(
                "SELECT pm.method_code, count(*) AS n, sum(pm.amount_minor) AS total "  # noqa: S608 - fixed SQL fragments, values bound
                "FROM kafium.payments pm JOIN kafium.orders o ON o.id = pm.order_id "
                f"WHERE {where} GROUP BY 1 ORDER BY 1"
            ),
            p,
        ).all()

    n, sales = int(agg.n), int(agg.sales)
    by_day = []
    d = d_from
    while d <= d_to:  # every day, zeros included, so the chart has no gaps
        r = days.get(d)
        by_day.append(
            DayRow(
                date=d.isoformat(),
                orders=int(r.n) if r else 0,
                sales_minor=int(r.sales) if r else 0,
            )
        )
        d += timedelta(days=1)
    return SalesReport(
        currency=st.currency,
        date_from=d_from.isoformat(),
        date_to=d_to.isoformat(),
        branch_code=branch or None,
        totals=Totals(
            orders=n,
            sales_minor=sales,
            avg_ticket_minor=(sales + n // 2) // n if n else 0,
            discount_minor=int(agg.disc),
            tax_minor=int(agg.tax),
            items=int(items),
        ),
        by_day=by_day,
        by_hour=[HourRow(hour=r.h, orders=r.n, sales_minor=int(r.sales)) for r in hours],
        by_product=[
            ProductRow(
                name=r.name, variant=r.variant, quantity=int(r.qty), sales_minor=int(r.sales)
            )
            for r in products
        ],
        by_option=[
            OptionRow(name=r.name, quantity=int(r.qty), sales_minor=int(r.sales)) for r in options
        ],
        by_method=[
            MethodRow(method=r.method_code, orders=r.n, total_minor=int(r.total)) for r in methods
        ],
    )


# Corte de caja -------------------------------------------------------------------

_SESSION_SELECT = (
    "SELECT cs.*, b.code AS branch_code, b.name AS branch_name, "
    "uo.display_name AS opened_name, uc.display_name AS closed_name "
    "FROM kafium.cash_sessions cs JOIN kafium.branches b ON b.id = cs.branch_id "
    "LEFT JOIN kafium.tenant_users uo ON uo.id = cs.opened_by "
    "LEFT JOIN kafium.tenant_users uc ON uc.id = cs.closed_by "
)


def _live(s: Session, branch_id: uuid.UUID, since: Any) -> tuple[int, int, int]:
    """Cash and card taken at this branch since the drawer opened."""
    r = s.execute(
        text(
            "SELECT COALESCE(sum(pm.amount_minor) FILTER (WHERE pm.method_code = 'CASH'), 0) "  # noqa: S608 - fixed SQL fragments, values bound
            "AS cash, COALESCE(sum(pm.amount_minor) FILTER (WHERE pm.method_code = 'CARD'), 0) "
            "AS card, count(DISTINCT o.id) AS n FROM kafium.payments pm "
            "JOIN kafium.orders o ON o.id = pm.order_id "
            f"WHERE o.branch_id = :b AND pm.created_at >= :since AND {_PAID}"
        ),
        {"b": branch_id, "since": since},
    ).one()
    return int(r.cash), int(r.card), int(r.n)


def _session_out(s: Session, r: Any) -> CashSessionOut:
    if r.status == "OPEN":
        cash, card, n = _live(s, r.branch_id, r.opened_at)
        expected = r.opening_float_minor + cash
    else:
        cash, card, n = r.cash_sales_minor, r.card_sales_minor, r.orders_count
        expected = r.expected_minor
    return CashSessionOut(
        id=str(r.id),
        branch_code=r.branch_code,
        branch_name=r.branch_name,
        status=r.status,
        opened_at=r.opened_at,
        opened_by=r.opened_name,
        opening_float_minor=r.opening_float_minor,
        closed_at=r.closed_at,
        closed_by=r.closed_name,
        cash_sales_minor=cash,
        card_sales_minor=card,
        orders_count=n,
        expected_minor=expected,
        counted_minor=r.counted_minor,
        difference_minor=r.difference_minor,
        note=r.note,
    )


def cash_view(user: AuthenticatedUser, branch: str) -> CashView:
    with tenant_tx(tenant_context(user)) as s:
        bid = _branch_id(s, branch)
        currency = s.execute(text("SELECT currency FROM kafium.tenant_settings")).scalar_one()
        rows = s.execute(
            text(_SESSION_SELECT + "WHERE cs.branch_id = :b ORDER BY cs.opened_at DESC LIMIT 11"),
            {"b": bid},
        ).all()
        open_row = next((r for r in rows if r.status == "OPEN"), None)
        return CashView(
            currency=currency,
            open=_session_out(s, open_row) if open_row else None,
            recent=[_session_out(s, r) for r in rows if r.status == "CLOSED"][:10],
        )


def open_cash(user: AuthenticatedUser, body: CashOpenIn, key: uuid.UUID) -> CashSessionOut:
    try:
        with tenant_tx(tenant_context(user)) as s:
            bid = _branch_id(s, body.branch_code)
            assert bid is not None
            same = s.execute(
                text(_SESSION_SELECT + "WHERE cs.open_key = :k"), {"k": key}
            ).one_or_none()
            if same is not None:  # retried request: same session back
                return _session_out(s, same)
            sid = s.execute(
                text(
                    "INSERT INTO kafium.cash_sessions (tenant_id, branch_id, opened_by, "
                    "opening_float_minor, open_key) VALUES (:t, :b, :u, :f, :k) RETURNING id"
                ),
                {
                    "t": user.tenant_id,
                    "b": bid,
                    "u": user.id,
                    "f": body.opening_float_minor,
                    "k": key,
                },
            ).scalar_one()
            row = s.execute(text(_SESSION_SELECT + "WHERE cs.id = :id"), {"id": sid}).one()
            return _session_out(s, row)
    except IntegrityError as exc:
        raise _problem(409, "cash.already_open", "This branch already has an open drawer") from exc


def close_cash(
    user: AuthenticatedUser, session_id: str, body: CashCloseIn, key: uuid.UUID
) -> CashSessionOut:
    try:
        sid = uuid.UUID(session_id)
    except ValueError as exc:
        raise _problem(404, "cash.not_found", "Cash session not found") from exc
    with tenant_tx(tenant_context(user)) as s:
        row = s.execute(
            text(_SESSION_SELECT + "WHERE cs.id = :id FOR UPDATE OF cs"), {"id": sid}
        ).one_or_none()
        if row is None:
            raise _problem(404, "cash.not_found", "Cash session not found")
        if row.status == "CLOSED":
            if row.close_key == key:  # retried request
                return _session_out(s, row)
            raise _problem(409, "cash.already_closed", "This drawer is already closed")
        cash, card, n = _live(s, row.branch_id, row.opened_at)
        expected = row.opening_float_minor + cash
        s.execute(
            text(
                "UPDATE kafium.cash_sessions SET status = 'CLOSED', closed_by = :u, "
                "closed_at = now(), close_key = :k, counted_minor = :c, cash_sales_minor = :cash, "
                "card_sales_minor = :card, orders_count = :n, expected_minor = :e, "
                "difference_minor = :c - :e, note = :note WHERE id = :id"
            ),
            {
                "u": user.id,
                "k": key,
                "c": body.counted_minor,
                "cash": cash,
                "card": card,
                "n": n,
                "e": expected,
                "note": body.note,
                "id": sid,
            },
        )
        row = s.execute(text(_SESSION_SELECT + "WHERE cs.id = :id"), {"id": sid}).one()
        return _session_out(s, row)
