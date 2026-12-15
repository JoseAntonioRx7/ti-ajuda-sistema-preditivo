"""Endpoints do próprio usuário."""

from fastapi import APIRouter

from app.modules.authentication.dependencies import CurrentUser
from app.modules.users.schemas import UserRead

router = APIRouter(prefix="/users", tags=["users"])


@router.get("/me")
def read_me(user: CurrentUser) -> UserRead:
    return UserRead.model_validate(user)
