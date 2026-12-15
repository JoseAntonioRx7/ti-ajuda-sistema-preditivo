"""Contratos de entrada e saída da autenticação."""

from typing import Literal

from pydantic import BaseModel, EmailStr, Field, SecretStr

from app.modules.users.schemas import PASSWORD_MAX_LENGTH


class LoginRequest(BaseModel):
    email: EmailStr
    # No login não se aplica a política de tamanho mínimo: a mensagem seria uma dica
    # sobre a senha. Só o teto é mantido, para limitar custo de CPU.
    password: SecretStr = Field(min_length=1, max_length=PASSWORD_MAX_LENGTH)


class TokenResponse(BaseModel):
    access_token: str
    token_type: Literal["bearer"] = "bearer"
    expires_in: int = Field(description="Validade do token de acesso, em segundos.")
