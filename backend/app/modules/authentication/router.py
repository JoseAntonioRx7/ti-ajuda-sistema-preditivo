"""Endpoints de autenticação.

Token de acesso: vai no corpo da resposta; o frontend o mantém em memória e envia
no cabeçalho `Authorization: Bearer`.
Token de refresh: vai num cookie httpOnly (inacessível a JavaScript, o que protege
contra roubo via XSS), SameSite=Strict e restrito ao caminho `/auth`.
"""

from datetime import UTC, datetime
from typing import Annotated

from fastapi import APIRouter, Cookie, Depends, Response, status
from sqlalchemy.orm import Session

from app.core.config import Settings, get_settings
from app.core.database import get_db
from app.modules.authentication import service
from app.modules.authentication.schemas import LoginRequest, TokenResponse
from app.modules.users.schemas import UserCreate, UserRead
from app.modules.users.service import register_user

REFRESH_COOKIE_NAME = "tiajuda_refresh"

router = APIRouter(prefix="/auth", tags=["auth"])

DbSession = Annotated[Session, Depends(get_db)]
AppSettings = Annotated[Settings, Depends(get_settings)]
RefreshCookie = Annotated[str | None, Cookie(alias=REFRESH_COOKIE_NAME)]


def _set_refresh_cookie(
    response: Response, settings: Settings, session: service.IssuedSession
) -> None:
    max_age = int((session.refresh_expires_at - datetime.now(UTC)).total_seconds())
    response.set_cookie(
        key=REFRESH_COOKIE_NAME,
        value=session.refresh_token,
        max_age=max_age,
        httponly=True,
        secure=settings.refresh_cookie_secure,
        samesite="strict",
        path=settings.refresh_cookie_path,
    )


def _token_response(session: service.IssuedSession) -> TokenResponse:
    return TokenResponse(access_token=session.access_token, expires_in=session.access_expires_in)


@router.post("/register", status_code=status.HTTP_201_CREATED)
def register(data: UserCreate, db: DbSession) -> UserRead:
    return UserRead.model_validate(register_user(db, data))


@router.post("/login")
def login(
    data: LoginRequest, response: Response, db: DbSession, settings: AppSettings
) -> TokenResponse:
    session = service.login(db, settings, data.email, data.password.get_secret_value())
    _set_refresh_cookie(response, settings, session)
    return _token_response(session)


@router.post("/refresh")
def refresh(
    response: Response, db: DbSession, settings: AppSettings, refresh_token: RefreshCookie = None
) -> TokenResponse:
    session = service.refresh(db, settings, refresh_token)
    _set_refresh_cookie(response, settings, session)
    return _token_response(session)


@router.post("/logout", status_code=status.HTTP_204_NO_CONTENT)
def logout(
    response: Response, db: DbSession, settings: AppSettings, refresh_token: RefreshCookie = None
) -> None:
    service.logout(db, refresh_token)
    response.delete_cookie(
        key=REFRESH_COOKIE_NAME,
        path=settings.refresh_cookie_path,
        httponly=True,
        secure=settings.refresh_cookie_secure,
        samesite="strict",
    )
