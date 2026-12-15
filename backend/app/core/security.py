"""Primitivas de segurança: hash de senha, tokens de acesso (JWT) e tokens de refresh.

Funções puras: não acessam banco nem HTTP. As regras de sessão (rotação, revogação)
ficam em `modules/authentication/service.py`.
"""

import hashlib
import secrets
import uuid
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from functools import lru_cache

import jwt
from pwdlib import PasswordHash

JWT_ALGORITHM = "HS256"
JWT_ISSUER = "tiajuda"
ACCESS_TOKEN_TYPE = "access"


@lru_cache
def _password_hasher() -> PasswordHash:
    # argon2id com os parâmetros recomendados pela biblioteca (OWASP).
    return PasswordHash.recommended()


@lru_cache
def _dummy_hash() -> str:
    return _password_hasher().hash(secrets.token_urlsafe(16))


def hash_password(password: str) -> str:
    return _password_hasher().hash(password)


def verify_password(password: str, password_hash: str) -> tuple[bool, str | None]:
    """Retorna (válida, novo_hash). `novo_hash` vem preenchido quando os parâmetros
    do algoritmo mudaram e a senha deve ser regravada com o hash atualizado."""
    return _password_hasher().verify_and_update(password, password_hash)


def burn_password_check(password: str) -> None:
    """Gasta o mesmo tempo de uma verificação real.

    Usado quando o e-mail não existe, para que o tempo de resposta do login não
    revele quais e-mails estão cadastrados.
    """
    _password_hasher().verify(password, _dummy_hash())


class InvalidTokenError(Exception):
    """Token ausente, malformado, expirado, adulterado ou de tipo errado."""


def create_access_token(
    user_id: uuid.UUID, secret: str, ttl: timedelta, now: datetime | None = None
) -> str:
    issued_at = now or datetime.now(UTC)
    payload = {
        "sub": str(user_id),
        "type": ACCESS_TOKEN_TYPE,
        "iss": JWT_ISSUER,
        "iat": issued_at,
        "exp": issued_at + ttl,
    }
    return jwt.encode(payload, secret, algorithm=JWT_ALGORITHM)


def decode_access_token(token: str, secret: str) -> uuid.UUID:
    """Valida assinatura, expiração, emissor e tipo; devolve o id do usuário."""
    try:
        payload = jwt.decode(
            token,
            secret,
            algorithms=[JWT_ALGORITHM],
            issuer=JWT_ISSUER,
            options={"require": ["sub", "exp", "iat", "iss", "type"]},
        )
        if payload["type"] != ACCESS_TOKEN_TYPE:
            raise InvalidTokenError("tipo de token inválido")
        return uuid.UUID(payload["sub"])
    except (jwt.PyJWTError, ValueError) as exc:
        raise InvalidTokenError(str(exc)) from exc


@dataclass(frozen=True, slots=True)
class OpaqueToken:
    """Token de refresh: o valor vai para o cliente; só o hash fica no banco."""

    value: str
    digest: str


def new_refresh_token() -> OpaqueToken:
    value = secrets.token_urlsafe(32)
    return OpaqueToken(value=value, digest=hash_refresh_token(value))


def hash_refresh_token(value: str) -> str:
    # SHA-256 basta: o token tem 256 bits de entropia, não é senha escolhida por pessoa.
    return hashlib.sha256(value.encode()).hexdigest()
