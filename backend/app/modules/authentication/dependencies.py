"""Dependências de autenticação para os routers."""

from typing import Annotated

from fastapi import Depends
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy.orm import Session

from app.core.config import Settings, get_settings
from app.core.database import get_db
from app.core.exceptions import AuthenticationError, PermissionDeniedError
from app.core.security import decode_access_token
from app.modules.users.models import User

_bearer = HTTPBearer(auto_error=False, description="Token de acesso (JWT)")

DbSession = Annotated[Session, Depends(get_db)]
AppSettings = Annotated[Settings, Depends(get_settings)]


def get_current_user(
    db: DbSession,
    settings: AppSettings,
    credentials: Annotated[HTTPAuthorizationCredentials | None, Depends(_bearer)],
) -> User:
    if credentials is None:
        raise AuthenticationError("Autenticação necessária.")

    claims = decode_access_token(credentials.credentials, settings)
    user = db.get(User, claims.user_id)
    # O usuário é sempre recarregado do banco: desativação e troca de senha valem na hora.
    if user is None or not user.is_active or user.credentials_version != claims.credentials_version:
        raise AuthenticationError("Sessão inválida ou expirada. Faça login novamente.")
    return user


CurrentUser = Annotated[User, Depends(get_current_user)]


def require_platform_admin(user: CurrentUser) -> User:
    if not user.is_platform_admin:
        raise PermissionDeniedError("Ação restrita à administração da plataforma.")
    return user


PlatformAdmin = Annotated[User, Depends(require_platform_admin)]
