"""Login, rotação de refresh token e logout.

Não conhece HTTP: recebe e devolve valores; o router cuida de cookies e status.
"""

import logging
import uuid
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta

from sqlalchemy import select, update
from sqlalchemy.orm import Session

from app.core.config import Settings
from app.core.errors import AuthenticationError
from app.core.security import (
    burn_password_check,
    create_access_token,
    hash_refresh_token,
    new_refresh_token,
    verify_password,
)
from app.modules.audit.models import AuditAction
from app.modules.audit.service import record_event
from app.modules.authentication.models import RefreshToken
from app.modules.users.models import User
from app.modules.users.service import get_user_by_email

logger = logging.getLogger("tiajuda.auth")

INVALID_CREDENTIALS_MESSAGE = "E-mail ou senha inválidos."
INVALID_SESSION_MESSAGE = "Sessão inválida ou expirada. Entre novamente."


@dataclass(frozen=True, slots=True)
class IssuedSession:
    access_token: str
    access_expires_in: int
    refresh_token: str
    refresh_expires_at: datetime


def _issue_session(
    db: Session, settings: Settings, user_id: uuid.UUID, family_id: uuid.UUID
) -> IssuedSession:
    now = datetime.now(UTC)
    access_ttl = timedelta(minutes=settings.access_token_ttl_minutes)
    refresh = new_refresh_token()
    refresh_expires_at = now + timedelta(days=settings.refresh_token_ttl_days)

    db.add(
        RefreshToken(
            user_id=user_id,
            family_id=family_id,
            token_hash=refresh.digest,
            expires_at=refresh_expires_at,
        )
    )
    return IssuedSession(
        access_token=create_access_token(
            user_id, settings.jwt_secret_key.get_secret_value(), access_ttl, now
        ),
        access_expires_in=int(access_ttl.total_seconds()),
        refresh_token=refresh.value,
        refresh_expires_at=refresh_expires_at,
    )


def login(db: Session, settings: Settings, email: str, password: str) -> IssuedSession:
    user = get_user_by_email(db, email)
    if user is None:
        burn_password_check(password)
        logger.info("Login recusado: credenciais inválidas")
        raise AuthenticationError(INVALID_CREDENTIALS_MESSAGE)

    valid, updated_hash = verify_password(password, user.password_hash)
    # Conta inativa recebe a mesma resposta: não revelamos o estado da conta.
    if not valid or not user.is_active:
        logger.info("Login recusado: credenciais inválidas ou conta inativa")
        raise AuthenticationError(INVALID_CREDENTIALS_MESSAGE)

    if updated_hash is not None:
        user.password_hash = updated_hash

    session = _issue_session(db, settings, user.id, family_id=uuid.uuid4())
    record_event(
        db, action=AuditAction.LOGIN, entity_type="user", entity_id=user.id, actor_user_id=user.id
    )
    db.commit()
    return session


def _revoke_family(db: Session, family_id: uuid.UUID, now: datetime) -> None:
    db.execute(
        update(RefreshToken)
        .where(RefreshToken.family_id == family_id, RefreshToken.revoked_at.is_(None))
        .values(revoked_at=now)
    )


def refresh(db: Session, settings: Settings, refresh_token: str | None) -> IssuedSession:
    if not refresh_token:
        raise AuthenticationError(INVALID_SESSION_MESSAGE)

    now = datetime.now(UTC)
    # FOR UPDATE: duas requisições com o mesmo token não podem ser rotacionadas em paralelo.
    stored = db.scalar(
        select(RefreshToken)
        .where(RefreshToken.token_hash == hash_refresh_token(refresh_token))
        .with_for_update()
    )
    if stored is None:
        raise AuthenticationError(INVALID_SESSION_MESSAGE)

    if stored.revoked_at is not None:
        logger.warning("Reuso de refresh token detectado; família %s revogada", stored.family_id)
        _revoke_family(db, stored.family_id, now)
        db.commit()
        raise AuthenticationError(INVALID_SESSION_MESSAGE)

    user = db.get(User, stored.user_id)
    if stored.expires_at <= now or user is None or not user.is_active:
        _revoke_family(db, stored.family_id, now)
        db.commit()
        raise AuthenticationError(INVALID_SESSION_MESSAGE)

    stored.revoked_at = now
    session = _issue_session(db, settings, user.id, family_id=stored.family_id)
    db.commit()
    return session


def logout(db: Session, refresh_token: str | None) -> None:
    """Encerra a sessão do dispositivo atual. Idempotente."""
    if not refresh_token:
        return
    stored = db.scalar(
        select(RefreshToken).where(RefreshToken.token_hash == hash_refresh_token(refresh_token))
    )
    if stored is not None:
        _revoke_family(db, stored.family_id, datetime.now(UTC))
        db.commit()
