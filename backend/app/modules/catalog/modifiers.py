"""Sizes and extras: modifier groups, their options and which products use them."""

from __future__ import annotations

import json
import uuid
from typing import Any

from sqlalchemy import text
from sqlalchemy.orm import Session

from app.core.db import tenant_tx
from app.core.errors import ProblemError
from app.modules.catalog.schemas import (
    GroupProductsIn,
    ModifierGroupIn,
    ModifierGroupOut,
    ModifierGroupPatch,
    ModifierOptionIn,
    ModifierOptionOut,
    ModifierOptionPatch,
    ProductGroupsIn,
)
from app.modules.identity.service import AuthenticatedUser, tenant_context


def _not_found() -> ProblemError:
    return ProblemError(404, "catalog.not_found", "Not found")


def _uuid(value: str) -> uuid.UUID:
    try:
        return uuid.UUID(value)
    except ValueError as exc:
        raise _not_found() from exc


def load_groups(s: Session, *, active_only: bool) -> dict[uuid.UUID, ModifierGroupOut]:
    """Non-archived groups with their options, in display order."""
    groups = s.execute(
        text(
            "SELECT * FROM kafium.modifier_groups WHERE archived_at IS NULL "
            "ORDER BY display_order, name_i18n ->> 'es-MX'"
        )
    ).all()
    options = s.execute(
        text(
            "SELECT * FROM kafium.modifier_options WHERE archived_at IS NULL "
            "AND (is_active OR NOT :active_only) "
            "ORDER BY display_order, price_delta_minor, name_i18n ->> 'es-MX'"
        ),
        {"active_only": active_only},
    ).all()
    by_group: dict[uuid.UUID, list[ModifierOptionOut]] = {}
    for o in options:
        by_group.setdefault(o.group_id, []).append(
            ModifierOptionOut(
                id=str(o.id),
                name=o.name_i18n,
                price_delta_minor=o.price_delta_minor,
                is_default=o.is_default,
                is_active=o.is_active,
                version=o.version,
            )
        )
    return {
        g.id: ModifierGroupOut(
            id=str(g.id),
            name=g.name_i18n,
            selection=g.selection,
            is_required=g.is_required,
            max_select=g.max_select,
            version=g.version,
            options=by_group.get(g.id, []),
        )
        for g in groups
    }


def load_links(s: Session) -> dict[uuid.UUID, list[uuid.UUID]]:
    links: dict[uuid.UUID, list[uuid.UUID]] = {}
    for r in s.execute(
        text(
            "SELECT product_id, group_id FROM kafium.product_modifier_groups ORDER BY display_order"
        )
    ):
        links.setdefault(r.product_id, []).append(r.group_id)
    return links


def _versioned(
    s: Session, table: str, row_id: uuid.UUID, version: int, sets: dict[str, Any]
) -> None:
    assert table in {"modifier_groups", "modifier_options"}
    current = s.execute(
        text(
            f"SELECT version FROM kafium.{table} "  # noqa: S608
            "WHERE id = :id AND archived_at IS NULL FOR UPDATE"
        ),
        {"id": row_id},
    ).scalar_one_or_none()
    if current is None:
        raise _not_found()
    if current != version:
        raise ProblemError(409, "catalog.version_conflict", "Someone else changed this item")
    assignments = "".join(f"{col} = {expr}, " for col, (expr, _) in sets.items())
    s.execute(
        text(f"UPDATE kafium.{table} SET {assignments}version = version + 1 WHERE id = :id"),  # noqa: S608
        {**{f"p_{c}": v for c, (_, v) in sets.items()}, "id": row_id},
    )


def _name(v: Any) -> tuple[str, str]:
    return "CAST(:p_name_i18n AS jsonb)", json.dumps(v.as_json(), ensure_ascii=False)


def create_group(user: AuthenticatedUser, body: ModifierGroupIn) -> str:
    with tenant_tx(tenant_context(user)) as s:
        gid = s.execute(
            text(
                "INSERT INTO kafium.modifier_groups (tenant_id, name_i18n, selection, "
                "is_required, max_select, display_order) "
                "VALUES (:tid, CAST(:n AS jsonb), :sel, :req, :max, :ord) RETURNING id"
            ),
            {
                "tid": user.tenant_id,
                "n": json.dumps(body.name.as_json(), ensure_ascii=False),
                "sel": body.selection,
                "req": body.is_required,
                "max": body.max_select,
                "ord": body.display_order,
            },
        ).scalar_one()
    return str(gid)


def update_group(user: AuthenticatedUser, group_id: str, body: ModifierGroupPatch) -> None:
    sets: dict[str, Any] = {}
    if body.name is not None:
        sets["name_i18n"] = _name(body.name)
    for field in ("is_required", "display_order"):
        if getattr(body, field) is not None:
            sets[field] = (f":p_{field}", getattr(body, field))
    with tenant_tx(tenant_context(user)) as s:
        gid = _uuid(group_id)
        if body.max_select is not None:
            selection = s.execute(
                text("SELECT selection FROM kafium.modifier_groups WHERE id = :id"), {"id": gid}
            ).scalar_one_or_none()
            sets["max_select"] = (":p_max_select", 1 if selection == "SINGLE" else body.max_select)
        _versioned(s, "modifier_groups", gid, body.version, sets)


def archive_group(user: AuthenticatedUser, group_id: str) -> None:
    gid = _uuid(group_id)
    with tenant_tx(tenant_context(user)) as s:
        done = s.execute(
            text(
                "UPDATE kafium.modifier_groups SET archived_at = now(), version = version + 1 "
                "WHERE id = :id AND archived_at IS NULL"
            ),
            {"id": gid},
        ).rowcount
        if not done:
            raise _not_found()
        s.execute(
            text("DELETE FROM kafium.product_modifier_groups WHERE group_id = :id"), {"id": gid}
        )


def create_option(user: AuthenticatedUser, group_id: str, body: ModifierOptionIn) -> str:
    gid = _uuid(group_id)
    with tenant_tx(tenant_context(user)) as s:
        selection = s.execute(
            text(
                "SELECT selection FROM kafium.modifier_groups "
                "WHERE id = :id AND archived_at IS NULL"
            ),
            {"id": gid},
        ).scalar_one_or_none()
        if selection is None:
            raise _not_found()
        if body.is_default and selection == "SINGLE":
            s.execute(
                text("UPDATE kafium.modifier_options SET is_default = false WHERE group_id = :g"),
                {"g": gid},
            )
        oid = s.execute(
            text(
                "INSERT INTO kafium.modifier_options (tenant_id, group_id, name_i18n, "
                "price_delta_minor, is_default, display_order) "
                "VALUES (:tid, :g, CAST(:n AS jsonb), :p, :d, :o) RETURNING id"
            ),
            {
                "tid": user.tenant_id,
                "g": gid,
                "n": json.dumps(body.name.as_json(), ensure_ascii=False),
                "p": body.price_delta_minor,
                "d": body.is_default,
                "o": body.display_order,
            },
        ).scalar_one()
    return str(oid)


def update_option(user: AuthenticatedUser, option_id: str, body: ModifierOptionPatch) -> None:
    sets: dict[str, Any] = {}
    if body.name is not None:
        sets["name_i18n"] = _name(body.name)
    for field in ("price_delta_minor", "is_default", "is_active", "display_order"):
        if getattr(body, field) is not None:
            sets[field] = (f":p_{field}", getattr(body, field))
    oid = _uuid(option_id)
    with tenant_tx(tenant_context(user)) as s:
        if body.is_default:
            s.execute(
                text(
                    "UPDATE kafium.modifier_options o SET is_default = false "
                    "FROM kafium.modifier_groups g WHERE g.id = o.group_id "
                    "AND g.selection = 'SINGLE' AND o.id <> :id AND o.group_id = "
                    "(SELECT group_id FROM kafium.modifier_options WHERE id = :id)"
                ),
                {"id": oid},
            )
        _versioned(s, "modifier_options", oid, body.version, sets)


def archive_option(user: AuthenticatedUser, option_id: str) -> None:
    with tenant_tx(tenant_context(user)) as s:
        done = s.execute(
            text(
                "UPDATE kafium.modifier_options SET archived_at = now(), version = version + 1 "
                "WHERE id = :id AND archived_at IS NULL"
            ),
            {"id": _uuid(option_id)},
        ).rowcount
    if not done:
        raise _not_found()


def set_product_groups(user: AuthenticatedUser, product_id: str, body: ProductGroupsIn) -> None:
    pid = _uuid(product_id)
    invalid = ProblemError(422, "catalog.group_invalid", "Unknown size/extra group")
    ids: list[uuid.UUID] = []
    for raw in body.group_ids:
        try:
            gid = uuid.UUID(raw)
        except ValueError as exc:
            raise invalid from exc
        if gid not in ids:
            ids.append(gid)
    with tenant_tx(tenant_context(user)) as s:
        if not s.execute(
            text("SELECT 1 FROM kafium.products WHERE id = :id AND archived_at IS NULL"),
            {"id": pid},
        ).first():
            raise _not_found()
        found = set(
            s.execute(
                text(
                    "SELECT id FROM kafium.modifier_groups WHERE id = ANY(:ids) "
                    "AND archived_at IS NULL"
                ),
                {"ids": ids},
            ).scalars()
        )
        if found != set(ids):
            raise invalid
        s.execute(
            text("DELETE FROM kafium.product_modifier_groups WHERE product_id = :id"), {"id": pid}
        )
        for order, gid in enumerate(ids):
            s.execute(
                text(
                    "INSERT INTO kafium.product_modifier_groups "
                    "(tenant_id, product_id, group_id, display_order) VALUES (:t, :p, :g, :o)"
                ),
                {"t": user.tenant_id, "p": pid, "g": gid, "o": order},
            )


def set_group_products(user: AuthenticatedUser, group_id: str, body: GroupProductsIn) -> None:
    """Choose, from the group's side, which products offer it (e.g. "Extras" on every drink).

    Products keep their other groups; a newly linked group goes last on that product.
    """
    gid = _uuid(group_id)
    invalid = ProblemError(422, "catalog.product_invalid", "Unknown product")
    ids: list[uuid.UUID] = []
    for raw in body.product_ids:
        try:
            pid = uuid.UUID(raw)
        except ValueError as exc:
            raise invalid from exc
        if pid not in ids:
            ids.append(pid)
    with tenant_tx(tenant_context(user)) as s:
        if not s.execute(
            text(
                "SELECT 1 FROM kafium.modifier_groups WHERE id = :id AND archived_at IS NULL "
                "FOR UPDATE"
            ),
            {"id": gid},
        ).first():
            raise _not_found()
        found = set(
            s.execute(
                text("SELECT id FROM kafium.products WHERE id = ANY(:ids) AND archived_at IS NULL"),
                {"ids": ids},
            ).scalars()
        )
        if found != set(ids):
            raise invalid
        s.execute(
            text(
                "DELETE FROM kafium.product_modifier_groups "
                "WHERE group_id = :g AND NOT (product_id = ANY(:ids))"
            ),
            {"g": gid, "ids": ids},
        )
        s.execute(
            text(
                "INSERT INTO kafium.product_modifier_groups "
                "(tenant_id, product_id, group_id, display_order) "
                "SELECT :t, p, :g, COALESCE((SELECT max(display_order) + 1 "
                "FROM kafium.product_modifier_groups l WHERE l.product_id = p), 0) "
                "FROM unnest(CAST(:ids AS uuid[])) AS p "
                "ON CONFLICT (tenant_id, product_id, group_id) DO NOTHING"
            ),
            {"t": user.tenant_id, "g": gid, "ids": ids},
        )
