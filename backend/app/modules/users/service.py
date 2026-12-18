"""Regras de negócio de contas de usuário."""

import uuid

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.exceptions import BusinessRuleError, ConflictError
from app.core.security import check_password_policy, hash_password, verify_password
from app.modules.audit import service as audit
from app.modules.audit.models import AuditAction
from app.modules.authentication import sessions
from app.modules.users.models import User


def get_by_email(session: Session, email: str) -> User | None:
    return session.scalar(select(User).where(User.email == email.strip().lower()))


def create_user(
    session: Session,
    *,
    email: str,
    password: str,
    full_name: str,
    is_platform_admin: bool = False,
    created_by: uuid.UUID | None = None,
) -> User:
    email = email.strip().lower()
    try:
        check_password_policy(password, email)
    except ValueError as exc:
        raise BusinessRuleError(str(exc)) from exc

    if get_by_email(session, email) is not None:
        raise ConflictError("Já existe uma conta com este e-mail.")

    user = User(
        email=email,
        password_hash=hash_password(password),
        full_name=full_name,
        is_platform_admin=is_platform_admin,
    )
    session.add(user)
    session.flush()
    audit.record(
        session,
        action=AuditAction.CREATE,
        entity_type="user",
        entity_id=user.id,
        actor_user_id=created_by or user.id,
        changes={"email": email, "is_platform_admin": is_platform_admin},
    )
    session.commit()
    return user


def update_profile(session: Session, user: User, *, full_name: str | None) -> User:
    if full_name is not None and full_name != user.full_name:
        changes = audit.diff({"full_name": user.full_name}, {"full_name": full_name})
        user.full_name = full_name
        audit.record(
            session,
            action=AuditAction.UPDATE,
            entity_type="user",
            entity_id=user.id,
            actor_user_id=user.id,
            changes=changes,
        )
        session.commit()
    return user


def change_password(
    session: Session, user: User, *, current_password: str, new_password: str
) -> None:
    """Troca a senha e encerra TODAS as sessões do usuário (inclusive a atual)."""
    valid, _ = verify_password(current_password, user.password_hash)
    if not valid:
        # 422 e não 401: o cliente não deve interpretar isto como sessão expirada.
        raise BusinessRuleError("Senha atual incorreta.")
    if current_password == new_password:
        raise BusinessRuleError("A nova senha deve ser diferente da atual.")
    try:
        check_password_policy(new_password, user.email)
    except ValueError as exc:
        raise BusinessRuleError(str(exc)) from exc

    user.password_hash = hash_password(new_password)
    user.credentials_version += 1
    sessions.revoke_all_for_user(session, user.id)
    audit.record(
        session,
        action=AuditAction.PASSWORD_CHANGE,
        entity_type="user",
        entity_id=user.id,
        actor_user_id=user.id,
    )
    session.commit()


def reset_password(session: Session, user: User, *, new_password: str) -> None:
    """Redefinição feita por um administrador (linha de comando), sem a senha atual.

    Encerra todas as sessões e desbloqueia a conta. Fica na auditoria sem autor: quem
    roda o comando tem acesso ao servidor, não a uma conta do sistema.
    """
    try:
        check_password_policy(new_password, user.email)
    except ValueError as exc:
        raise BusinessRuleError(str(exc)) from exc

    user.password_hash = hash_password(new_password)
    user.credentials_version += 1
    user.failed_login_attempts = 0
    user.locked_until = None
    sessions.revoke_all_for_user(session, user.id)
    audit.record(
        session,
        action=AuditAction.PASSWORD_CHANGE,
        entity_type="user",
        entity_id=user.id,
        actor_user_id=None,
        changes={"reset_by": "cli"},
    )
    session.commit()


def set_active(session: Session, target: User, *, is_active: bool, actor: User) -> User:
    """Ativa/desativa uma conta. Desativar encerra todas as sessões imediatamente."""
    if target.id == actor.id and not is_active:
        raise BusinessRuleError("Você não pode desativar a própria conta.")
    if target.is_active == is_active:
        return target
    target.is_active = is_active
    if not is_active:
        target.credentials_version += 1
        sessions.revoke_all_for_user(session, target.id)
    audit.record(
        session,
        action=AuditAction.UPDATE,
        entity_type="user",
        entity_id=target.id,
        actor_user_id=actor.id,
        changes={"is_active": {"de": not is_active, "para": is_active}},
    )
    session.commit()
    return target
