"""Development seed data. Idempotent, development/test only, local DB only.

    python -m app.cli.seed [--database kafium_test]

Runs as kafium_app through the normal RLS context (platform scope for tenant
rows, system scope per tenant for branches), so the seeder obeys the same
isolation rules as the API. Existing rows are left untouched: running it
twice changes nothing, and local edits survive.

Phase 1 seeds structure (tenants, settings, branding, branches), the system
roles of each cafeteria and demo staff/Control accounts with the published
demo passwords below. They exist only in local databases; catalog, loyalty
and orders arrive with their phases.
"""

from __future__ import annotations

import argparse
import json
import sys
import uuid
from dataclasses import dataclass, field

from sqlalchemy import Engine, text

from app.core.config import ConfigurationError, get_settings
from app.core.db import ActorType, DbContext, Scope, build_engine, tenant_tx
from app.core.local_guard import assert_local_dev_database
from app.modules.club.service import DEFAULT_REWARD, post_ledger, token_hash
from app.modules.identity.passwords import check_policy, hash_password

# System roles every cafeteria gets (docs/DATABASE.md §4.2) and their
# Phase 1 permissions. The permission catalog itself lives in migration 0004.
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


@dataclass(frozen=True)
class SeedUser:
    username: str
    display_name: str
    role: str
    # Local demo only, published in README so anyone can try the app. The
    # seeder refuses non-local databases (assert_local_dev_database).
    password: str


@dataclass(frozen=True)
class SeedProduct:
    name: str
    name_en: str
    price_pesos: int  # whole pesos for readability; stored as centavos
    loyalty: bool = False
    description: str = ""
    # (es-MX, en-US, absolute price in whole pesos); the first is the default.
    sizes: tuple[tuple[str, str, int], ...] = ()


@dataclass(frozen=True)
class SeedCategory:
    name: str
    name_en: str
    products: list[SeedProduct]


@dataclass(frozen=True)
class SeedModifierGroup:
    name: str
    name_en: str
    selection: str  # SINGLE | MULTIPLE
    required: bool
    # (es-MX, en-US, price delta in whole pesos, default)
    options: list[tuple[str, str, int, bool]]
    products: list[str]  # es-MX product names that use this group
    max_select: int = 1


@dataclass(frozen=True)
class SeedSupply:
    name: str
    unit: str
    min_stock: int
    # Opening stock received at every branch, and its unit cost in centavos.
    opening: int
    unit_cost_minor: int


@dataclass(frozen=True)
class SeedCustomer:
    name: str
    phone: str
    code: str
    # Local demo card link (#token), published in README. Dev seed only.
    card_token: str
    stamps: int = 0


@dataclass(frozen=True)
class SeedBranch:
    code: str
    name: str
    time_zone: str


@dataclass(frozen=True)
class SeedTenant:
    slug: str
    legal_name: str
    commercial_name: str
    time_zone: str
    colors: dict[str, str]
    tagline: dict[str, str]
    branches: list[SeedBranch] = field(default_factory=list)
    users: list[SeedUser] = field(default_factory=list)
    catalog: list[SeedCategory] = field(default_factory=list)
    customers: list[SeedCustomer] = field(default_factory=list)
    modifiers: list[SeedModifierGroup] = field(default_factory=list)
    supplies: list[SeedSupply] = field(default_factory=list)


DEMO_TENANTS = [
    SeedTenant(
        slug="casacafe",
        legal_name="Casa Café Demo S.A. de C.V.",
        commercial_name="Casa Café",
        time_zone="America/Tijuana",
        # Espresso, Roast and Caramel on Cream
        colors={
            "primary": "#29221D",
            "secondary": "#6F4E37",
            "accent": "#C69C6D",
            "background": "#F5EFE6",
        },
        tagline={
            "es-MX": "Café de especialidad en Tijuana",
            "en-US": "Specialty coffee in Tijuana",
        },
        branches=[
            SeedBranch("centro", "Centro", "America/Tijuana"),
            SeedBranch("otay", "Otay", "America/Tijuana"),
        ],
        users=[
            SeedUser("admin", "Admin Casa Café", "owner", "CasaCafe-Demo-2026"),
            SeedUser("cajero", "Cajero Centro", "cashier", "Cajero-Demo-2026"),
            SeedUser("barista", "Barista Centro", "barista", "Barista-Demo-2026"),
        ],
        customers=[
            SeedCustomer(
                "Ana López", "+526641234567", "ANA7-K3QM", "demo-casacafe-ana-tarjeta-2026", 9
            ),
            SeedCustomer(
                "Luis Pérez", "+526649876543", "LPZ4-H8WX", "demo-casacafe-luis-tarjeta-2026", 3
            ),
        ],
        catalog=[
            SeedCategory(
                "Bebidas calientes",
                "Hot drinks",
                [
                    SeedProduct(
                        "Americano",
                        "Americano",
                        45,
                        True,
                        "Espresso doble con agua",
                        sizes=(("12 oz", "12 oz", 45), ("16 oz", "16 oz", 55)),
                    ),
                    SeedProduct(
                        "Latte",
                        "Latte",
                        62,
                        True,
                        "Espresso con leche vaporizada",
                        sizes=(("12 oz", "12 oz", 62), ("16 oz", "16 oz", 72)),
                    ),
                    SeedProduct(
                        "Capuchino",
                        "Cappuccino",
                        60,
                        True,
                        sizes=(("12 oz", "12 oz", 60), ("16 oz", "16 oz", 70)),
                    ),
                    SeedProduct(
                        "Chocolate caliente",
                        "Hot chocolate",
                        55,
                        True,
                        sizes=(("12 oz", "12 oz", 55), ("16 oz", "16 oz", 60)),
                    ),
                ],
            ),
            SeedCategory(
                "Bebidas frías",
                "Cold drinks",
                [
                    SeedProduct(
                        "Cold brew",
                        "Cold brew",
                        65,
                        True,
                        "Extracción en frío 18 h",
                        sizes=(("16 oz", "16 oz", 65),),
                    ),
                    SeedProduct("Frappé de caramelo", "Caramel frappé", 75, True),
                ],
            ),
            SeedCategory(
                "Panadería",
                "Bakery",
                [
                    SeedProduct("Concha", "Concha", 28),
                    SeedProduct("Croissant", "Croissant", 42),
                ],
            ),
        ],
        supplies=[
            SeedSupply("Café en grano", "g", 2000, 5000, 45),
            SeedSupply("Leche entera", "ml", 5000, 12000, 2),
            SeedSupply("Leche de avena", "ml", 2000, 3000, 6),
            SeedSupply("Vasos 12 oz", "pz", 100, 250, 150),
            SeedSupply("Jarabe de vainilla", "ml", 300, 200, 25),
        ],
        modifiers=[
            SeedModifierGroup(
                "Leche",
                "Milk",
                "SINGLE",
                False,
                [
                    ("Entera", "Whole", 0, True),
                    ("Deslactosada", "Lactose-free", 0, False),
                    ("Avena", "Oat", 12, False),
                    ("Almendra", "Almond", 12, False),
                ],
                ["Latte", "Capuchino", "Chocolate caliente", "Frappé de caramelo"],
            ),
            SeedModifierGroup(
                "Extras",
                "Extras",
                "MULTIPLE",
                False,
                [
                    ("Shot extra", "Extra shot", 15, False),
                    ("Jarabe de vainilla", "Vanilla syrup", 8, False),
                    ("Crema batida", "Whipped cream", 10, False),
                ],
                ["Americano", "Latte", "Capuchino", "Cold brew", "Frappé de caramelo"],
                max_select=3,
            ),
        ],
    ),
    SeedTenant(
        slug="cafeorigen",
        legal_name="Café Origen Demo S.A. de C.V.",
        commercial_name="Café Origen",
        time_zone="America/Mexico_City",
        # Sage and Cream
        colors={
            "primary": "#52796F",
            "secondary": "#2F3E46",
            "accent": "#84A98C",
            "background": "#F5EFE6",
        },
        tagline={"es-MX": "Del origen a tu taza", "en-US": "From origin to your cup"},
        branches=[SeedBranch("principal", "Principal", "America/Mexico_City")],
        # Same username as Casa Café on purpose: a different, unrelated account.
        users=[SeedUser("admin", "Admin Café Origen", "owner", "CafeOrigen-Demo-2026")],
        catalog=[
            SeedCategory(
                "Café de origen",
                "Single origin",
                [
                    SeedProduct("Pour over Chiapas", "Chiapas pour over", 70, True),
                    SeedProduct("Espresso Veracruz", "Veracruz espresso", 40, True),
                    SeedProduct("Flat white", "Flat white", 64, True),
                ],
            ),
            SeedCategory(
                "Para comer",
                "Food",
                [SeedProduct("Pan de elote", "Corn bread", 38)],
            ),
        ],
    ),
]

DEMO_PLATFORM_USERS = [
    SeedUser("superadmin", "Kafium Super Admin", "SUPER_ADMIN", "Control-Demo-2026"),
]


def seed(engine: Engine, log=print) -> dict[str, int]:
    created = {"tenants": 0, "branches": 0, "users": 0, "products": 0}
    platform = DbContext(scope=Scope.PLATFORM, actor_type=ActorType.SYSTEM)
    for t in DEMO_TENANTS:
        with tenant_tx(platform, engine) as s:
            inserted = s.execute(
                text(
                    "INSERT INTO kafium.tenants (slug, legal_name, commercial_name, status) "
                    "VALUES (:slug, :legal, :name, 'ACTIVE') "
                    "ON CONFLICT (slug) DO NOTHING RETURNING id"
                ),
                {"slug": t.slug, "legal": t.legal_name, "name": t.commercial_name},
            ).scalar_one_or_none()
            tenant_id: uuid.UUID = (
                inserted
                or s.execute(
                    text("SELECT id FROM kafium.tenants WHERE slug = :slug"), {"slug": t.slug}
                ).scalar_one()
            )
            created["tenants"] += 1 if inserted else 0
            s.execute(
                text(
                    "INSERT INTO kafium.tenant_settings (tenant_id, time_zone, "
                    "online_ordering_enabled) VALUES (:tid, :tz, :online) "
                    "ON CONFLICT (tenant_id) DO NOTHING"
                ),
                # Demo: Casa Café takes orders from its link; existing data is never changed.
                {"tid": tenant_id, "tz": t.time_zone, "online": t.slug == "casacafe"},
            )
            s.execute(
                text(
                    "INSERT INTO kafium.tenant_branding (tenant_id, color_primary, "
                    "color_secondary, color_accent, color_background, tagline) "
                    "VALUES (:tid, :p, :s, :a, :b, CAST(:tagline AS jsonb)) "
                    "ON CONFLICT (tenant_id) DO NOTHING"
                ),
                {
                    "tid": tenant_id,
                    "p": t.colors["primary"],
                    "s": t.colors["secondary"],
                    "a": t.colors["accent"],
                    "b": t.colors["background"],
                    "tagline": json.dumps(t.tagline, ensure_ascii=False),
                },
            )

        system = DbContext(scope=Scope.SYSTEM, tenant_id=tenant_id, actor_type=ActorType.SYSTEM)
        with tenant_tx(system, engine) as s:
            for b in t.branches:
                result = s.execute(
                    text(
                        "INSERT INTO kafium.branches (tenant_id, code, name, time_zone) "
                        "VALUES (:tid, :code, :name, :tz) "
                        "ON CONFLICT (tenant_id, code) WHERE archived_at IS NULL DO NOTHING"
                    ),
                    {"tid": tenant_id, "code": b.code, "name": b.name, "tz": b.time_zone},
                )
                created["branches"] += result.rowcount
            role_ids = _seed_roles(s, tenant_id)
            for u in t.users:
                created["users"] += _seed_tenant_user(s, tenant_id, u, role_ids[u.role])
            created["products"] += _seed_catalog(s, tenant_id, t.catalog)
            _seed_club(s, tenant_id, t.customers)
            _seed_modifiers(s, tenant_id, t.modifiers)
            _seed_sizes(s, tenant_id, t.catalog)
            _seed_supplies(s, tenant_id, t.supplies)
        log(f"tenant {t.slug}: ok ({len(t.branches)} branches, {len(t.users)} demo users)")

    with tenant_tx(DbContext(scope=Scope.SYSTEM, actor_type=ActorType.SYSTEM), engine) as s:
        for u in DEMO_PLATFORM_USERS:
            exists = s.execute(
                text("SELECT 1 FROM kafium.platform_users WHERE username_normalized = :u"),
                {"u": u.username},
            ).first()
            if exists:
                continue
            check_policy(u.password)
            s.execute(
                text(
                    "INSERT INTO kafium.platform_users (username, username_normalized, "
                    "password_hash, display_name, role, mfa_required) "
                    "VALUES (:u, :u, :h, :d, :r, false)"
                ),
                {"u": u.username, "h": hash_password(u.password), "d": u.display_name, "r": u.role},
            )
            created["users"] += 1
    log(f"kafium control: ok ({len(DEMO_PLATFORM_USERS)} demo users)")
    return created


def _seed_roles(s, tenant_id: uuid.UUID) -> dict[str, uuid.UUID]:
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


def _seed_modifiers(s, tenant_id: uuid.UUID, groups: list[SeedModifierGroup]) -> None:
    """Demo sizes/extras; each demo group is created once (matched by its Spanish name)."""
    for order, g in enumerate(groups):
        gid = s.execute(
            text("SELECT id FROM kafium.modifier_groups WHERE name_i18n ->> 'es-MX' = :n LIMIT 1"),
            {"n": g.name},
        ).scalar()
        new_group = gid is None
        if new_group:
            gid = s.execute(
                text(
                    "INSERT INTO kafium.modifier_groups (tenant_id, name_i18n, selection, "
                    "is_required, max_select, display_order) "
                    "VALUES (:t, CAST(:n AS jsonb), :sel, :req, :max, :o) RETURNING id"
                ),
                {
                    "t": tenant_id,
                    "n": json.dumps({"es-MX": g.name, "en-US": g.name_en}, ensure_ascii=False),
                    "sel": g.selection,
                    "req": g.required,
                    "max": g.max_select,
                    "o": order,
                },
            ).scalar_one()
        # Demo options the group doesn't have yet (archived ones count as present).
        for i, (es, en, pesos, default) in enumerate(g.options):
            if s.execute(
                text(
                    "SELECT 1 FROM kafium.modifier_options "
                    "WHERE group_id = :g AND name_i18n ->> 'es-MX' = :n"
                ),
                {"g": gid, "n": es},
            ).first():
                continue
            s.execute(
                text(
                    "INSERT INTO kafium.modifier_options (tenant_id, group_id, name_i18n, "
                    "price_delta_minor, is_default, display_order) "
                    "VALUES (:t, :g, CAST(:n AS jsonb), :p, :d, :o)"
                ),
                {
                    "t": tenant_id,
                    "g": gid,
                    "n": json.dumps({"es-MX": es, "en-US": en}, ensure_ascii=False),
                    "p": pesos * 100,
                    "d": default and new_group,
                    "o": i,
                },
            )
        if not new_group:
            continue
        s.execute(
            text(
                "INSERT INTO kafium.product_modifier_groups "
                "(tenant_id, product_id, group_id, display_order) "
                "SELECT :t, p.id, :g, :o FROM kafium.products p "
                "WHERE p.name_i18n ->> 'es-MX' = ANY(:names) AND p.archived_at IS NULL"
            ),
            {"t": tenant_id, "g": gid, "o": order, "names": g.products},
        )


def _seed_sizes(s, tenant_id: uuid.UUID, catalog: list[SeedCategory]) -> None:
    """Demo sizes with their own price, for demo products that never had sizes.

    Older dev databases priced sizes through a shared "Tamaño" option group;
    a product that gets its sizes here stops using that group.
    """
    for cat in catalog:
        for p in cat.products:
            if not p.sizes:
                continue
            pid = s.execute(
                text(
                    "SELECT id FROM kafium.products WHERE name_i18n ->> 'es-MX' = :n "
                    "AND archived_at IS NULL LIMIT 1"
                ),
                {"n": p.name},
            ).scalar()
            if (
                pid is None
                or s.execute(
                    text("SELECT 1 FROM kafium.product_variants WHERE product_id = :p LIMIT 1"),
                    {"p": pid},
                ).first()
            ):
                continue
            for order, (es, en, pesos) in enumerate(p.sizes):
                s.execute(
                    text(
                        "INSERT INTO kafium.product_variants (tenant_id, product_id, name_i18n, "
                        "price_minor, is_default, display_order) "
                        "VALUES (:t, :p, CAST(:n AS jsonb), :price, :d, :o)"
                    ),
                    {
                        "t": tenant_id,
                        "p": pid,
                        "n": json.dumps({"es-MX": es, "en-US": en}, ensure_ascii=False),
                        "price": pesos * 100,
                        "d": order == 0,
                        "o": order,
                    },
                )
            s.execute(
                text(
                    "DELETE FROM kafium.product_modifier_groups l USING kafium.modifier_groups g "
                    "WHERE g.id = l.group_id AND l.product_id = :p "
                    "AND g.name_i18n ->> 'es-MX' = 'Tamaño'"
                ),
                {"p": pid},
            )
    # The old shared demo "Tamaño" group, once no product uses it, is retired.
    if any(p.sizes for cat in catalog for p in cat.products):
        s.execute(
            text(
                "UPDATE kafium.modifier_groups g SET archived_at = now(), version = version + 1 "
                "WHERE g.name_i18n ->> 'es-MX' = 'Tamaño' AND g.archived_at IS NULL "
                "AND NOT EXISTS (SELECT 1 FROM kafium.product_modifier_groups l "
                "WHERE l.group_id = g.id)"
            )
        )


def _seed_supplies(s, tenant_id: uuid.UUID, supplies: list[SeedSupply]) -> None:
    """Demo supplies with opening stock, only for a cafeteria that has none yet."""
    if not supplies or s.execute(text("SELECT 1 FROM kafium.supplies LIMIT 1")).first():
        return
    # Recorded as the owner's opening count.
    actor = s.execute(
        text(
            "SELECT u.id FROM kafium.tenant_users u "
            "JOIN kafium.tenant_user_roles ur ON ur.tenant_user_id = u.id "
            "JOIN kafium.roles r ON r.id = ur.role_id "
            "ORDER BY (r.key = 'owner') DESC, u.created_at LIMIT 1"
        )
    ).scalar_one()
    branches = s.execute(text("SELECT id FROM kafium.branches WHERE archived_at IS NULL")).all()
    for sp in supplies:
        sid = s.execute(
            text(
                "INSERT INTO kafium.supplies (tenant_id, name, unit, min_stock) "
                "VALUES (:t, :n, :u, :m) RETURNING id"
            ),
            {"t": tenant_id, "n": sp.name, "u": sp.unit, "m": sp.min_stock},
        ).scalar_one()
        for b in branches:
            s.execute(
                text(
                    "INSERT INTO kafium.inventory_movements (tenant_id, branch_id, supply_id, "
                    "kind, quantity_delta, unit_cost_minor, reason, created_by, "
                    "idempotency_key, request_hash) VALUES (:t, :b, :s, 'RECEIPT', :q, :c, "
                    "'Inventario inicial (demo)', :u, :k, 'seed')"
                ),
                {
                    "t": tenant_id,
                    "b": b.id,
                    "s": sid,
                    "q": sp.opening,
                    "c": sp.unit_cost_minor,
                    "u": actor,
                    "k": uuid.uuid5(sid, str(b.id)),
                },
            )


def _seed_club(s, tenant_id: uuid.UUID, customers: list[SeedCustomer]) -> None:
    """Club rules for every cafeteria; demo customers only if it has none yet."""
    s.execute(
        text(
            "INSERT INTO kafium.loyalty_settings (tenant_id, stamps_required, reward_i18n) "
            "VALUES (:tid, 10, CAST(:r AS jsonb)) ON CONFLICT (tenant_id) DO NOTHING"
        ),
        {"tid": tenant_id, "r": json.dumps(DEFAULT_REWARD, ensure_ascii=False)},
    )
    if not customers or s.execute(text("SELECT 1 FROM kafium.customers LIMIT 1")).first():
        return
    actor = s.execute(
        text("SELECT id FROM kafium.tenant_users ORDER BY created_at LIMIT 1")
    ).scalar_one()
    for c in customers:
        cid = s.execute(
            text(
                "INSERT INTO kafium.customers (tenant_id, customer_code, display_name, "
                "phone_e164, card_token_hash) VALUES (:tid, :code, :name, :phone, :hash) "
                "RETURNING id"
            ),
            {
                "tid": tenant_id,
                "code": c.code,
                "name": c.name,
                "phone": c.phone,
                "hash": token_hash(c.card_token),
            },
        ).scalar_one()
        account = s.execute(
            text(
                "INSERT INTO kafium.loyalty_accounts (tenant_id, customer_id) "
                "VALUES (:tid, :cid) RETURNING id"
            ),
            {"tid": tenant_id, "cid": cid},
        ).scalar_one()
        if c.stamps:
            post_ledger(
                s,
                tenant_id=tenant_id,
                account_id=account,
                kind="ADJUST",
                stamps=c.stamps,
                actor=actor,
                key=uuid.uuid4(),
                reason="Sellos de demostración",
            )


def _seed_catalog(s, tenant_id: uuid.UUID, catalog: list[SeedCategory]) -> int:
    """Demo menu, only for a cafeteria that has no categories yet (never overwrites edits)."""
    if s.execute(text("SELECT 1 FROM kafium.categories LIMIT 1")).first():
        return 0
    created = 0
    for order, cat in enumerate(catalog):
        cid = s.execute(
            text(
                "INSERT INTO kafium.categories (tenant_id, name_i18n, display_order) "
                "VALUES (:tid, CAST(:n AS jsonb), :o) RETURNING id"
            ),
            {
                "tid": tenant_id,
                "n": json.dumps({"es-MX": cat.name, "en-US": cat.name_en}, ensure_ascii=False),
                "o": order * 10,
            },
        ).scalar_one()
        for p_order, p in enumerate(cat.products):
            s.execute(
                text(
                    "INSERT INTO kafium.products (tenant_id, category_id, name_i18n, "
                    "description_i18n, base_price_minor, is_loyalty_eligible, display_order) "
                    "VALUES (:tid, :cid, CAST(:n AS jsonb), CAST(:d AS jsonb), :price, :loyal, :o)"
                ),
                {
                    "tid": tenant_id,
                    "cid": cid,
                    "n": json.dumps({"es-MX": p.name, "en-US": p.name_en}, ensure_ascii=False),
                    "d": json.dumps(
                        {"es-MX": p.description} if p.description else {}, ensure_ascii=False
                    ),
                    "price": p.price_pesos * 100,
                    "loyal": p.loyalty,
                    "o": p_order * 10,
                },
            )
            created += 1
    return created


def _seed_tenant_user(s, tenant_id: uuid.UUID, u: SeedUser, role_id: uuid.UUID) -> int:
    exists = s.execute(
        text("SELECT 1 FROM kafium.tenant_users WHERE username_normalized = :u"),
        {"u": u.username},
    ).first()
    if exists:
        return 0
    check_policy(u.password)
    user_id = s.execute(
        text(
            "INSERT INTO kafium.tenant_users (tenant_id, kind, username, username_normalized, "
            "password_hash, display_name, status, password_changed_at) "
            "VALUES (:tid, 'STAFF', :u, :u, :h, :d, 'ACTIVE', now()) RETURNING id"
        ),
        {"tid": tenant_id, "u": u.username, "h": hash_password(u.password), "d": u.display_name},
    ).scalar_one()
    s.execute(
        text(
            "INSERT INTO kafium.tenant_user_roles (tenant_id, tenant_user_id, role_id) "
            "VALUES (:tid, :uid, :rid)"
        ),
        {"tid": tenant_id, "uid": user_id, "rid": role_id},
    )
    return 1


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="python -m app.cli.seed")
    parser.add_argument("--database")
    args = parser.parse_args(argv)
    try:
        settings = get_settings()
        database = args.database or settings.local_database_name
        assert_local_dev_database(settings, database)
    except ConfigurationError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2
    engine = build_engine(settings.app_database_url(database))
    try:
        created = seed(engine)
    finally:
        engine.dispose()
    print(
        f"seed complete: {created['tenants']} tenants, {created['branches']} branches, "
        f"{created['users']} demo users and {created['products']} products created"
    )
    return 0


if __name__ == "__main__":
    sys.exit(main())
