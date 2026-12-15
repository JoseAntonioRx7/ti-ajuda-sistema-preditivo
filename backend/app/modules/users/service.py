"""Regras de negócio de usuários."""

import uuid

from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core.errors import ConflictError
from app.core.security import hash_password
from app.modules.audit.models import AuditAction
from app.modules.audit.service import record_event
from app.modules.users.models import User
from app.modules.users.schemas import UserCreate

EMAIL_TAKEN_MESSAGE = "Já existe uma conta com este e-mail."


def normalize_email(email: str) -> str:
    return email.strip().lower()


def get_user(db: Session, user_id: uuid.UUID) -> User | None:
    return db.get(User, user_id)


def get_user_by_email(db: Session, email: str) -> User | None:
    return db.scalar(select(User).where(User.email == normalize_email(email)))


def register_user(db: Session, data: UserCreate) -> User:
    email = normalize_email(data.email)
    if get_user_by_email(db, email) is not None:
        raise ConflictError(EMAIL_TAKEN_MESSAGE)

    user = User(
        email=email,
        password_hash=hash_password(data.password.get_secret_value()),
        full_name=data.full_name,
    )
    db.add(user)
    try:
        db.flush()
    except IntegrityError as exc:
        # Duas inscrições simultâneas com o mesmo e-mail: o UNIQUE do banco decide.
        db.rollback()
        raise ConflictError(EMAIL_TAKEN_MESSAGE) from exc

    record_event(
        db,
        action=AuditAction.CREATE,
        entity_type="user",
        entity_id=user.id,
        actor_user_id=user.id,
    )
    db.commit()
    return user
