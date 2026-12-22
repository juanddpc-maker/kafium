"""System roles every cafeteria gets (docs/DATABASE.md §4.2), shared by the dev
seed and Kafium Control's "new cafeteria"."""

from __future__ import annotations

import json
import uuid

from sqlalchemy import text
from sqlalchemy.orm import Session

# Phase 1 permissions per role. The permission catalog lives in the migrations.
_MANAGER_PERMISSIONS = (
    "admin.dashboard.read",
    "pos.access",
    "kitchen.access",
    "staff.manage",
    "catalog.read",
    "catalog.write",
    "orders.read",
    "customers.read",
    "customers.write",
    "loyalty.adjust",
    "settings.manage",
    "cash.manage",
    "cash.correct",
    "inventory.read",
    "inventory.write",
)
SYSTEM_ROLES: dict[str, tuple[dict[str, str], list[str]]] = {
    "owner": (
        {"es-MX": "Propietario", "en-US": "Owner"},
        [*_MANAGER_PERMISSIONS],
    ),
    "administrator": (
        {"es-MX": "Administrador", "en-US": "Administrator"},
        [*_MANAGER_PERMISSIONS],
    ),
    "cashier": (
        {"es-MX": "Cajero", "en-US": "Cashier"},
        ["pos.access", "catalog.read", "customers.read", "customers.write", "cash.manage"],
    ),
    "barista": (
        {"es-MX": "Barista", "en-US": "Barista"},
        ["kitchen.access", "catalog.read", "inventory.read"],
    ),
}


def ensure_system_roles(s: Session, tenant_id: uuid.UUID) -> dict[str, uuid.UUID]:
    """Creates the system roles (idempotent) and adds any missing permission."""
    ids: dict[str, uuid.UUID] = {}
    for key, (names, permissions) in SYSTEM_ROLES.items():
        role_id = s.execute(
            text(
                "INSERT INTO kafium.roles (tenant_id, key, name_i18n, is_system) "
                "VALUES (:tid, :key, CAST(:names AS jsonb), true) "
                "ON CONFLICT (tenant_id, key) DO UPDATE SET key = EXCLUDED.key RETURNING id"
            ),
            {"tid": tenant_id, "key": key, "names": json.dumps(names, ensure_ascii=False)},
        ).scalar_one()
        for code in permissions:
            s.execute(
                text(
                    "INSERT INTO kafium.role_permissions (tenant_id, role_id, permission_code) "
                    "VALUES (:tid, :rid, :code) ON CONFLICT DO NOTHING"
                ),
                {"tid": tenant_id, "rid": role_id, "code": code},
            )
        ids[key] = role_id
    return ids
