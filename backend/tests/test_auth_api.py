"""Cadastro, login, refresh com rotação, logout e /users/me."""

from datetime import UTC, datetime, timedelta

from fastapi.testclient import TestClient
from sqlalchemy import select, update
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.core.security import create_access_token
from app.modules.audit.models import AuditAction, AuditLog
from app.modules.authentication.models import RefreshToken
from app.modules.authentication.router import REFRESH_COOKIE_NAME
from app.modules.users.models import User
from tests.api import (
    API,
    PASSWORD,
    bearer,
    login,
    new_email,
    register,
    signed_up_user,
    use_refresh_cookie,
)


def _user(db: Session, email: str) -> User:
    user = db.scalar(select(User).where(User.email == email))
    assert user is not None
    return user


# --- Cadastro -------------------------------------------------------------------------


def test_register_creates_user_without_exposing_password_hash(
    client: TestClient, db_session: Session
) -> None:
    email = new_email()
    response = register(client, email)

    assert response.status_code == 201
    body = response.json()
    assert body["email"] == email
    assert "password" not in response.text
    assert "hash" not in response.text
    assert _user(db_session, email).password_hash.startswith("$argon2id$")


def test_register_normalizes_email_and_blocks_case_variants(client: TestClient) -> None:
    email = new_email()
    assert register(client, f"  {email.upper()}  ").json()["email"] == email

    duplicate = register(client, email.capitalize())
    assert duplicate.status_code == 409
    assert duplicate.json() == {"detail": "Já existe uma conta com este e-mail."}


def test_validation_errors_never_echo_the_password(client: TestClient) -> None:
    response = register(client, password="curtinha")

    assert response.status_code == 422
    assert "curtinha" not in response.text
    error = response.json()["detail"][0]
    assert error["loc"] == ["body", "password"]
    assert "entre 10 e 128" in error["msg"]


# --- Login ----------------------------------------------------------------------------


def test_login_returns_access_token_and_protected_refresh_cookie(client: TestClient) -> None:
    email = new_email()
    register(client, email)
    response = login(client, email)

    assert response.status_code == 200
    body = response.json()
    assert body["token_type"] == "bearer"
    assert body["expires_in"] == get_settings().access_token_ttl_minutes * 60

    cookie = response.headers["set-cookie"]
    assert cookie.startswith(f"{REFRESH_COOKIE_NAME}=")
    for attribute in ("HttpOnly", "Secure", "SameSite=strict", f"Path={API}/auth"):
        assert attribute in cookie
    # O refresh token nunca aparece no corpo (fica inacessível a JavaScript).
    assert response.cookies[REFRESH_COOKIE_NAME] not in response.text


def test_login_failures_do_not_reveal_whether_email_exists(client: TestClient) -> None:
    email = new_email()
    register(client, email)

    wrong_password = login(client, email, "senha-errada-123")
    unknown_email = login(client, new_email())

    assert wrong_password.status_code == unknown_email.status_code == 401
    assert wrong_password.json() == unknown_email.json() == {"detail": "E-mail ou senha inválidos."}
    assert REFRESH_COOKIE_NAME not in wrong_password.headers.get("set-cookie", "")


def test_inactive_user_cannot_login(client: TestClient, db_session: Session) -> None:
    email = new_email()
    register(client, email)
    _user(db_session, email).is_active = False
    db_session.flush()

    response = login(client, email)
    assert response.status_code == 401
    assert response.json() == {"detail": "E-mail ou senha inválidos."}


def test_login_is_audited_with_the_request_id(client: TestClient, db_session: Session) -> None:
    email = new_email()
    register(client, email)
    response = login(client, email)

    user = _user(db_session, email)
    event = db_session.scalar(
        select(AuditLog).where(
            AuditLog.actor_user_id == user.id, AuditLog.action == AuditAction.LOGIN
        )
    )
    assert event is not None
    assert event.company_id is None
    assert event.request_id == response.headers["X-Request-ID"]


# --- Token de acesso / users/me -------------------------------------------------------


def test_me_returns_the_authenticated_user(client: TestClient) -> None:
    email, headers = signed_up_user(client)
    response = client.get(f"{API}/users/me", headers=headers)
    assert response.status_code == 200
    assert response.json()["email"] == email


def test_me_without_token_is_401_with_bearer_challenge(client: TestClient) -> None:
    response = client.get(f"{API}/users/me")
    assert response.status_code == 401
    assert response.headers["WWW-Authenticate"] == "Bearer"


def test_me_rejects_garbage_and_expired_tokens(client: TestClient, db_session: Session) -> None:
    email, _ = signed_up_user(client)
    user = _user(db_session, email)
    secret = get_settings().jwt_secret_key.get_secret_value()
    expired = create_access_token(
        user.id, secret, timedelta(minutes=1), now=datetime.now(UTC) - timedelta(hours=1)
    )

    for token in ("isto-nao-e-um-jwt", expired):
        response = client.get(f"{API}/users/me", headers=bearer(token))
        assert response.status_code == 401
        assert response.json() == {"detail": "Token inválido ou expirado."}


def test_token_of_deactivated_user_stops_working(client: TestClient, db_session: Session) -> None:
    email, headers = signed_up_user(client)
    _user(db_session, email).is_active = False
    db_session.flush()

    assert client.get(f"{API}/users/me", headers=headers).status_code == 401


# --- Refresh com rotação --------------------------------------------------------------


def _login_and_get_refresh(client: TestClient) -> str:
    email = new_email()
    register(client, email)
    token: str = login(client, email).cookies[REFRESH_COOKIE_NAME]
    return token


def test_refresh_rotates_the_refresh_token(client: TestClient) -> None:
    first = _login_and_get_refresh(client)

    response = client.post(f"{API}/auth/refresh")

    assert response.status_code == 200
    second = response.cookies[REFRESH_COOKIE_NAME]
    assert second != first
    me = client.get(f"{API}/users/me", headers=bearer(response.json()["access_token"]))
    assert me.status_code == 200


def test_reusing_an_old_refresh_token_revokes_the_whole_session(client: TestClient) -> None:
    stolen = _login_and_get_refresh(client)
    legit = client.post(f"{API}/auth/refresh").cookies[REFRESH_COOKIE_NAME]

    # Atacante usa o token antigo (já rotacionado).
    use_refresh_cookie(client, stolen)
    assert client.post(f"{API}/auth/refresh").status_code == 401

    # A sessão legítima também foi derrubada: a família inteira foi revogada.
    use_refresh_cookie(client, legit)
    response = client.post(f"{API}/auth/refresh")
    assert response.status_code == 401
    assert response.json() == {"detail": "Sessão inválida ou expirada. Entre novamente."}


def test_expired_refresh_token_is_rejected(client: TestClient, db_session: Session) -> None:
    _login_and_get_refresh(client)
    db_session.execute(
        update(RefreshToken).values(expires_at=datetime.now(UTC) - timedelta(seconds=1))
    )

    assert client.post(f"{API}/auth/refresh").status_code == 401


def test_refresh_without_cookie_or_with_unknown_token_is_401(client: TestClient) -> None:
    assert client.post(f"{API}/auth/refresh").status_code == 401
    use_refresh_cookie(client, "token-que-nunca-existiu")
    assert client.post(f"{API}/auth/refresh").status_code == 401


def test_only_the_hash_of_the_refresh_token_is_stored(
    client: TestClient, db_session: Session
) -> None:
    token = _login_and_get_refresh(client)
    hashes = db_session.scalars(select(RefreshToken.token_hash)).all()
    assert token not in hashes
    assert len(hashes) == 1


# --- Logout ---------------------------------------------------------------------------


def test_logout_revokes_the_session_and_clears_the_cookie(client: TestClient) -> None:
    token = _login_and_get_refresh(client)

    response = client.post(f"{API}/auth/logout")
    assert response.status_code == 204
    assert f"{REFRESH_COOKIE_NAME}=" in response.headers["set-cookie"]
    assert "Max-Age=0" in response.headers["set-cookie"]

    use_refresh_cookie(client, token)
    assert client.post(f"{API}/auth/refresh").status_code == 401


def test_logout_without_session_is_harmless(client: TestClient) -> None:
    assert client.post(f"{API}/auth/logout").status_code == 204


def test_password_is_not_required_to_be_long_on_login(client: TestClient) -> None:
    """Política de tamanho só vale no cadastro; no login não damos dicas sobre a senha."""
    email = new_email()
    register(client, email, PASSWORD)
    response = login(client, email, "x")
    assert response.status_code == 401
