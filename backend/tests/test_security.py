import uuid
from datetime import UTC, datetime, timedelta

import jwt
import pytest

from app.core import security

SECRET = "segredo-de-teste-com-mais-de-32-caracteres"


def test_password_hash_is_argon2id_and_verifies() -> None:
    hashed = security.hash_password("senha-ficticia-123")
    assert hashed.startswith("$argon2id$")
    assert security.verify_password("senha-ficticia-123", hashed)[0] is True
    assert security.verify_password("outra-senha-qualquer", hashed)[0] is False


def test_access_token_roundtrip() -> None:
    user_id = uuid.uuid4()
    token = security.create_access_token(user_id, SECRET, timedelta(minutes=5))
    assert security.decode_access_token(token, SECRET) == user_id


def test_expired_access_token_is_rejected() -> None:
    past = datetime.now(UTC) - timedelta(hours=1)
    token = security.create_access_token(uuid.uuid4(), SECRET, timedelta(minutes=5), now=past)
    with pytest.raises(security.InvalidTokenError):
        security.decode_access_token(token, SECRET)


def test_token_signed_with_another_secret_is_rejected() -> None:
    token = security.create_access_token(uuid.uuid4(), "x" * 40, timedelta(minutes=5))
    with pytest.raises(security.InvalidTokenError):
        security.decode_access_token(token, SECRET)


def _claims(**overrides: object) -> dict[str, object]:
    now = datetime.now(UTC)
    return {
        "sub": str(uuid.uuid4()),
        "type": "access",
        "iss": security.JWT_ISSUER,
        "iat": now,
        "exp": now + timedelta(minutes=5),
    } | overrides


@pytest.mark.parametrize(
    "claims",
    [_claims(type="refresh"), _claims(iss="outro-sistema"), _claims(sub="nao-e-uuid")],
    ids=["tipo-errado", "emissor-errado", "sub-invalido"],
)
def test_tokens_with_wrong_claims_are_rejected(claims: dict[str, object]) -> None:
    token = jwt.encode(claims, SECRET, algorithm=security.JWT_ALGORITHM)
    with pytest.raises(security.InvalidTokenError):
        security.decode_access_token(token, SECRET)


def test_unsigned_token_is_rejected() -> None:
    """Ataque clássico: token com alg=none, sem assinatura."""
    token = jwt.encode(_claims(), key=None, algorithm="none")
    with pytest.raises(security.InvalidTokenError):
        security.decode_access_token(token, SECRET)


def test_refresh_token_is_random_and_only_hash_is_kept() -> None:
    first, second = security.new_refresh_token(), security.new_refresh_token()
    assert first.value != second.value
    assert first.digest == security.hash_refresh_token(first.value)
    assert first.value not in first.digest
