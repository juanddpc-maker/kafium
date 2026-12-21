"""Sizes with their own price per product ("12 oz" $55, "16 oz" $65).

A product with no variants is sold as itself at its base price. Sizes are
saved as a set: rows left out are archived, so past order lines that point at
them keep working.
"""

from __future__ import annotations

import json
import uuid

from sqlalchemy import text
from sqlalchemy.orm import Session

from app.core.db import tenant_tx
from app.core.errors import ProblemError
from app.modules.catalog.schemas import ProductVariantsIn, VariantOut
from app.modules.identity.service import AuthenticatedUser, tenant_context


def load_variants(s: Session) -> dict[uuid.UUID, list[VariantOut]]:
    """Live sizes of every product in the current tenant, in display order."""
    out: dict[uuid.UUID, list[VariantOut]] = {}
    for v in s.execute(
        text(
            "SELECT id, product_id, name_i18n, price_minor, is_default "
            "FROM kafium.product_variants WHERE archived_at IS NULL "
            "ORDER BY product_id, display_order, price_minor"
        )
    ):
        out.setdefault(v.product_id, []).append(
            VariantOut(
                id=str(v.id), name=v.name_i18n, price_minor=v.price_minor, is_default=v.is_default
            )
        )
    return out


def set_product_variants(user: AuthenticatedUser, product_id: str, body: ProductVariantsIn) -> None:
    not_found = ProblemError(404, "catalog.not_found", "Not found")
    invalid = ProblemError(422, "catalog.variant_invalid", "Unknown size for this product")
    try:
        pid = uuid.UUID(product_id)
    except ValueError as exc:
        raise not_found from exc
    wanted: list[uuid.UUID | None] = []
    for v in body.variants:
        if v.id is None:
            wanted.append(None)
            continue
        try:
            wanted.append(uuid.UUID(v.id))
        except ValueError as exc:
            raise invalid from exc
    # The first size is the default unless another one is marked.
    default_at = next((i for i, v in enumerate(body.variants) if v.is_default), 0)

    with tenant_tx(tenant_context(user)) as s:
        if not s.execute(
            text("SELECT 1 FROM kafium.products WHERE id = :id AND archived_at IS NULL FOR UPDATE"),
            {"id": pid},
        ).first():
            raise not_found
        current = set(
            s.execute(
                text(
                    "SELECT id FROM kafium.product_variants "
                    "WHERE product_id = :p AND archived_at IS NULL"
                ),
                {"p": pid},
            ).scalars()
        )
        kept = {w for w in wanted if w is not None}
        if not kept <= current or len(kept) != sum(w is not None for w in wanted):
            raise invalid
        # Archive removed sizes and clear defaults first (one-default index).
        s.execute(
            text(
                "UPDATE kafium.product_variants SET "
                "archived_at = CASE WHEN id = ANY(:kept) THEN NULL ELSE now() END, "
                "is_default = false, version = version + 1 "
                "WHERE product_id = :p AND archived_at IS NULL"
            ),
            {"p": pid, "kept": list(kept)},
        )
        for order, (vid, v) in enumerate(zip(wanted, body.variants, strict=True)):
            params = {
                "t": user.tenant_id,
                "p": pid,
                "id": vid,
                "n": json.dumps(v.name.as_json(), ensure_ascii=False),
                "price": v.price_minor,
                "d": order == default_at,
                "o": order,
            }
            if vid is None:
                s.execute(
                    text(
                        "INSERT INTO kafium.product_variants (tenant_id, product_id, name_i18n, "
                        "price_minor, is_default, display_order) "
                        "VALUES (:t, :p, CAST(:n AS jsonb), :price, :d, :o)"
                    ),
                    params,
                )
            else:
                s.execute(
                    text(
                        "UPDATE kafium.product_variants SET name_i18n = CAST(:n AS jsonb), "
                        "price_minor = :price, is_default = :d, display_order = :o "
                        "WHERE id = :id"
                    ),
                    params,
                )
