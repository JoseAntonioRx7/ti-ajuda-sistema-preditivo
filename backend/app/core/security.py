"""Primitivas de segurança: senhas, tokens de acesso e tokens de renovação.

Decisões:
- Senhas: argon2id via pwdlib (passlib está sem manutenção ativa). `verify_and_update`
  permite migrar hashes automaticamente se os parâmetros recomendados mudarem.
- Token de acesso: JWT curto (15 min por padrão), assinado com HMAC. Carrega `ver`
  (versão de credenciais do usuário): trocar a senha ou desativar a conta invalida
  imediatamente todos os tokens de acesso emitidos antes.
- Token de renovação: valor opaco e aleatório, guardado no banco apenas como hash
  SHA-256. Não é JWT porque precisa ser revogável e rotacionado a cada uso.
"""

import hashlib
import secrets
import uuid
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta

import jwt
from pwdlib import PasswordHash

from app.core.config import Settings
from app.core.exceptions import AuthenticationError

_password_hash = PasswordHash.recommended()

# Hash de uma senha aleatória, usado quando o e-mail não existe: o tempo de resposta do
# login fica igual ao de uma senha errada, sem revelar quais e-mails estão cadastrados.
_DUMMY_HASH = _password_hash.hash(secrets.token_urlsafe(32))

PASSWORD_MIN_LENGTH = 10
# Limite superior evita abuso de CPU com senhas gigantes (argon2 é caro de propósito).
PASSWORD_MAX_LENGTH = 128

ACCESS_TOKEN_TYPE = "access"


def hash_password(password: str) -> str:
    return _password_hash.hash(password)


def verify_password(password: str, password_hash: str | None) -> tuple[bool, str | None]:
    """Verifica a senha. Retorna (válida, novo_hash_se_precisar_atualizar).

    Com `password_hash=None` executa uma verificação falsa de mesmo custo.
    """
    if password_hash is None:
        _password_hash.verify(password, _DUMMY_HASH)
        return False, None
    return _password_hash.verify_and_update(password, password_hash)


def check_password_policy(password: str, email: str) -> None:
    """Política baseada em comprimento (NIST SP 800-63B), sem regras de composição
    que levam a senhas previsíveis. Comprimento é validado também nos schemas."""
    if not PASSWORD_MIN_LENGTH <= len(password) <= PASSWORD_MAX_LENGTH:
        raise ValueError(
            f"A senha deve ter entre {PASSWORD_MIN_LENGTH} e {PASSWORD_MAX_LENGTH} caracteres."
        )
    normalized = password.strip().lower()
    local_part = email.split("@", 1)[0].lower()
    if normalized in {email.lower(), local_part}:
        raise ValueError("A senha não pode ser igual ao e-mail.")
    if len(set(password)) < 4:
        raise ValueError("A senha é muito repetitiva.")


# --- Token de acesso (JWT) ------------------------------------------------------------


@dataclass(frozen=True)
class AccessTokenClaims:
    user_id: uuid.UUID
    credentials_version: int


def create_access_token(
    user_id: uuid.UUID, credentials_version: int, settings: Settings
) -> tuple[str, int]:
    """Retorna (token, validade_em_segundos)."""
    now = datetime.now(UTC)
    ttl = timedelta(minutes=settings.access_token_ttl_minutes)
    payload = {
        "sub": str(user_id),
        "ver": credentials_version,
        "type": ACCESS_TOKEN_TYPE,
        "iss": settings.jwt_issuer,
        "aud": settings.jwt_audience,
        "iat": now,
        "exp": now + ttl,
        "jti": uuid.uuid4().hex,
    }
    token = jwt.encode(
        payload, settings.jwt_secret_key.get_secret_value(), algorithm=settings.jwt_algorithm
    )
    return token, int(ttl.total_seconds())


def decode_access_token(token: str, settings: Settings) -> AccessTokenClaims:
    try:
        payload = jwt.decode(
            token,
            settings.jwt_secret_key.get_secret_value(),
            # Lista explícita: impede ataques de troca de algoritmo (ex.: "none").
            algorithms=[settings.jwt_algorithm],
            audience=settings.jwt_audience,
            issuer=settings.jwt_issuer,
            options={"require": ["sub", "exp", "iat", "iss", "aud", "type", "ver"]},
        )
        if payload["type"] != ACCESS_TOKEN_TYPE:
            raise AuthenticationError("Token inválido.")
        return AccessTokenClaims(
            user_id=uuid.UUID(payload["sub"]), credentials_version=int(payload["ver"])
        )
    except jwt.ExpiredSignatureError as exc:
        raise AuthenticationError("Sessão expirada.") from exc
    except (jwt.InvalidTokenError, ValueError, TypeError) as exc:
        raise AuthenticationError("Token inválido.") from exc


# --- Token de renovação (opaco) -------------------------------------------------------


def generate_refresh_token() -> str:
    return secrets.token_urlsafe(48)


def hash_refresh_token(token: str) -> str:
    """SHA-256 é adequado aqui: o token tem 384 bits de entropia, não é uma senha."""
    return hashlib.sha256(token.encode()).hexdigest()
