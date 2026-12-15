"""Dependência que identifica o usuário autenticado a partir do token de acesso."""

from typing import Annotated

from fastapi import Depends
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy.orm import Session

from app.core.config import Settings, get_settings
from app.core.database import get_db
from app.core.errors import AuthenticationError
from app.core.security import InvalidTokenError, decode_access_token
from app.modules.users.models import User
from app.modules.users.service import get_user

# auto_error=False: a resposta 401 segue o formato padrão de erros da API.
_bearer = HTTPBearer(auto_error=False)


def get_current_user(
    credentials: Annotated[HTTPAuthorizationCredentials | None, Depends(_bearer)],
    db: Annotated[Session, Depends(get_db)],
    settings: Annotated[Settings, Depends(get_settings)],
) -> User:
    if credentials is None:
        raise AuthenticationError()
    try:
        user_id = decode_access_token(
            credentials.credentials, settings.jwt_secret_key.get_secret_value()
        )
    except InvalidTokenError as exc:
        raise AuthenticationError("Token inválido ou expirado.") from exc

    user = get_user(db, user_id)
    if user is None or not user.is_active:
        raise AuthenticationError("Token inválido ou expirado.")
    return user


CurrentUser = Annotated[User, Depends(get_current_user)]
