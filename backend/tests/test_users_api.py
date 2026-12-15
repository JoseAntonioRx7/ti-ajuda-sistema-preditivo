from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.modules.authentication.models import RefreshToken
from tests import factories
from tests.api import API, logged_user, login

NEW_PASSWORD = "nova senha muito longa"


def test_read_and_update_profile(client: TestClient, db_session: Session) -> None:
    me = logged_user(client, db_session)
    response = client.patch(
        f"{API}/users/me", json={"full_name": "  Nome Atualizado "}, headers=me.headers
    )
    assert response.status_code == 200
    assert response.json()["full_name"] == "Nome Atualizado"
    assert "password_hash" not in response.text


def test_change_password_ends_all_sessions(client: TestClient, db_session: Session) -> None:
    me = logged_user(client, db_session)
    response = client.post(
        f"{API}/users/me/password",
        json={"current_password": factories.DEFAULT_PASSWORD, "new_password": NEW_PASSWORD},
        headers=me.headers,
    )
    assert response.status_code == 204

    # Token de acesso antigo deixa de valer na hora (versão de credenciais mudou).
    assert client.get(f"{API}/users/me", headers=me.headers).status_code == 401
    # Todas as sessões de renovação foram revogadas.
    active = db_session.scalars(
        select(RefreshToken).where(
            RefreshToken.user_id == me.user.id, RefreshToken.revoked_at.is_(None)
        )
    ).all()
    assert active == []
    # A nova senha funciona; a antiga não.
    login(client, me.user.email, NEW_PASSWORD)
    old = client.post(
        f"{API}/auth/login",
        json={"email": me.user.email, "password": factories.DEFAULT_PASSWORD},
    )
    assert old.status_code == 401


def test_change_password_requires_current_password(client: TestClient, db_session: Session) -> None:
    me = logged_user(client, db_session)
    response = client.post(
        f"{API}/users/me/password",
        json={"current_password": "senha incorreta", "new_password": NEW_PASSWORD},
        headers=me.headers,
    )
    # 422 e não 401: o frontend não deve tratar como sessão expirada.
    assert response.status_code == 422


def test_only_platform_admin_creates_accounts(client: TestClient, db_session: Session) -> None:
    regular = logged_user(client, db_session)
    payload = {
        "email": "colaborador@tientrega-teste.com.br",
        "password": "senha longa ficticia",
        "full_name": "Colaborador Fictício",
    }
    assert client.post(f"{API}/users", json=payload, headers=regular.headers).status_code == 403

    admin = logged_user(client, db_session, is_platform_admin=True)
    response = client.post(f"{API}/users", json=payload, headers=admin.headers)
    assert response.status_code == 201
    login(client, "colaborador@tientrega-teste.com.br", "senha longa ficticia")


def test_platform_admin_deactivates_account(client: TestClient, db_session: Session) -> None:
    admin = logged_user(client, db_session, is_platform_admin=True)
    target = logged_user(client, db_session)

    response = client.patch(
        f"{API}/users/{target.user.id}/status", json={"is_active": False}, headers=admin.headers
    )
    assert response.status_code == 200
    assert client.get(f"{API}/users/me", headers=target.headers).status_code == 401

    own = client.patch(
        f"{API}/users/{admin.user.id}/status", json={"is_active": False}, headers=admin.headers
    )
    assert own.status_code == 422


def test_weak_password_is_rejected_on_account_creation(
    client: TestClient, db_session: Session
) -> None:
    admin = logged_user(client, db_session, is_platform_admin=True)
    response = client.post(
        f"{API}/users",
        json={
            "email": "fraca@tientrega-teste.com.br",
            "password": "fraca@tientrega-teste.com.br",
            "full_name": "Senha Fraca",
        },
        headers=admin.headers,
    )
    assert response.status_code == 422
