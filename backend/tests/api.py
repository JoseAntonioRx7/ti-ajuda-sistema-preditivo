"""Atalhos para testes via API. Todos os dados são FICTÍCIOS."""

import uuid
from typing import Any

from fastapi.testclient import TestClient
from httpx2 import Response

API = "/api/v1"
PASSWORD = "senha-ficticia-123"


def new_email() -> str:
    # example.com é reservado para documentação (RFC 2606).
    return f"pessoa.{uuid.uuid4().hex[:10]}@example.com"


def register(client: TestClient, email: str | None = None, password: str = PASSWORD) -> Response:
    return client.post(
        f"{API}/auth/register",
        json={"email": email or new_email(), "password": password, "full_name": "Pessoa Fictícia"},
    )


def login(client: TestClient, email: str, password: str = PASSWORD) -> Response:
    return client.post(f"{API}/auth/login", json={"email": email, "password": password})


def bearer(token: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {token}"}


def signed_up_user(client: TestClient) -> tuple[str, dict[str, str]]:
    """Cadastra e autentica um usuário novo. Devolve (e-mail, cabeçalhos de autorização)."""
    email = new_email()
    assert register(client, email).status_code == 201
    response = login(client, email)
    assert response.status_code == 200
    return email, bearer(response.json()["access_token"])


def create_company(client: TestClient, headers: dict[str, str], **overrides: Any) -> dict[str, Any]:
    payload = {
        "name": "Padaria Fictícia",
        "segment": "food_service",
        "business_size": "mei",
    } | overrides
    response = client.post(f"{API}/companies", json=payload, headers=headers)
    assert response.status_code == 201, response.text
    body: dict[str, Any] = response.json()
    return body


def use_refresh_cookie(client: TestClient, value: str) -> None:
    """Substitui o cookie de refresh do cliente (simula um token antigo/roubado)."""
    from app.modules.authentication.router import REFRESH_COOKIE_NAME

    client.cookies.clear()
    # O TestClient registra os cookies de "testserver" sob o domínio "testserver.local".
    client.cookies.set(REFRESH_COOKIE_NAME, value, domain="testserver.local", path=f"{API}/auth")
