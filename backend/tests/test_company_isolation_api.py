"""Isolamento entre empresas via API.

As rotas são DESCOBERTAS automaticamente: toda rota com {company_id} registrada na
aplicação entra nesta suíte. Uma rota nova (ex.: lançamentos na Etapa 3) que esquecer
o contexto de empresa faz estes testes falharem sem precisar ser lembrada aqui.
"""

import re
import uuid

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.main import create_app
from app.modules.companies.models import Company, CompanyMembership, MembershipRole
from tests import factories
from tests.api import logged_user


def _company_routes() -> list[tuple[str, str]]:
    """Lidas do schema OpenAPI (API pública e estável do FastAPI para listar rotas)."""
    schema = create_app(get_settings()).openapi()
    routes = [
        (method.upper(), path)
        for path, operations in schema["paths"].items()
        if "{company_id}" in path
        for method in sorted(operations)
    ]
    assert routes, "Nenhuma rota de empresa encontrada"
    unfilled = [p for _, p in routes if re.search(r"\{(?![a-z_]+_id\})", p)]
    assert not unfilled, f"Parâmetro de caminho sem sufixo _id: {unfilled}"
    return routes


COMPANY_ROUTES = _company_routes()


def _fill(path: str, company_id: uuid.UUID, membership_id: uuid.UUID) -> str:
    """Preenche {company_id} e {membership_id}; qualquer outro id vira um UUID válido.

    Com ids válidos a requisição chega ao contexto de empresa, que é o que se testa.
    """
    path = path.replace("{company_id}", str(company_id))
    path = path.replace("{membership_id}", str(membership_id))
    return re.sub(r"\{[a-z_]+_id\}", lambda _: str(uuid.uuid4()), path)


@pytest.fixture
def victim(db_session: Session) -> tuple[Company, CompanyMembership]:
    company = factories.make_company(db_session, "Empresa Fictícia Vítima")
    owner = factories.make_user(db_session)
    membership = factories.add_member(db_session, company, owner, MembershipRole.OWNER)
    return company, membership


@pytest.mark.parametrize(("method", "path"), COMPANY_ROUTES)
def test_outsider_gets_404_on_every_company_route(
    app: FastAPI,
    client: TestClient,
    db_session: Session,
    victim: tuple[Company, CompanyMembership],
    method: str,
    path: str,
) -> None:
    company, membership = victim
    # O atacante é owner da PRÓPRIA empresa: tem o papel máximo, mas em outro lugar.
    attacker = logged_user(client, db_session)
    own_company = factories.make_company(db_session, "Empresa do Atacante")
    factories.add_member(db_session, own_company, attacker.user, MembershipRole.OWNER)

    response = client.request(
        method, _fill(path, company.id, membership.id), json={}, headers=attacker.headers
    )
    assert response.status_code == 404, f"{method} {path} -> {response.status_code}"
    assert "Vítima" not in response.text


@pytest.mark.parametrize(("method", "path"), COMPANY_ROUTES)
def test_anonymous_gets_401_on_every_company_route(
    client: TestClient,
    victim: tuple[Company, CompanyMembership],
    method: str,
    path: str,
) -> None:
    company, membership = victim
    response = client.request(method, _fill(path, company.id, membership.id), json={})
    assert response.status_code == 401


@pytest.mark.parametrize("method", ["PATCH", "DELETE"])
def test_membership_of_another_company_is_not_reachable_through_own_company(
    client: TestClient,
    db_session: Session,
    victim: tuple[Company, CompanyMembership],
    method: str,
) -> None:
    """Owner da empresa B usa o id de um vínculo da empresa A no caminho da SUA empresa."""
    _, victim_membership = victim
    attacker = logged_user(client, db_session)
    own_company = factories.make_company(db_session, "Empresa do Atacante")
    factories.add_member(db_session, own_company, attacker.user, MembershipRole.OWNER)

    url = f"/api/v1/companies/{own_company.id}/members/{victim_membership.id}"
    response = client.request(method, url, json={"role": "viewer"}, headers=attacker.headers)
    assert response.status_code == 404
    db_session.refresh(victim_membership)
    assert victim_membership.role is MembershipRole.OWNER


def test_nonexistent_company_and_foreign_company_are_indistinguishable(
    client: TestClient, db_session: Session, victim: tuple[Company, CompanyMembership]
) -> None:
    company, _ = victim
    attacker = logged_user(client, db_session)
    foreign = client.get(f"/api/v1/companies/{company.id}", headers=attacker.headers)
    missing = client.get(f"/api/v1/companies/{uuid.uuid4()}", headers=attacker.headers)
    assert foreign.status_code == missing.status_code == 404
    assert foreign.json() == missing.json()
