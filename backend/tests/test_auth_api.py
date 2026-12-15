"""Fluxos de autenticação via API."""

from datetime import UTC, datetime, timedelta

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from httpx2 import Response
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.modules.audit.models import AuditAction, AuditLog
from app.modules.authentication.models import RefreshToken
from tests import factories
from tests.api import API, logged_user, login

COOKIE = get_settings().refresh_cookie_name


def _refresh_with(app: FastAPI, token: str | None) -> Response:
    """Renovação a partir de um cliente "limpo", com um cookie específico
    (simula um atacante de posse de uma cópia do token)."""
    with TestClient(app, cookies={COOKIE: token or ""}) as other:
        return other.post(f"{API}/auth/refresh")


def _login(client: TestClient, email: str, password: str) -> int:
    response = client.post(f"{API}/auth/login", json={"email": email, "password": password})
    return response.status_code


# --- Cadastro ----------------------------------------------------------------------------


def test_public_signup_is_disabled_in_internal_phase(client: TestClient) -> None:
    response = client.post(
        f"{API}/auth/register",
        json={
            "email": "novo@tientrega-teste.com.br",
            "password": "senha longa ficticia",
            "full_name": "Pessoa Fictícia",
        },
    )
    assert response.status_code == 403
    assert response.json()["code"] == "permission_denied"


def test_public_signup_when_enabled(app: FastAPI, client: TestClient) -> None:
    settings = get_settings().model_copy(update={"allow_public_signup": True})
    app.dependency_overrides[get_settings] = lambda: settings
    payload = {
        "email": "  Nova.Pessoa@TIentrega-Teste.com.br ",
        "password": "senha longa ficticia",
        "full_name": "Pessoa Fictícia",
    }
    response = client.post(f"{API}/auth/register", json=payload)
    assert response.status_code == 201
    assert response.json()["email"] == "nova.pessoa@tientrega-teste.com.br"
    assert "password" not in response.text and "hash" not in response.text

    duplicate = client.post(f"{API}/auth/register", json=payload)
    assert duplicate.status_code == 409


# --- Login -------------------------------------------------------------------------------


def test_login_returns_token_and_httponly_cookie(client: TestClient, db_session: Session) -> None:
    user = factories.make_user(db_session, password=factories.DEFAULT_PASSWORD)
    response = client.post(
        f"{API}/auth/login",
        json={"email": user.email.upper(), "password": factories.DEFAULT_PASSWORD},
    )
    assert response.status_code == 200
    body = response.json()
    assert body["token_type"] == "bearer"
    assert body["user"]["email"] == user.email

    cookie_header = response.headers["set-cookie"].lower()
    assert f"{COOKIE}=" in cookie_header
    assert "httponly" in cookie_header
    assert "samesite=strict" in cookie_header
    assert "path=/api/v1/auth" in cookie_header

    me = client.get(f"{API}/users/me", headers={"Authorization": f"Bearer {body['access_token']}"})
    assert me.status_code == 200


def test_wrong_password_and_unknown_email_look_identical(
    client: TestClient, db_session: Session
) -> None:
    user = factories.make_user(db_session, password=factories.DEFAULT_PASSWORD)
    wrong = client.post(f"{API}/auth/login", json={"email": user.email, "password": "errada!!"})
    unknown = client.post(
        f"{API}/auth/login", json={"email": "ninguem@tientrega-teste.com.br", "password": "x"}
    )
    assert wrong.status_code == unknown.status_code == 401
    assert wrong.json() == unknown.json()


def test_inactive_user_cannot_login(client: TestClient, db_session: Session) -> None:
    user = factories.make_user(db_session, password=factories.DEFAULT_PASSWORD, is_active=False)
    assert _login(client, user.email, factories.DEFAULT_PASSWORD) == 401


def test_account_is_locked_after_repeated_failures(client: TestClient, db_session: Session) -> None:
    user = factories.make_user(db_session, password=factories.DEFAULT_PASSWORD)
    for _ in range(get_settings().login_max_failed_attempts):
        assert _login(client, user.email, "senha errada") == 401

    # Mesmo com a senha correta, o acesso fica bloqueado durante a janela.
    assert _login(client, user.email, factories.DEFAULT_PASSWORD) == 401
    db_session.refresh(user)
    assert user.locked_until is not None

    # Após a janela, o acesso volta.
    user.locked_until = datetime.now(UTC) - timedelta(seconds=1)
    db_session.flush()
    assert _login(client, user.email, factories.DEFAULT_PASSWORD) == 200

    failures = db_session.scalars(
        select(AuditLog).where(
            AuditLog.entity_id == user.id, AuditLog.action == AuditAction.LOGIN_FAILED
        )
    ).all()
    assert len(failures) == get_settings().login_max_failed_attempts + 1


def test_successful_login_resets_failure_counter(client: TestClient, db_session: Session) -> None:
    user = factories.make_user(db_session, password=factories.DEFAULT_PASSWORD)
    _login(client, user.email, "senha errada")
    assert _login(client, user.email, factories.DEFAULT_PASSWORD) == 200
    db_session.refresh(user)
    assert user.failed_login_attempts == 0
    assert user.last_login_at is not None


# --- Token de acesso -----------------------------------------------------------------------


@pytest.mark.parametrize(
    "headers",
    [{}, {"Authorization": "Bearer invalido"}, {"Authorization": "Basic abc"}],
    ids=["sem-token", "token-invalido", "esquema-errado"],
)
def test_protected_routes_require_valid_token(client: TestClient, headers: dict[str, str]) -> None:
    response = client.get(f"{API}/users/me", headers=headers)
    assert response.status_code == 401
    assert response.headers["www-authenticate"] == "Bearer"


def test_deactivated_user_token_stops_working_immediately(
    client: TestClient, db_session: Session
) -> None:
    logged = logged_user(client, db_session)
    logged.user.is_active = False
    db_session.flush()
    assert client.get(f"{API}/users/me", headers=logged.headers).status_code == 401


# --- Renovação e logout ----------------------------------------------------------------------


def test_refresh_rotates_token(client: TestClient, db_session: Session) -> None:
    user = factories.make_user(db_session, password=factories.DEFAULT_PASSWORD)
    login(client, user.email)
    first_cookie = client.cookies.get(COOKIE)

    response = client.post(f"{API}/auth/refresh")
    assert response.status_code == 200
    assert response.json()["access_token"]
    second_cookie = client.cookies.get(COOKIE)
    assert second_cookie and second_cookie != first_cookie

    tokens = db_session.scalars(select(RefreshToken).where(RefreshToken.user_id == user.id)).all()
    assert len(tokens) == 2
    old = next(t for t in tokens if t.revoked_at is not None)
    assert old.replaced_by_id is not None


def test_refresh_token_reuse_revokes_whole_family(
    app: FastAPI, client: TestClient, db_session: Session
) -> None:
    user = factories.make_user(db_session, password=factories.DEFAULT_PASSWORD)
    login(client, user.email)
    stolen = client.cookies.get(COOKIE)
    assert client.post(f"{API}/auth/refresh").status_code == 200  # uso legítimo
    legit = client.cookies.get(COOKIE)

    # Atacante reutiliza o token antigo: rejeitado e a família inteira é revogada.
    reuse = _refresh_with(app, stolen)
    assert reuse.status_code == 401
    assert "max-age=0" in reuse.headers["set-cookie"].lower()  # cookie apagado

    # O token legítimo também deixou de valer.
    assert _refresh_with(app, legit).status_code == 401

    alert = db_session.scalar(
        select(AuditLog).where(AuditLog.action == AuditAction.TOKEN_REUSE_DETECTED)
    )
    assert alert is not None and alert.actor_user_id == user.id


def test_refresh_without_cookie_is_rejected(client: TestClient) -> None:
    assert client.post(f"{API}/auth/refresh").status_code == 401


def test_expired_refresh_token_is_rejected(client: TestClient, db_session: Session) -> None:
    user = factories.make_user(db_session, password=factories.DEFAULT_PASSWORD)
    login(client, user.email)
    token = db_session.scalars(select(RefreshToken).where(RefreshToken.user_id == user.id)).one()
    token.expires_at = datetime.now(UTC) - timedelta(seconds=1)
    db_session.flush()
    assert client.post(f"{API}/auth/refresh").status_code == 401


def test_logout_revokes_session(app: FastAPI, client: TestClient, db_session: Session) -> None:
    user = factories.make_user(db_session, password=factories.DEFAULT_PASSWORD)
    login(client, user.email)
    cookie = client.cookies.get(COOKIE)

    assert client.post(f"{API}/auth/logout").status_code == 204
    assert _refresh_with(app, cookie).status_code == 401
    # Idempotente
    assert client.post(f"{API}/auth/logout").status_code == 204


def test_request_id_is_returned_and_audited(client: TestClient, db_session: Session) -> None:
    user = factories.make_user(db_session, password=factories.DEFAULT_PASSWORD)
    response = client.post(
        f"{API}/auth/login",
        json={"email": user.email, "password": factories.DEFAULT_PASSWORD},
        headers={"X-Request-ID": "req-teste-123456"},
    )
    assert response.headers["x-request-id"] == "req-teste-123456"
    entry = db_session.scalar(
        select(AuditLog).where(AuditLog.action == AuditAction.LOGIN, AuditLog.entity_id == user.id)
    )
    assert entry is not None and entry.request_id == "req-teste-123456"


def test_validation_errors_never_echo_submitted_values(client: TestClient) -> None:
    """O 422 padrão do FastAPI devolve o valor enviado (`input`), inclusive senhas."""
    secret = "senha-que-nao-pode-voltar-" + "x" * 150
    response = client.post(
        f"{API}/auth/login", json={"email": "alguem@tientrega-teste.com.br", "password": secret}
    )
    assert response.status_code == 422
    assert "senha-que-nao-pode-voltar" not in response.text
    body = response.json()
    assert body["code"] == "validation_error"
    assert body["detail"][0]["loc"] == ["body", "password"]
    assert set(body["detail"][0]) == {"loc", "msg", "type"}
