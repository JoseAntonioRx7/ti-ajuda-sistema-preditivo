"""Endpoints de autenticação.

Entrega de tokens pensada para o frontend React (SPA):
- Token de acesso no corpo da resposta; o frontend o mantém apenas em memória.
- Token de renovação em cookie HttpOnly (ver `cookies.py`).
"""

from fastapi import APIRouter, Request, Response, status
from fastapi.responses import JSONResponse

from app.core.exceptions import AuthenticationError, PermissionDeniedError
from app.modules.authentication import service
from app.modules.authentication.cookies import (
    clear_refresh_cookie,
    read_refresh_cookie,
    set_refresh_cookie,
)
from app.modules.authentication.dependencies import AppSettings, DbSession
from app.modules.authentication.schemas import AccessTokenResponse, LoginRequest
from app.modules.users import service as users_service
from app.modules.users.schemas import UserCreate, UserRead

router = APIRouter(prefix="/auth", tags=["autenticação"])


def _token_response(pair: service.TokenPair) -> AccessTokenResponse:
    return AccessTokenResponse(
        access_token=pair.access_token,
        expires_in=pair.access_expires_in,
        user=UserRead.model_validate(pair.user),
    )


@router.post("/register", response_model=UserRead, status_code=status.HTTP_201_CREATED)
def register(payload: UserCreate, db: DbSession, settings: AppSettings) -> UserRead:
    """Cadastro aberto. Desligado na fase interna (TIAJUDA_ALLOW_PUBLIC_SIGNUP=false)."""
    if not settings.allow_public_signup:
        raise PermissionDeniedError(
            "Cadastro indisponível. Solicite seu acesso à equipe TIentrega."
        )
    user = users_service.create_user(
        db, email=payload.email, password=payload.password, full_name=payload.full_name
    )
    return UserRead.model_validate(user)


@router.post("/login", response_model=AccessTokenResponse)
def login(
    payload: LoginRequest, response: Response, db: DbSession, settings: AppSettings
) -> AccessTokenResponse:
    pair = service.login(db, payload.email, payload.password, settings)
    set_refresh_cookie(response, pair.refresh_token, pair.refresh_expires_at, settings)
    return _token_response(pair)


@router.post(
    "/refresh",
    response_model=AccessTokenResponse,
    responses={401: {"description": "Sessão inválida; o cookie é removido."}},
)
def refresh(
    request: Request, response: Response, db: DbSession, settings: AppSettings
) -> AccessTokenResponse | JSONResponse:
    refresh_token = read_refresh_cookie(request, settings)
    try:
        if not refresh_token:
            raise AuthenticationError(service.INVALID_SESSION)
        pair = service.refresh(db, refresh_token, settings)
    except AuthenticationError as exc:
        # Resposta montada aqui (e não pelo handler global) para também apagar o cookie.
        error = JSONResponse(
            status_code=status.HTTP_401_UNAUTHORIZED,
            content={"detail": exc.message, "code": exc.code},
            headers={"WWW-Authenticate": "Bearer"},
        )
        clear_refresh_cookie(error, settings)
        return error
    set_refresh_cookie(response, pair.refresh_token, pair.refresh_expires_at, settings)
    return _token_response(pair)


@router.post("/logout", status_code=status.HTTP_204_NO_CONTENT)
def logout(request: Request, db: DbSession, settings: AppSettings) -> Response:
    service.logout(db, read_refresh_cookie(request, settings))
    response = Response(status_code=status.HTTP_204_NO_CONTENT)
    clear_refresh_cookie(response, settings)
    return response
