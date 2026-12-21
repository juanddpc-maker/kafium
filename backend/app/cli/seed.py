"""Development seed data. Idempotent, development/test only, local DB only.

    python -m app.cli.seed [--database kafium_test]

Runs as kafium_app through the normal RLS context (platform scope for tenant
rows, system scope per tenant for branches), so the seeder obeys the same
isolation rules as the API. Existing rows are left untouched: running it
twice changes nothing, and local edits survive.

Phase 1 seeds structure only (tenants, settings, branding, branches).
Accounts, catalog, loyalty and orders arrive with their phases.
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
    ),
]


def seed(engine: Engine, log=print) -> dict[str, int]:
    created = {"tenants": 0, "branches": 0}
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
                    "INSERT INTO kafium.tenant_settings (tenant_id, time_zone) "
                    "VALUES (:tid, :tz) ON CONFLICT (tenant_id) DO NOTHING"
                ),
                {"tid": tenant_id, "tz": t.time_zone},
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
        log(f"tenant {t.slug}: ok ({len(t.branches)} branches)")
    return created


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
    print(f"seed complete: {created['tenants']} tenants and {created['branches']} branches created")
    return 0


if __name__ == "__main__":
    sys.exit(main())
