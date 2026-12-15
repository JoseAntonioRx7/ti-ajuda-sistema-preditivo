from typing import Annotated, Literal

from pydantic import BaseModel, Field

from app.core.security import PASSWORD_MAX_LENGTH
from app.modules.users.schemas import NormalizedEmail, UserRead


class LoginRequest(BaseModel):
    email: NormalizedEmail
    # Sem mínimo aqui: a política vale para criar senhas, não para tentar entrar.
    password: Annotated[str, Field(min_length=1, max_length=PASSWORD_MAX_LENGTH)]


class AccessTokenResponse(BaseModel):
    access_token: str
    token_type: Literal["bearer"] = "bearer"
    expires_in: int = Field(description="Validade do token de acesso, em segundos.")
    user: UserRead
