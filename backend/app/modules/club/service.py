"""Customers, card links and the stamp ledger.

* A customer belongs to one cafeteria (no universal identity).
* The card link is a random 32-byte token; only its SHA-256 is stored. It is
  shown once when issued; issuing a new one invalidates the old link.
* Stamps move only through append-only ledger rows; the account balance is
  updated in the same transaction and never goes below zero.
"""

from __future__ import annotations

import hashlib
import json
import secrets
import unicodedata
import uuid
from typing import Any

from sqlalchemy import text
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core.db import DbContext, Scope, tenant_tx
from app.core.errors import ProblemError
from app.modules.club.schemas import (
    AdjustIn,
    CardHistoryEntry,
    CreatedCustomer,
    CustomerDetail,
    CustomerIn,
    CustomerOut,
    CustomerPatch,
    LoyaltyEntry,
    LoyaltySettingsIn,
    LoyaltySettingsOut,
    PublicCard,
    PublicClub,
)
from app.modules.identity.service import AuthenticatedUser, tenant_context

CODE_ALPHABET = "ABCDEFGHJKLMNPQRSTUVWXYZ23456789"  # no 0/O, 1/I
DEFAULT_REWARD = {"es-MX": "Una bebida gratis", "en-US": "One free drink"}


def _not_found() -> ProblemError:
    return ProblemError(404, "customers.not_found", "Customer not found")


def _uuid(value: str) -> uuid.UUID:
    try:
        return uuid.UUID(value)
    except ValueError as exc:
        raise _not_found() from exc


def new_customer_code() -> str:
    raw = "".join(secrets.choice(CODE_ALPHABET) for _ in range(8))
    return f"{raw[:4]}-{raw[4:]}"


def normalize_code(raw: str) -> str:
    cleaned = "".join(ch for ch in raw.upper() if ch.isalnum())
    return f"{cleaned[:4]}-{cleaned[4:8]}" if len(cleaned) == 8 else raw.strip().upper()


def token_hash(token: str) -> bytes:
    return hashlib.sha256(token.encode()).digest()


def _new_token() -> tuple[str, bytes]:
    token = secrets.token_urlsafe(32)
    return token, token_hash(token)


_CUSTOMER_SELECT = (
    "SELECT c.*, a.balance_stamps, a.lifetime_stamps, a.rewards_redeemed "
    "FROM kafium.customers c JOIN kafium.loyalty_accounts a ON a.customer_id = c.id "
)


def _customer_out(r: Any) -> CustomerOut:
    return CustomerOut(
        id=str(r.id),
        customer_code=r.customer_code,
        display_name=r.display_name,
        phone=r.phone_e164,
        email=r.email_normalized,
        marketing_opt_in=r.marketing_opt_in,
        status=r.status,
        balance_stamps=r.balance_stamps,
        lifetime_stamps=r.lifetime_stamps,
        rewards_redeemed=r.rewards_redeemed,
        has_card_link=r.card_token_hash is not None,
        version=r.version,
        created_at=r.created_at.isoformat(),
    )


def _duplicate(exc: IntegrityError) -> ProblemError:
    msg = str(exc.orig)
    if "phone" in msg:
        return ProblemError(409, "customers.phone_taken", "Another customer has this phone")
    if "email" in msg:
        return ProblemError(409, "customers.email_taken", "Another customer has this email")
    return ProblemError(409, "customers.conflict", "Customer conflicts with an existing one")


# Lower-case and drop Spanish accents in SQL, the same way fold() does in Python.
_ACCENTS_FROM = "áàäâéèëêíìïîóòöôúùüûñç"
_ACCENTS_TO = "aaaaeeeeiiiioooouuuunc"
_FOLDED_NAME = f"translate(lower(c.display_name), '{_ACCENTS_FROM}', '{_ACCENTS_TO}')"


def fold(value: str) -> str:
    """Lower-case without accents, so "López" and "lopez" match."""
    decomposed = unicodedata.normalize("NFD", value.lower())
    return "".join(ch for ch in decomposed if not unicodedata.combining(ch))


def search_customers(user: AuthenticatedUser, q: str | None) -> list[CustomerOut]:
    """Find by card code (whole or its start), any words of the name in any order
    (accents ignored), phone (4+ digits, matched at the end) or e-mail."""
    term = (q or "").strip()[:80]
    with tenant_tx(tenant_context(user)) as s:
        if not term:
            rows = s.execute(text(_CUSTOMER_SELECT + "ORDER BY c.created_at DESC LIMIT 50")).all()
            return [_customer_out(r) for r in rows]
        words = [w.replace("%", "").replace("_", "") for w in fold(term).split()][:5]
        words = [w for w in words if w]
        params: dict[str, Any] = {f"w{i}": f"%{w}%" for i, w in enumerate(words)}
        name_match = " AND ".join(f"{_FOLDED_NAME} LIKE :w{i}" for i in range(len(words)))
        digits = "".join(ch for ch in term if ch.isdigit())
        compact = "".join(ch for ch in term.upper() if ch.isalnum())
        params.update(
            code=normalize_code(term),
            code_prefix=compact + "%" if len(compact) >= 3 and compact.isalnum() else "",
            digits=digits,
            phone="%" + digits,
            email=term.lower(),
        )
        rows = s.execute(
            text(
                _CUSTOMER_SELECT + "WHERE c.customer_code = :code "
                "OR (:code_prefix <> '' AND replace(c.customer_code, '-', '') LIKE :code_prefix) "
                + (f"OR ({name_match}) " if words else "")
                + "OR (length(:digits) >= 4 AND c.phone_e164 LIKE :phone) "
                "OR c.email_normalized = :email "
                "ORDER BY (c.customer_code = :code) DESC, c.display_name LIMIT 50"
            ),
            params,
        ).all()
    return [_customer_out(r) for r in rows]


def _get(s: Session, cid: uuid.UUID) -> Any:
    row = s.execute(text(_CUSTOMER_SELECT + "WHERE c.id = :id"), {"id": cid}).one_or_none()
    if row is None:
        raise _not_found()
    return row


def customer_detail(user: AuthenticatedUser, customer_id: str) -> CustomerDetail:
    cid = _uuid(customer_id)
    with tenant_tx(tenant_context(user)) as s:
        row = _get(s, cid)
        history = s.execute(
            text(
                "SELECT t.type, t.stamps, t.reason, t.created_at, o.order_number "
                "FROM kafium.loyalty_transactions t "
                "JOIN kafium.loyalty_accounts a ON a.id = t.account_id "
                "LEFT JOIN kafium.orders o ON o.id = t.order_id "
                "WHERE a.customer_id = :id ORDER BY t.created_at DESC LIMIT 50"
            ),
            {"id": cid},
        ).all()
    return CustomerDetail(
        **_customer_out(row).model_dump(),
        history=[
            LoyaltyEntry(
                type=h.type,
                stamps=h.stamps,
                reason=h.reason,
                order_number=h.order_number,
                at=h.created_at.isoformat(),
            )
            for h in history
        ],
    )


def create_customer(user: AuthenticatedUser, body: CustomerIn) -> CreatedCustomer:
    token, digest = _new_token()
    try:
        with tenant_tx(tenant_context(user)) as s:
            for _ in range(5):  # code collisions are rare; retry with a new one
                code = new_customer_code()
                exists = s.execute(
                    text("SELECT 1 FROM kafium.customers WHERE customer_code = :c"), {"c": code}
                ).first()
                if not exists:
                    break
            cid = s.execute(
                text(
                    "INSERT INTO kafium.customers (tenant_id, customer_code, display_name, "
                    "phone_e164, email_normalized, marketing_opt_in, card_token_hash, created_by) "
                    "VALUES (:tid, :code, :name, :phone, :email, :opt, :hash, :uid) RETURNING id"
                ),
                {
                    "tid": user.tenant_id,
                    "code": code,
                    "name": body.display_name,
                    "phone": body.phone,
                    "email": body.email,
                    "opt": body.marketing_opt_in,
                    "hash": digest,
                    "uid": user.id,
                },
            ).scalar_one()
            s.execute(
                text(
                    "INSERT INTO kafium.loyalty_accounts (tenant_id, customer_id) "
                    "VALUES (:tid, :cid)"
                ),
                {"tid": user.tenant_id, "cid": cid},
            )
            row = _get(s, cid)
    except IntegrityError as exc:
        raise _duplicate(exc) from exc
    return CreatedCustomer(customer=_customer_out(row), card_token=token)


def update_customer(user: AuthenticatedUser, customer_id: str, body: CustomerPatch) -> CustomerOut:
    cid = _uuid(customer_id)
    sets: dict[str, Any] = {}
    fields = body.model_fields_set
    if body.display_name is not None:
        sets["display_name"] = body.display_name
    if "phone" in fields:
        sets["phone_e164"] = body.phone
    if "email" in fields:
        sets["email_normalized"] = body.email
    if body.marketing_opt_in is not None:
        sets["marketing_opt_in"] = body.marketing_opt_in
    if body.status is not None:
        sets["status"] = body.status
    allowed = {"display_name", "phone_e164", "email_normalized", "marketing_opt_in", "status"}
    assert set(sets) <= allowed
    try:
        with tenant_tx(tenant_context(user)) as s:
            current = s.execute(
                text("SELECT version FROM kafium.customers WHERE id = :id FOR UPDATE"),
                {"id": cid},
            ).scalar_one_or_none()
            if current is None:
                raise _not_found()
            if current != body.version:
                raise ProblemError(
                    409, "customers.version_conflict", "Someone else changed this customer"
                )
            assignments = "".join(f"{col} = :{col}, " for col in sets)
            s.execute(
                text(
                    f"UPDATE kafium.customers SET {assignments}"  # noqa: S608
                    "version = version + 1 WHERE id = :id"
                ),
                {**sets, "id": cid},
            )
            row = _get(s, cid)
    except IntegrityError as exc:
        raise _duplicate(exc) from exc
    return _customer_out(row)


def issue_card_link(user: AuthenticatedUser, customer_id: str) -> str:
    cid = _uuid(customer_id)
    token, digest = _new_token()
    with tenant_tx(tenant_context(user)) as s:
        updated = s.execute(
            text(
                "UPDATE kafium.customers SET card_token_hash = :h, version = version + 1 "
                "WHERE id = :id"
            ),
            {"h": digest, "id": cid},
        ).rowcount
        if not updated:
            raise _not_found()
    return token


def post_ledger(
    s: Session,
    *,
    tenant_id: uuid.UUID,
    account_id: uuid.UUID,
    kind: str,
    stamps: int,
    actor: uuid.UUID,
    key: uuid.UUID,
    order_id: uuid.UUID | None = None,
    reason: str | None = None,
) -> None:
    """Append a ledger row and move the balance in the same transaction."""
    s.execute(
        text(
            "INSERT INTO kafium.loyalty_transactions (tenant_id, account_id, type, stamps, "
            "order_id, reason, actor_user_id, idempotency_key) "
            "VALUES (:tid, :aid, :type, :stamps, :oid, :reason, :uid, :key)"
        ),
        {
            "tid": tenant_id,
            "aid": account_id,
            "type": kind,
            "stamps": stamps,
            "oid": order_id,
            "reason": reason,
            "uid": actor,
            "key": key,
        },
    )
    s.execute(
        text(
            "UPDATE kafium.loyalty_accounts SET balance_stamps = balance_stamps + :d, "
            "lifetime_stamps = lifetime_stamps + GREATEST(:d, 0) * (:type = 'EARN')::int, "
            "rewards_redeemed = rewards_redeemed + (:type = 'REDEEM')::int, "
            "version = version + 1 WHERE id = :aid"
        ),
        {"d": stamps, "type": kind, "aid": account_id},
    )


def adjust_stamps(
    user: AuthenticatedUser, customer_id: str, body: AdjustIn, key: uuid.UUID
) -> CustomerOut:
    cid = _uuid(customer_id)
    with tenant_tx(tenant_context(user)) as s:
        account = s.execute(
            text(
                "SELECT id, balance_stamps FROM kafium.loyalty_accounts "
                "WHERE customer_id = :id FOR UPDATE"
            ),
            {"id": cid},
        ).one_or_none()
        if account is None:
            raise _not_found()
        replay = s.execute(
            text("SELECT 1 FROM kafium.loyalty_transactions WHERE idempotency_key = :k"),
            {"k": key},
        ).first()
        if not replay:
            if account.balance_stamps + body.stamps < 0:
                raise ProblemError(
                    422, "loyalty.balance_negative", "A card can't have fewer than 0 stamps"
                )
            post_ledger(
                s,
                tenant_id=user.tenant_id,  # type: ignore[arg-type]
                account_id=account.id,
                kind="ADJUST",
                stamps=body.stamps,
                actor=user.id,
                key=key,
                reason=body.reason,
            )
        return _customer_out(_get(s, cid))


def _settings_row(s: Session, tenant_id: uuid.UUID | None = None) -> Any:
    row = s.execute(text("SELECT * FROM kafium.loyalty_settings")).one_or_none()
    if row is None and tenant_id is not None:
        row = s.execute(
            text(
                "INSERT INTO kafium.loyalty_settings (tenant_id, reward_i18n) "
                "VALUES (:tid, CAST(:r AS jsonb)) RETURNING *"
            ),
            {"tid": tenant_id, "r": json.dumps(DEFAULT_REWARD, ensure_ascii=False)},
        ).one()
    return row


def loyalty_settings_in(s: Session, tenant_id: uuid.UUID) -> Any:
    """Settings row for use inside another transaction (created with defaults if missing)."""
    return _settings_row(s, tenant_id)


def get_settings(user: AuthenticatedUser) -> LoyaltySettingsOut:
    with tenant_tx(tenant_context(user)) as s:
        r = _settings_row(s, user.tenant_id)
    return LoyaltySettingsOut(
        is_active=r.is_active,
        stamps_required=r.stamps_required,
        reward=r.reward_i18n,
        version=r.version,
    )


def update_settings(user: AuthenticatedUser, body: LoyaltySettingsIn) -> LoyaltySettingsOut:
    with tenant_tx(tenant_context(user)) as s:
        r = _settings_row(s, user.tenant_id)
        if r.version != body.version:
            raise ProblemError(409, "loyalty.version_conflict", "Someone else changed the rules")
        s.execute(
            text(
                "UPDATE kafium.loyalty_settings SET is_active = :a, stamps_required = :n, "
                "reward_i18n = CAST(:r AS jsonb), version = version + 1 WHERE id = :id"
            ),
            {
                "a": body.is_active,
                "n": body.stamps_required,
                "r": json.dumps(body.reward.as_json(), ensure_ascii=False),
                "id": r.id,
            },
        )
        r = _settings_row(s)
    return LoyaltySettingsOut(
        is_active=r.is_active,
        stamps_required=r.stamps_required,
        reward=r.reward_i18n,
        version=r.version,
    )


def public_club(tenant_id: uuid.UUID) -> PublicClub:
    with tenant_tx(DbContext(scope=Scope.PUBLIC, tenant_id=tenant_id)) as s:
        r = _settings_row(s)
    if r is None:
        return PublicClub(is_active=False, stamps_required=10, reward=DEFAULT_REWARD)
    return PublicClub(
        is_active=r.is_active, stamps_required=r.stamps_required, reward=r.reward_i18n
    )


def public_card(tenant_id: uuid.UUID, token: str) -> PublicCard:
    if not 20 <= len(token) <= 100:
        raise ProblemError(404, "club.card_not_found", "Card not found")
    with tenant_tx(DbContext(scope=Scope.PUBLIC, tenant_id=tenant_id)) as s:
        card = s.execute(
            text("SELECT kafium_private.club_card(:t, :h)"),
            {"t": tenant_id, "h": token_hash(token)},
        ).scalar_one_or_none()
        settings = _settings_row(s)
    if card is None:
        raise ProblemError(404, "club.card_not_found", "Card not found")
    return PublicCard(
        first_name=card["first_name"],
        customer_code=card["customer_code"],
        balance_stamps=card["balance_stamps"],
        rewards_redeemed=card["rewards_redeemed"],
        stamps_required=settings.stamps_required if settings else 10,
        reward=settings.reward_i18n if settings else DEFAULT_REWARD,
        history=[
            CardHistoryEntry(type=h["type"], stamps=h["stamps"], at=h["at"])
            for h in card["history"]
        ],
    )
