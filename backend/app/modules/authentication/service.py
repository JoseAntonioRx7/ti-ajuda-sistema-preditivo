"""Fluxos de autenticação: login, renovação de sessão e logout."""

import uuid
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta

from sqlalchemy.orm import Session

from app.core.config import Settings
from app.core.exceptions import AuthenticationError
from app.core.security import create_access_token, verify_password
from app.modules.audit import service as audit
from app.modules.audit.models import AuditAction
from app.modules.authentication import sessions
from app.modules.users import service as users_service
from app.modules.users.models import User

# Mensagem única para e-mail inexistente, senha errada, conta inativa ou bloqueada:
# não revela quais e-mails existem nem o estado da conta.
INVALID_CREDENTIALS = "E-mail ou senha inválidos, ou acesso temporariamente bloqueado."
INVALID_SESSION = "Sessão inválida ou expirada. Faça login novamente."


@dataclass(frozen=True)
class TokenPair:
    access_token: str
    access_expires_in: int
    refresh_token: str
    refresh_expires_at: datetime
    refresh_record_id: uuid.UUID
    user: User


def _issue_pair(
    session: Session, user: User, settings: Settings, family_id: uuid.UUID | None = None
) -> TokenPair:
    refresh = sessions.issue(session, user.id, settings, family_id=family_id)
    access, expires_in = create_access_token(user.id, user.credentials_version, settings)
    return TokenPair(
        access_token=access,
        access_expires_in=expires_in,
        refresh_token=refresh.value,
        refresh_expires_at=refresh.expires_at,
        refresh_record_id=refresh.record.id,
        user=user,
    )


def _record_failure(session: Session, user: User, *, reason: str) -> None:
    """Registra a falha e confirma a transação: o contador de tentativas e a
    auditoria precisam persistir mesmo com o erro devolvido ao cliente."""
    audit.record(
        session,
        action=AuditAction.LOGIN_FAILED,
        entity_type="user",
        entity_id=user.id,
        actor_user_id=user.id,
        changes={"reason": reason},
    )
    session.commit()


def login(session: Session, email: str, password: str, settings: Settings) -> TokenPair:
    now = datetime.now(UTC)
    user = users_service.get_by_email(session, email)

    if user is None:
        verify_password(password, None)  # mesmo custo de tempo de uma senha errada
        raise AuthenticationError(INVALID_CREDENTIALS)

    if user.locked_until is not None and user.locked_until > now:
        verify_password(password, None)
        _record_failure(session, user, reason="account_locked")
        raise AuthenticationError(INVALID_CREDENTIALS)

    valid, updated_hash = verify_password(password, user.password_hash)
    if not valid or not user.is_active:
        if not valid:
            user.failed_login_attempts += 1
            if user.failed_login_attempts >= settings.login_max_failed_attempts:
                user.locked_until = now + timedelta(minutes=settings.login_lockout_minutes)
                user.failed_login_attempts = 0
        _record_failure(
            session, user, reason="invalid_password" if not valid else "inactive_account"
        )
        raise AuthenticationError(INVALID_CREDENTIALS)

    if updated_hash is not None:
        user.password_hash = updated_hash
    user.failed_login_attempts = 0
    user.locked_until = None
    user.last_login_at = now
    pair = _issue_pair(session, user, settings)
    audit.record(
        session,
        action=AuditAction.LOGIN,
        entity_type="user",
        entity_id=user.id,
        actor_user_id=user.id,
    )
    session.commit()
    return pair


def refresh(session: Session, refresh_token: str, settings: Settings) -> TokenPair:
    """Rotaciona o token de renovação.

    Se o token apresentado já tiver sido revogado, trata como reuso (possível cópia
    roubada) e revoga a família inteira, encerrando também a sessão legítima.
    """
    now = datetime.now(UTC)
    current = sessions.find(session, refresh_token, for_update=True)
    if current is None:
        raise AuthenticationError(INVALID_SESSION)

    if current.revoked_at is not None:
        sessions.revoke_family(session, current.family_id)
        audit.record(
            session,
            action=AuditAction.TOKEN_REUSE_DETECTED,
            entity_type="refresh_token",
            entity_id=current.id,
            actor_user_id=current.user_id,
        )
        session.commit()
        raise AuthenticationError(INVALID_SESSION)

    user = session.get(User, current.user_id)
    if current.expires_at <= now or user is None or not user.is_active:
        current.revoked_at = now
        session.commit()
        raise AuthenticationError(INVALID_SESSION)

    pair = _issue_pair(session, user, settings, family_id=current.family_id)
    current.revoked_at = now
    current.replaced_by_id = pair.refresh_record_id
    session.commit()
    return pair


def logout(session: Session, refresh_token: str | None) -> None:
    """Encerra a sessão do dispositivo atual. Idempotente."""
    if not refresh_token:
        return
    current = sessions.find(session, refresh_token)
    if current is None or current.revoked_at is not None:
        return
    sessions.revoke_family(session, current.family_id)
    audit.record(
        session,
        action=AuditAction.LOGOUT,
        entity_type="user",
        entity_id=current.user_id,
        actor_user_id=current.user_id,
    )
    session.commit()
