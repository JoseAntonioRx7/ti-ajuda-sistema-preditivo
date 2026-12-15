"""Armazenamento de sessões (tokens de renovação): emissão, rotação e revogação.

Não conhece HTTP nem regras de login; só o ciclo de vida dos tokens.
"""

import uuid
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta

from sqlalchemy import select, update
from sqlalchemy.orm import Session

from app.core.config import Settings
from app.core.security import generate_refresh_token, hash_refresh_token
from app.modules.authentication.models import RefreshToken


@dataclass(frozen=True)
class IssuedRefreshToken:
    value: str
    expires_at: datetime
    record: RefreshToken


def issue(
    session: Session, user_id: uuid.UUID, settings: Settings, family_id: uuid.UUID | None = None
) -> IssuedRefreshToken:
    value = generate_refresh_token()
    expires_at = datetime.now(UTC) + timedelta(days=settings.refresh_token_ttl_days)
    record = RefreshToken(
        user_id=user_id,
        family_id=family_id or uuid.uuid4(),
        token_hash=hash_refresh_token(value),
        expires_at=expires_at,
    )
    session.add(record)
    session.flush()
    return IssuedRefreshToken(value=value, expires_at=expires_at, record=record)


def find(session: Session, value: str, *, for_update: bool = False) -> RefreshToken | None:
    stmt = select(RefreshToken).where(RefreshToken.token_hash == hash_refresh_token(value))
    if for_update:
        # Duas renovações simultâneas com o mesmo token: só uma pode vencer.
        stmt = stmt.with_for_update()
    return session.scalar(stmt)


def revoke_family(session: Session, family_id: uuid.UUID) -> None:
    session.execute(
        update(RefreshToken)
        .where(RefreshToken.family_id == family_id, RefreshToken.revoked_at.is_(None))
        .values(revoked_at=datetime.now(UTC))
    )


def revoke_all_for_user(session: Session, user_id: uuid.UUID) -> None:
    session.execute(
        update(RefreshToken)
        .where(RefreshToken.user_id == user_id, RefreshToken.revoked_at.is_(None))
        .values(revoked_at=datetime.now(UTC))
    )
