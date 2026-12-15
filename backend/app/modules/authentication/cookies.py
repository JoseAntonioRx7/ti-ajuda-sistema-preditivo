"""Cookie HttpOnly do token de renovação.

HttpOnly + SameSite=Strict + caminho restrito a /auth: inacessível a JavaScript
(mitiga XSS) e não enviado em requisições originadas de outros sites (mitiga CSRF).
"""

from datetime import datetime

from fastapi import Request, Response

from app.core.config import Settings


def _path(settings: Settings) -> str:
    return f"{settings.api_prefix}/auth"


def read_refresh_cookie(request: Request, settings: Settings) -> str | None:
    return request.cookies.get(settings.refresh_cookie_name)


def set_refresh_cookie(
    response: Response, value: str, expires_at: datetime, settings: Settings
) -> None:
    response.set_cookie(
        key=settings.refresh_cookie_name,
        value=value,
        expires=expires_at,
        path=_path(settings),
        httponly=True,
        secure=settings.refresh_cookie_secure,
        samesite="strict",
    )


def clear_refresh_cookie(response: Response, settings: Settings) -> None:
    response.delete_cookie(
        key=settings.refresh_cookie_name,
        path=_path(settings),
        httponly=True,
        secure=settings.refresh_cookie_secure,
        samesite="strict",
    )
