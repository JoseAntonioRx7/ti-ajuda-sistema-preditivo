"""Isolamento entre empresas via API (segunda camada, após as FKs compostas do banco).

Cenário: a pessoa B, autenticada, tenta acessar a empresa da pessoa A.
Esperado: 404 idêntico ao de uma empresa inexistente (a API não confirma que a
empresa existe) e nenhum dado de A alterado.

Ao criar um endpoint novo em `/companies/{company_id}/...`, adicione-o em
`COMPANY_ENDPOINTS`.
"""

import uuid
from typing import Any

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.modules.audit.models import AuditAction, AuditLog
from tests.api import API, create_company, signed_up_user

COMPANY_ENDPOINTS: list[tuple[str, str, dict[str, Any] | None]] = [
    ("GET", "/companies/{company_id}", None),
    ("PATCH", "/companies/{company_id}", {"name": "Invadida"}),
]


@pytest.fixture
def scenario(client: TestClient) -> tuple[dict[str, Any], dict[str, str], dict[str, str]]:
    _, headers_a = signed_up_user(client)
    _, headers_b = signed_up_user(client)
    company_a = create_company(client, headers_a, name="Empresa Fictícia A")
    create_company(client, headers_b, name="Empresa Fictícia B")
    return company_a, headers_a, headers_b


@pytest.mark.parametrize(("method", "path", "body"), COMPANY_ENDPOINTS)
def test_other_company_is_indistinguishable_from_nonexistent(
    client: TestClient,
    scenario: tuple[dict[str, Any], dict[str, str], dict[str, str]],
    method: str,
    path: str,
    body: dict[str, Any] | None,
) -> None:
    company_a, _, headers_b = scenario

    def call(company_id: str) -> Any:
        url = API + path.format(company_id=company_id)
        return client.request(method, url, json=body, headers=headers_b)

    foreign = call(company_a["id"])
    nonexistent = call(str(uuid.uuid4()))

    assert foreign.status_code == nonexistent.status_code == 404
    assert foreign.json() == nonexistent.json() == {"detail": "Empresa não encontrada."}


def test_failed_attack_leaves_company_unchanged_and_unaudited(
    client: TestClient,
    db_session: Session,
    scenario: tuple[dict[str, Any], dict[str, str], dict[str, str]],
) -> None:
    company_a, headers_a, headers_b = scenario

    client.patch(f"{API}/companies/{company_a['id']}", json={"name": "X"}, headers=headers_b)

    current = client.get(f"{API}/companies/{company_a['id']}", headers=headers_a).json()
    assert current["name"] == "Empresa Fictícia A"
    updates = db_session.scalars(
        select(AuditLog).where(
            AuditLog.company_id == uuid.UUID(company_a["id"]),
            AuditLog.action == AuditAction.UPDATE,
        )
    ).all()
    assert updates == []


def test_listing_never_includes_other_companies(
    client: TestClient, scenario: tuple[dict[str, Any], dict[str, str], dict[str, str]]
) -> None:
    company_a, _, headers_b = scenario
    ids = {c["id"] for c in client.get(f"{API}/companies", headers=headers_b).json()}
    assert company_a["id"] not in ids
    assert len(ids) == 1


def test_every_company_route_is_covered_by_this_suite(client: TestClient) -> None:
    """Falha se surgir rota com {company_id} fora de COMPANY_ENDPOINTS."""
    from fastapi.routing import APIRoute

    declared = {(m, API + p) for m, p, _ in COMPANY_ENDPOINTS}
    app_routes = {
        (method, route.path)
        for route in client.app.routes  # type: ignore[attr-defined]
        if isinstance(route, APIRoute) and "{company_id}" in route.path
        for method in route.methods or ()
    }
    assert app_routes <= declared, f"Rotas sem teste de isolamento: {app_routes - declared}"
