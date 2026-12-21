"""Inventory. Stock is never stored: it is the sum of the append-only ledger
for a supply at a branch. Every movement needs an Idempotency-Key."""

from __future__ import annotations

import hashlib
import json
import uuid
from decimal import Decimal
from typing import Any

from sqlalchemy import text
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core.db import tenant_tx
from app.core.errors import ProblemError
from app.modules.identity.service import AuthenticatedUser, tenant_context
from app.modules.inventory.schemas import (
    MovementIn,
    MovementOut,
    StockRow,
    StockView,
    SupplyIn,
    SupplyPatch,
)


def _problem(status: int, code: str, title: str) -> ProblemError:
    return ProblemError(status, code, title)


def _not_found() -> ProblemError:
    return _problem(404, "inventory.not_found", "Supply not found")


def _uuid(raw: str) -> uuid.UUID:
    try:
        return uuid.UUID(raw)
    except ValueError as exc:
        raise _not_found() from exc


def _branch(s: Session, code: str) -> uuid.UUID:
    bid = s.execute(
        text("SELECT id FROM kafium.branches WHERE code = :c AND archived_at IS NULL"),
        {"c": code},
    ).scalar()
    if bid is None:
        raise _problem(422, "inventory.branch_invalid", "Unknown branch")
    return bid


def _stock(s: Session, branch_id: uuid.UUID, supply_id: uuid.UUID) -> Decimal:
    return s.execute(
        text(
            "SELECT COALESCE(sum(quantity_delta), 0) FROM kafium.inventory_movements "
            "WHERE branch_id = :b AND supply_id = :s"
        ),
        {"b": branch_id, "s": supply_id},
    ).scalar_one()


def stock_view(user: AuthenticatedUser, branch: str) -> StockView:
    with tenant_tx(tenant_context(user)) as s:
        bid = _branch(s, branch)
        currency = s.execute(text("SELECT currency FROM kafium.tenant_settings")).scalar_one()
        rows = s.execute(
            text(
                "SELECT sp.id, sp.name, sp.unit, sp.min_stock, sp.version, "
                "COALESCE(sum(m.quantity_delta), 0) AS stock, max(m.created_at) AS last_at, "
                "(SELECT r.unit_cost_minor FROM kafium.inventory_movements r "
                " WHERE r.supply_id = sp.id AND r.kind = 'RECEIPT' "
                " AND r.unit_cost_minor IS NOT NULL ORDER BY r.created_at DESC LIMIT 1) AS cost "
                "FROM kafium.supplies sp LEFT JOIN kafium.inventory_movements m "
                "  ON m.supply_id = sp.id AND m.branch_id = :b "
                "WHERE sp.archived_at IS NULL GROUP BY sp.id ORDER BY lower(sp.name)"
            ),
            {"b": bid},
        ).all()
    return StockView(
        branch_code=branch,
        currency=currency,
        supplies=[
            StockRow(
                id=str(r.id),
                name=r.name,
                unit=r.unit,
                min_stock=r.min_stock,
                stock=r.stock,
                is_low=r.min_stock > 0 and r.stock <= r.min_stock,
                last_cost_minor=r.cost,
                last_movement_at=r.last_at,
                version=r.version,
            )
            for r in rows
        ],
    )


def create_supply(user: AuthenticatedUser, body: SupplyIn) -> str:
    try:
        with tenant_tx(tenant_context(user)) as s:
            return str(
                s.execute(
                    text(
                        "INSERT INTO kafium.supplies (tenant_id, name, unit, min_stock) "
                        "VALUES (:t, :n, :u, :m) RETURNING id"
                    ),
                    {"t": user.tenant_id, "n": body.name, "u": body.unit, "m": body.min_stock},
                ).scalar_one()
            )
    except IntegrityError as exc:
        raise _problem(409, "inventory.name_taken", "A supply with that name exists") from exc


def update_supply(user: AuthenticatedUser, supply_id: str, body: SupplyPatch) -> None:
    sid = _uuid(supply_id)
    try:
        with tenant_tx(tenant_context(user)) as s:
            n = s.execute(
                text(
                    "UPDATE kafium.supplies SET name = coalesce(:n, name), "
                    "min_stock = coalesce(:m, min_stock), version = version + 1 "
                    "WHERE id = :id AND version = :v AND archived_at IS NULL"
                ),
                {"n": body.name, "m": body.min_stock, "id": sid, "v": body.version},
            ).rowcount
            if n != 1:
                exists = s.execute(
                    text("SELECT 1 FROM kafium.supplies WHERE id = :id AND archived_at IS NULL"),
                    {"id": sid},
                ).first()
                if not exists:
                    raise _not_found()
                raise _problem(409, "inventory.version_conflict", "Someone else changed this")
    except IntegrityError as exc:
        raise _problem(409, "inventory.name_taken", "A supply with that name exists") from exc


def archive_supply(user: AuthenticatedUser, supply_id: str) -> None:
    sid = _uuid(supply_id)
    with tenant_tx(tenant_context(user)) as s:
        n = s.execute(
            text(
                "UPDATE kafium.supplies SET archived_at = now(), version = version + 1 "
                "WHERE id = :id AND archived_at IS NULL"
            ),
            {"id": sid},
        ).rowcount
        if n != 1:
            raise _not_found()


_MOVEMENT_SELECT = (
    "SELECT m.*, sp.name AS supply_name, sp.unit, b.code AS branch_code, "
    "u.display_name AS by_name FROM kafium.inventory_movements m "
    "JOIN kafium.supplies sp ON sp.id = m.supply_id "
    "JOIN kafium.branches b ON b.id = m.branch_id "
    "LEFT JOIN kafium.tenant_users u ON u.id = m.created_by "
)


def _movement_out(r: Any) -> MovementOut:
    return MovementOut(
        id=str(r.id),
        supply_name=r.supply_name,
        unit=r.unit,
        branch_code=r.branch_code,
        kind=r.kind,
        quantity_delta=r.quantity_delta,
        counted_quantity=r.counted_quantity,
        unit_cost_minor=r.unit_cost_minor,
        reason=r.reason,
        created_by=r.by_name,
        created_at=r.created_at,
    )


def _request_hash(body: MovementIn) -> str:
    canonical = json.dumps(body.model_dump(mode="json"), sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(canonical.encode()).hexdigest()


def record_movement(
    user: AuthenticatedUser, body: MovementIn, key: uuid.UUID
) -> tuple[MovementOut, bool]:
    """Returns (movement, replayed)."""
    request_hash = _request_hash(body)
    with tenant_tx(tenant_context(user)) as s:
        prior = s.execute(
            text(_MOVEMENT_SELECT + "WHERE m.idempotency_key = :k"), {"k": key}
        ).one_or_none()
        if prior is not None:
            if prior.request_hash != request_hash:
                raise _problem(422, "idempotency.key_reused", "Key used with a different body")
            return _movement_out(prior), True

        bid = _branch(s, body.branch_code)
        sid = _uuid(body.supply_id)
        supply = s.execute(
            text(
                "SELECT id FROM kafium.supplies WHERE id = :id AND archived_at IS NULL "
                "FOR UPDATE"  # serialises movements of one supply
            ),
            {"id": sid},
        ).one_or_none()
        if supply is None:
            raise _not_found()
        current = _stock(s, bid, sid)
        counted = None
        cost = None
        if body.kind == "RECEIPT":
            if body.quantity <= 0:
                raise _problem(422, "inventory.quantity_invalid", "Quantity must be above 0")
            delta, cost = body.quantity, body.unit_cost_minor
        elif body.kind == "WASTE":
            if body.quantity <= 0:
                raise _problem(422, "inventory.quantity_invalid", "Quantity must be above 0")
            if body.quantity > current:
                raise _problem(422, "inventory.not_enough", "Not that much in stock")
            if not body.reason:
                raise _problem(422, "inventory.reason_required", "Say why it was thrown away")
            delta = -body.quantity
        else:
            counted = body.quantity
            delta = counted - current
        mid = s.execute(
            text(
                "INSERT INTO kafium.inventory_movements (tenant_id, branch_id, supply_id, kind, "
                "quantity_delta, counted_quantity, unit_cost_minor, reason, created_by, "
                "idempotency_key, request_hash) VALUES (:t, :b, :s, :k, :d, :c, :cost, :r, :u, "
                ":key, :h) RETURNING id"
            ),
            {
                "t": user.tenant_id,
                "b": bid,
                "s": sid,
                "k": body.kind,
                "d": delta,
                "c": counted,
                "cost": cost,
                "r": body.reason,
                "u": user.id,
                "key": key,
                "h": request_hash,
            },
        ).scalar_one()
        row = s.execute(text(_MOVEMENT_SELECT + "WHERE m.id = :id"), {"id": mid}).one()
        return _movement_out(row), False


def list_movements(user: AuthenticatedUser, branch: str) -> list[MovementOut]:
    with tenant_tx(tenant_context(user)) as s:
        bid = _branch(s, branch)
        rows = s.execute(
            text(_MOVEMENT_SELECT + "WHERE m.branch_id = :b ORDER BY m.created_at DESC LIMIT 50"),
            {"b": bid},
        ).all()
    return [_movement_out(r) for r in rows]
