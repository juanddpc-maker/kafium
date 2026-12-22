"""Cafeteria settings. Every query runs as the signed-in staff member's
tenant (RLS); the tenant id never comes from the client."""

from __future__ import annotations

import json
import uuid
from typing import Any

from sqlalchemy import text
from sqlalchemy.exc import IntegrityError

from app.core.db import tenant_tx
from app.core.errors import ProblemError
from app.modules.identity.service import AuthenticatedUser, tenant_context
from app.modules.settings.schemas import (
    BranchAddress,
    BranchAdminOut,
    BranchIn,
    BranchPatch,
    Colors,
    SettingsIn,
    SettingsOut,
)


def _not_found() -> ProblemError:
    return ProblemError(404, "settings.not_found", "Not found")


def _conflict() -> ProblemError:
    return ProblemError(409, "settings.version_conflict", "Someone else changed this")


def get_settings_for(user: AuthenticatedUser) -> SettingsOut:
    with tenant_tx(tenant_context(user)) as s:
        row = s.execute(
            text(
                "SELECT t.slug, t.commercial_name, b.tagline, b.color_primary, "
                "b.color_secondary, b.color_accent, b.color_background, b.version, "
                "st.time_zone, st.online_ordering_enabled FROM kafium.tenants t "
                "JOIN kafium.tenant_branding b ON b.tenant_id = t.id "
                "JOIN kafium.tenant_settings st ON st.tenant_id = t.id"
            )
        ).one()
    return SettingsOut(
        slug=row.slug,
        commercial_name=row.commercial_name,
        tagline=row.tagline or {},
        time_zone=row.time_zone,
        colors=Colors(
            primary=row.color_primary,
            secondary=row.color_secondary,
            accent=row.color_accent,
            background=row.color_background,
        ),
        version=row.version,
        online_ordering_enabled=row.online_ordering_enabled,
    )


def set_online_ordering(user: AuthenticatedUser, enabled: bool) -> SettingsOut:
    """Turn orders from the customer's link on or off."""
    with tenant_tx(tenant_context(user)) as s:
        s.execute(
            text(
                "UPDATE kafium.tenant_settings SET online_ordering_enabled = :e, "
                "version = version + 1"
            ),
            {"e": enabled},
        )
    return get_settings_for(user)


def update_settings(user: AuthenticatedUser, body: SettingsIn) -> SettingsOut:
    tagline = {k: v for k, v in (("es-MX", body.tagline_es), ("en-US", body.tagline_en)) if v}
    with tenant_tx(tenant_context(user)) as s:
        updated = s.execute(
            text(
                "UPDATE kafium.tenant_branding SET color_primary = :p, color_secondary = :s, "
                "color_accent = :a, color_background = :b, tagline = CAST(:tag AS jsonb), "
                "version = version + 1 WHERE version = :v"
            ),
            {
                "p": body.colors.primary,
                "s": body.colors.secondary,
                "a": body.colors.accent,
                "b": body.colors.background,
                "tag": json.dumps(tagline, ensure_ascii=False),
                "v": body.version,
            },
        ).rowcount
        if updated != 1:
            raise _conflict()
        s.execute(
            text("UPDATE kafium.tenants SET commercial_name = :n"), {"n": body.commercial_name}
        )
        s.execute(
            text("UPDATE kafium.tenant_settings SET time_zone = :tz, version = version + 1"),
            {"tz": body.time_zone},
        )
    return get_settings_for(user)


def _status(active: bool) -> str:
    return "ACTIVE" if active else "INACTIVE"


def _address_json(a: BranchAddress) -> str:
    return json.dumps(a.model_dump(exclude_none=True), ensure_ascii=False)


def _branch_out(r: Any) -> BranchAdminOut:
    return BranchAdminOut(
        id=str(r.id),
        code=r.code,
        name=r.name,
        time_zone=r.time_zone,
        is_active=r.status == "ACTIVE",
        version=r.version,
        address={k: v for k, v in (r.address or {}).items() if v not in (None, "")},
        phone=r.phone,
    )


def list_branches(user: AuthenticatedUser) -> list[BranchAdminOut]:
    with tenant_tx(tenant_context(user)) as s:
        rows = s.execute(
            text(
                "SELECT id, code, name, time_zone, status, version, address, phone "
                "FROM kafium.branches "
                "WHERE archived_at IS NULL ORDER BY status, name"
            )
        ).all()
    return [_branch_out(r) for r in rows]


def create_branch(user: AuthenticatedUser, body: BranchIn) -> str:
    try:
        with tenant_tx(tenant_context(user)) as s:
            return str(
                s.execute(
                    text(
                        "INSERT INTO kafium.branches (tenant_id, code, name, time_zone, "
                        "address, phone, created_by) "
                        "VALUES (:t, :c, :n, :tz, CAST(:a AS jsonb), :ph, :u) RETURNING id"
                    ),
                    {
                        "t": user.tenant_id,
                        "c": body.code,
                        "n": body.name,
                        "tz": body.time_zone,
                        "a": _address_json(body.address),
                        "ph": body.phone,
                        "u": user.id,
                    },
                ).scalar_one()
            )
    except IntegrityError as exc:
        raise ProblemError(409, "settings.branch_code_taken", "Branch code in use") from exc


def update_branch(user: AuthenticatedUser, branch_id: str, body: BranchPatch) -> None:
    try:
        bid = uuid.UUID(branch_id)
    except ValueError as exc:
        raise _not_found() from exc
    with tenant_tx(tenant_context(user)) as s:
        row = s.execute(
            text(
                "SELECT id, status, version FROM kafium.branches "
                "WHERE id = :id AND archived_at IS NULL FOR UPDATE"
            ),
            {"id": bid},
        ).one_or_none()
        if row is None:
            raise _not_found()
        if row.version != body.version:
            raise _conflict()
        if body.is_active is False and row.status == "ACTIVE":
            others = s.execute(
                text(
                    "SELECT count(*) FROM kafium.branches "
                    "WHERE status = 'ACTIVE' AND archived_at IS NULL AND id <> :id"
                ),
                {"id": bid},
            ).scalar_one()
            if others == 0:
                raise ProblemError(422, "settings.last_branch", "A cafeteria needs one open branch")
        s.execute(
            text(
                "UPDATE kafium.branches SET name = coalesce(:n, name), "
                "time_zone = coalesce(:tz, time_zone), status = coalesce(:st, status), "
                "address = coalesce(CAST(:a AS jsonb), address), "
                "phone = CASE WHEN :set_phone THEN :ph ELSE phone END, "
                "updated_by = :u, version = version + 1 WHERE id = :id"
            ),
            {
                "id": bid,
                "n": body.name,
                "tz": body.time_zone,
                "st": None if body.is_active is None else _status(body.is_active),
                "a": None if body.address is None else _address_json(body.address),
                "set_phone": "phone" in body.model_fields_set,
                "ph": body.phone,
                "u": user.id,
            },
        )
