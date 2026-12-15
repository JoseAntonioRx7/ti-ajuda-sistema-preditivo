"""Endpoints de conta do usuário e administração de contas (equipe TIentrega)."""

import uuid

from fastapi import APIRouter, Response, status

from app.core.exceptions import NotFoundError
from app.modules.authentication.cookies import clear_refresh_cookie
from app.modules.authentication.dependencies import (
    AppSettings,
    CurrentUser,
    DbSession,
    PlatformAdmin,
)
from app.modules.users import service
from app.modules.users.models import User
from app.modules.users.schemas import (
    PasswordChange,
    PlatformUserCreate,
    UserRead,
    UserStatusUpdate,
    UserUpdate,
)

router = APIRouter(prefix="/users", tags=["usuários"])


@router.get("/me", response_model=UserRead)
def read_me(user: CurrentUser) -> User:
    return user


@router.patch("/me", response_model=UserRead)
def update_me(payload: UserUpdate, user: CurrentUser, db: DbSession) -> User:
    return service.update_profile(db, user, full_name=payload.full_name)


@router.post("/me/password", status_code=status.HTTP_204_NO_CONTENT)
def change_my_password(
    payload: PasswordChange, user: CurrentUser, db: DbSession, settings: AppSettings
) -> Response:
    """Troca a senha e encerra todas as sessões; o cliente deve fazer login de novo."""
    service.change_password(
        db, user, current_password=payload.current_password, new_password=payload.new_password
    )
    response = Response(status_code=status.HTTP_204_NO_CONTENT)
    clear_refresh_cookie(response, settings)
    return response


# --- Administração da plataforma -------------------------------------------------------


@router.post("", response_model=UserRead, status_code=status.HTTP_201_CREATED)
def create_user(payload: PlatformUserCreate, admin: PlatformAdmin, db: DbSession) -> User:
    return service.create_user(
        db,
        email=payload.email,
        password=payload.password,
        full_name=payload.full_name,
        is_platform_admin=payload.is_platform_admin,
        created_by=admin.id,
    )


@router.patch("/{user_id}/status", response_model=UserRead)
def update_user_status(
    user_id: uuid.UUID, payload: UserStatusUpdate, admin: PlatformAdmin, db: DbSession
) -> User:
    target = db.get(User, user_id)
    if target is None:
        raise NotFoundError("Usuário não encontrado.")
    return service.set_active(db, target, is_active=payload.is_active, actor=admin)
