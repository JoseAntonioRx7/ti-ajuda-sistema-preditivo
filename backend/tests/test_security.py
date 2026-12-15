import uuid
from datetime import UTC, datetime, timedelta

import jwt
import pytest

from app.core.config import get_settings
from app.core.exceptions import AuthenticationError
from app.core.security import (
    check_password_policy,
    create_access_token,
    decode_access_token,
    hash_password,
    hash_refresh_token,
    verify_password,
)

settings = get_settings()


def test_password_hash_is_argon2id_and_verifies() -> None:
    hashed = hash_password("uma senha longa")
    assert hashed.startswith("$argon2id$")
    assert verify_password("uma senha longa", hashed)[0]
    assert not verify_password("outra senha", hashed)[0]


def test_missing_hash_never_verifies() -> None:
    assert verify_password("qualquer coisa", None) == (False, None)


@pytest.mark.parametrize(
    "password",
    ["curta", "x" * 129, "pessoa@tientrega-teste.com.br", "PESSOA", "aaaaaaaaaaaa"],
)
def test_password_policy_rejects(password: str) -> None:
    with pytest.raises(ValueError):
        check_password_policy(password, "pessoa@tientrega-teste.com.br")


def test_password_policy_accepts_passphrase() -> None:
    check_password_policy("cavalo correto bateria grampo", "pessoa@tientrega-teste.com.br")


def test_access_token_roundtrip() -> None:
    user_id = uuid.uuid4()
    token, expires_in = create_access_token(user_id, 3, settings)
    claims = decode_access_token(token, settings)
    assert claims.user_id == user_id
    assert claims.credentials_version == 3
    assert expires_in == settings.access_token_ttl_minutes * 60


def _forge(**overrides: object) -> str:
    now = datetime.now(UTC)
    payload: dict[str, object] = {
        "sub": str(uuid.uuid4()),
        "ver": 0,
        "type": "access",
        "iss": settings.jwt_issuer,
        "aud": settings.jwt_audience,
        "iat": now,
        "exp": now + timedelta(minutes=5),
    }
    payload.update(overrides)
    return jwt.encode(payload, settings.jwt_secret_key.get_secret_value(), algorithm="HS256")


@pytest.mark.parametrize(
    "token",
    [
        _forge(exp=datetime.now(UTC) - timedelta(seconds=1)),
        _forge(type="refresh"),
        _forge(aud="outro-sistema"),
        _forge(iss="outro-emissor"),
        _forge(sub="nao-e-uuid"),
        jwt.encode({"sub": str(uuid.uuid4())}, "chave-errada-com-tamanho-suficiente-123", "HS256"),
        jwt.encode({"sub": str(uuid.uuid4()), "type": "access"}, key=None, algorithm="none"),
        "lixo",
    ],
    ids=["expirado", "tipo", "audiencia", "emissor", "sub", "assinatura", "alg-none", "lixo"],
)
def test_invalid_access_tokens_are_rejected(token: str) -> None:
    with pytest.raises(AuthenticationError):
        decode_access_token(token, settings)


def test_refresh_token_hash_is_deterministic_and_not_the_token() -> None:
    assert hash_refresh_token("abc") == hash_refresh_token("abc")
    assert hash_refresh_token("abc") != "abc"
