"""Contratos de entrada e saída de usuários."""

import uuid
from datetime import datetime
from typing import Annotated

from pydantic import BaseModel, ConfigDict, EmailStr, SecretStr, StringConstraints, field_validator

PASSWORD_MIN_LENGTH = 10
# Limite superior protege contra senhas gigantes usadas para consumir CPU no argon2.
PASSWORD_MAX_LENGTH = 128

FullName = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=150)]


class UserCreate(BaseModel):
    email: EmailStr
    password: SecretStr
    full_name: FullName

    @field_validator("password")
    @classmethod
    def _password_length(cls, value: SecretStr) -> SecretStr:
        length = len(value.get_secret_value())
        if not PASSWORD_MIN_LENGTH <= length <= PASSWORD_MAX_LENGTH:
            raise ValueError(
                f"A senha deve ter entre {PASSWORD_MIN_LENGTH} e {PASSWORD_MAX_LENGTH} caracteres."
            )
        return value


class UserRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    email: str
    full_name: str
    created_at: datetime
