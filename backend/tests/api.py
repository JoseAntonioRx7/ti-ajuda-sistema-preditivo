"""Auxiliares para testes de API (dados fictícios)."""

from dataclasses import dataclass

from fastapi.testclient import TestClient
from sqlalchemy.orm import Session

from app.modules.users.models import User
from tests import factories

API = "/api/v1"


@dataclass
class LoggedUser:
    user: User
    token: str

    @property
    def headers(self) -> dict[str, str]:
        return {"Authorization": f"Bearer {self.token}"}


def login(client: TestClient, email: str, password: str = factories.DEFAULT_PASSWORD) -> str:
    response = client.post(f"{API}/auth/login", json={"email": email, "password": password})
    assert response.status_code == 200, response.text
    token: str = response.json()["access_token"]
    return token


def logged_user(
    client: TestClient, db: Session, *, is_platform_admin: bool = False, email: str | None = None
) -> LoggedUser:
    user = factories.make_user(
        db, email, password=factories.DEFAULT_PASSWORD, is_platform_admin=is_platform_admin
    )
    return LoggedUser(user=user, token=login(client, user.email))
