"""Catalog: categories and products. Staff writes need catalog.write; the
public menu reads only active, non-archived rows through public-scope RLS."""

from __future__ import annotations

import json
import uuid
from typing import Any

from sqlalchemy import text
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core.db import DbContext, Scope, tenant_tx
from app.core.errors import ProblemError
from app.modules.catalog.modifiers import load_groups, load_links
from app.modules.catalog.schemas import (
    CatalogOut,
    CategoryIn,
    CategoryOut,
    CategoryPatch,
    MenuCategory,
    MenuOut,
    MenuProduct,
    ProductIn,
    ProductOut,
    ProductPatch,
)
from app.modules.catalog.variants import load_variants
from app.modules.identity.service import AuthenticatedUser, tenant_context


def _not_found() -> ProblemError:
    return ProblemError(404, "catalog.not_found", "Not found")


def _conflict() -> ProblemError:
    return ProblemError(
        409, "catalog.version_conflict", "Someone else changed this item. Reload and try again."
    )


def _uuid(value: str) -> uuid.UUID:
    try:
        return uuid.UUID(value)
    except ValueError as exc:
        raise _not_found() from exc


def _currency(s: Session) -> str:
    return (
        s.execute(text("SELECT currency FROM kafium.tenant_settings")).scalar_one_or_none() or "MXN"
    )


def _product_out(r: Any) -> ProductOut:
    return ProductOut(
        id=str(r.id),
        category_id=str(r.category_id),
        name=r.name_i18n,
        description=r.description_i18n,
        price_minor=r.base_price_minor,
        sku=r.sku,
        is_active=r.is_active,
        is_loyalty_eligible=r.is_loyalty_eligible,
        display_order=r.display_order,
        version=r.version,
    )


def get_catalog(user: AuthenticatedUser) -> CatalogOut:
    with tenant_tx(tenant_context(user)) as s:
        cats = s.execute(
            text(
                "SELECT id, name_i18n, display_order, is_active, version FROM kafium.categories "
                "WHERE archived_at IS NULL ORDER BY display_order, name_i18n ->> 'es-MX'"
            )
        ).all()
        prods = s.execute(
            text(
                "SELECT * FROM kafium.products WHERE archived_at IS NULL "
                "ORDER BY display_order, name_i18n ->> 'es-MX'"
            )
        ).all()
        currency = _currency(s)
        groups = load_groups(s, active_only=False)
        links = load_links(s)
        sizes = load_variants(s)
    by_cat: dict[uuid.UUID, list[ProductOut]] = {}
    for p in prods:
        out = _product_out(p)
        out.modifier_group_ids = [str(g) for g in links.get(p.id, []) if g in groups]
        out.variants = sizes.get(p.id, [])
        by_cat.setdefault(p.category_id, []).append(out)
    return CatalogOut(
        currency=currency,
        modifier_groups=list(groups.values()),
        categories=[
            CategoryOut(
                id=str(c.id),
                name=c.name_i18n,
                display_order=c.display_order,
                is_active=c.is_active,
                version=c.version,
                products=by_cat.get(c.id, []),
            )
            for c in cats
        ],
    )


def create_category(user: AuthenticatedUser, body: CategoryIn) -> str:
    with tenant_tx(tenant_context(user)) as s:
        return str(
            s.execute(
                text(
                    "INSERT INTO kafium.categories (tenant_id, name_i18n, display_order, "
                    "is_active, created_by, updated_by) "
                    "VALUES (:tid, CAST(:name AS jsonb), :ord, :active, :uid, :uid) RETURNING id"
                ),
                {
                    "tid": user.tenant_id,
                    "name": json.dumps(body.name.as_json(), ensure_ascii=False),
                    "ord": body.display_order,
                    "active": body.is_active,
                    "uid": user.id,
                },
            ).scalar_one()
        )


# Only these tables and columns can be updated; the SQL is built from them alone.
_UPDATABLE = {
    "categories": {"name_i18n", "display_order", "is_active"},
    "products": {
        "name_i18n",
        "description_i18n",
        "base_price_minor",
        "is_active",
        "is_loyalty_eligible",
        "display_order",
        "sku",
        "category_id",
    },
}


def _versioned_update(
    s: Session, table: str, row_id: uuid.UUID, version: int, sets: dict[str, Any], user_id
) -> None:
    """Optimistic concurrency: the caller's version must match, then it goes up by one."""
    allowed = _UPDATABLE[table]
    if not set(sets) <= allowed:
        raise ValueError(f"column not updatable: {set(sets) - allowed}")
    select_sql = f"SELECT version FROM kafium.{table} WHERE id = :id AND archived_at IS NULL"  # noqa: S608
    current = s.execute(text(select_sql + " FOR UPDATE"), {"id": row_id}).scalar_one_or_none()
    if current is None:
        raise _not_found()
    if current != version:
        raise _conflict()
    assignments = "".join(f"{col} = {expr}, " for col, (expr, _) in sets.items())
    params = {f"p_{col}": value for col, (_, value) in sets.items()}
    update_sql = (
        f"UPDATE kafium.{table} SET {assignments}"  # noqa: S608
        "version = version + 1, updated_by = :uid WHERE id = :id"
    )
    s.execute(text(update_sql), {**params, "uid": user_id, "id": row_id})


def update_category(user: AuthenticatedUser, category_id: str, body: CategoryPatch) -> None:
    sets: dict[str, Any] = {}
    if body.name is not None:
        sets["name_i18n"] = (
            "CAST(:p_name_i18n AS jsonb)",
            json.dumps(body.name.as_json(), ensure_ascii=False),
        )
    if body.display_order is not None:
        sets["display_order"] = (":p_display_order", body.display_order)
    if body.is_active is not None:
        sets["is_active"] = (":p_is_active", body.is_active)
    with tenant_tx(tenant_context(user)) as s:
        _versioned_update(s, "categories", _uuid(category_id), body.version, sets, user.id)


def archive_category(user: AuthenticatedUser, category_id: str) -> None:
    cid = _uuid(category_id)
    with tenant_tx(tenant_context(user)) as s:
        exists = s.execute(
            text("SELECT 1 FROM kafium.categories WHERE id = :id AND archived_at IS NULL"),
            {"id": cid},
        ).first()
        if not exists:
            raise _not_found()
        in_use = s.execute(
            text(
                "SELECT count(*) FROM kafium.products "
                "WHERE category_id = :id AND archived_at IS NULL"
            ),
            {"id": cid},
        ).scalar_one()
        if in_use:
            raise ProblemError(
                409, "catalog.category_not_empty", "Move or archive its products first"
            )
        s.execute(
            text(
                "UPDATE kafium.categories SET archived_at = now(), updated_by = :uid, "
                "version = version + 1 WHERE id = :id"
            ),
            {"id": cid, "uid": user.id},
        )


def _check_category(s: Session, category_id: str) -> uuid.UUID:
    cid = _uuid(category_id)
    ok = s.execute(
        text("SELECT 1 FROM kafium.categories WHERE id = :id AND archived_at IS NULL"),
        {"id": cid},
    ).first()
    if not ok:
        raise ProblemError(422, "catalog.category_invalid", "Choose an existing category")
    return cid


def _sku_conflict() -> ProblemError:
    return ProblemError(409, "catalog.sku_taken", "Another product already uses this SKU")


def create_product(user: AuthenticatedUser, body: ProductIn) -> str:
    try:
        with tenant_tx(tenant_context(user)) as s:
            cid = _check_category(s, body.category_id)
            return str(
                s.execute(
                    text(
                        "INSERT INTO kafium.products (tenant_id, category_id, sku, name_i18n, "
                        "description_i18n, base_price_minor, is_active, is_loyalty_eligible, "
                        "display_order, created_by, updated_by) VALUES (:tid, :cid, :sku, "
                        "CAST(:name AS jsonb), CAST(:descr AS jsonb), :price, :active, :loyal, "
                        ":ord, :uid, :uid) RETURNING id"
                    ),
                    {
                        "tid": user.tenant_id,
                        "cid": cid,
                        "sku": body.sku,
                        "name": json.dumps(body.name.as_json(), ensure_ascii=False),
                        "descr": json.dumps(
                            body.description.as_json() if body.description else {},
                            ensure_ascii=False,
                        ),
                        "price": body.price_minor,
                        "active": body.is_active,
                        "loyal": body.is_loyalty_eligible,
                        "ord": body.display_order,
                        "uid": user.id,
                    },
                ).scalar_one()
            )
    except IntegrityError as exc:
        raise _sku_conflict() from exc


def update_product(user: AuthenticatedUser, product_id: str, body: ProductPatch) -> None:
    sets: dict[str, Any] = {}
    if body.name is not None:
        sets["name_i18n"] = (
            "CAST(:p_name_i18n AS jsonb)",
            json.dumps(body.name.as_json(), ensure_ascii=False),
        )
    if body.description is not None:
        sets["description_i18n"] = (
            "CAST(:p_description_i18n AS jsonb)",
            json.dumps(body.description.as_json(), ensure_ascii=False),
        )
    for field, column in (
        ("price_minor", "base_price_minor"),
        ("is_active", "is_active"),
        ("is_loyalty_eligible", "is_loyalty_eligible"),
        ("display_order", "display_order"),
    ):
        value = getattr(body, field)
        if value is not None:
            sets[column] = (f":p_{column}", value)
    if "sku" in body.model_fields_set:
        sets["sku"] = (":p_sku", body.sku)
    try:
        with tenant_tx(tenant_context(user)) as s:
            if body.category_id is not None:
                sets["category_id"] = (":p_category_id", _check_category(s, body.category_id))
            _versioned_update(s, "products", _uuid(product_id), body.version, sets, user.id)
    except IntegrityError as exc:
        raise _sku_conflict() from exc


def archive_product(user: AuthenticatedUser, product_id: str) -> None:
    with tenant_tx(tenant_context(user)) as s:
        updated = s.execute(
            text(
                "UPDATE kafium.products SET archived_at = now(), updated_by = :uid, "
                "version = version + 1 WHERE id = :id AND archived_at IS NULL"
            ),
            {"id": _uuid(product_id), "uid": user.id},
        ).rowcount
    if not updated:
        raise _not_found()


def public_menu(tenant_id: uuid.UUID) -> MenuOut:
    with tenant_tx(DbContext(scope=Scope.PUBLIC, tenant_id=tenant_id)) as s:
        cats = s.execute(
            text(
                "SELECT id, name_i18n FROM kafium.categories "
                "ORDER BY display_order, name_i18n ->> 'es-MX'"
            )
        ).all()
        prods = s.execute(
            text(
                "SELECT id, category_id, name_i18n, description_i18n, base_price_minor, "
                "is_loyalty_eligible FROM kafium.products "
                "ORDER BY display_order, name_i18n ->> 'es-MX'"
            )
        ).all()
        currency = _currency(s)
        groups = load_groups(s, active_only=True)
        links = load_links(s)
        sizes = load_variants(s)
    by_cat: dict[uuid.UUID, list[MenuProduct]] = {}
    for p in prods:
        by_cat.setdefault(p.category_id, []).append(
            MenuProduct(
                id=str(p.id),
                name=p.name_i18n,
                description=p.description_i18n,
                price_minor=p.base_price_minor,
                is_loyalty_eligible=p.is_loyalty_eligible,
                modifier_groups=[
                    groups[g] for g in links.get(p.id, []) if g in groups and groups[g].options
                ],
                variants=sizes.get(p.id, []),
            )
        )
    return MenuOut(
        currency=currency,
        categories=[
            MenuCategory(id=str(c.id), name=c.name_i18n, products=by_cat[c.id])
            for c in cats
            if by_cat.get(c.id)
        ],
    )
