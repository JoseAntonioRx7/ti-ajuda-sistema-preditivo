"""CRUD de empresas, papéis e auditoria."""

import uuid
from typing import Any

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.modules.audit.models import AuditAction, AuditLog
from app.modules.companies.models import CompanyMembership, MembershipRole
from tests.api import API, create_company, signed_up_user


def _events(db: Session, company_id: str, action: AuditAction) -> list[AuditLog]:
    return list(
        db.scalars(
            select(AuditLog).where(
                AuditLog.company_id == uuid.UUID(company_id), AuditLog.action == action
            )
        )
    )


def test_creator_becomes_owner_and_creation_is_audited(
    client: TestClient, db_session: Session
) -> None:
    _, headers = signed_up_user(client)
    company = create_company(client, headers, legal_document="12.abc.345/01de-35")

    assert company["role"] == "owner"
    assert company["legal_document"] == "12ABC34501DE35"
    assert company["timezone"] == "America/Sao_Paulo"

    [event] = _events(db_session, company["id"], AuditAction.CREATE)
    assert event.changes is not None
    assert event.changes["legal_document"] == "12ABC34501DE35"


@pytest.mark.parametrize(
    ("field", "value"),
    [
        ("legal_document", "11.222.333/0001-82"),
        ("timezone", "America/Atlantida"),
        ("segment", "astronautica"),
        ("name", "   "),
    ],
)
def test_invalid_company_data_is_rejected(client: TestClient, field: str, value: str) -> None:
    _, headers = signed_up_user(client)
    payload = {"name": "Empresa", "segment": "retail", "business_size": "mei", field: value}
    response = client.post(f"{API}/companies", json=payload, headers=headers)
    assert response.status_code == 422
    assert response.json()["detail"][0]["loc"] == ["body", field]


def test_companies_require_authentication(client: TestClient) -> None:
    assert client.get(f"{API}/companies").status_code == 401
    assert client.post(f"{API}/companies", json={}).status_code == 401


def test_list_returns_only_my_companies_with_my_role(client: TestClient) -> None:
    _, headers = signed_up_user(client)
    _, other_headers = signed_up_user(client)
    mine = [create_company(client, headers, name=n) for n in ("B Fictícia", "A Fictícia")]
    create_company(client, other_headers, name="De outra pessoa")

    response = client.get(f"{API}/companies", headers=headers)

    assert response.status_code == 200
    body = response.json()
    assert [c["name"] for c in body] == ["A Fictícia", "B Fictícia"]
    assert {c["id"] for c in body} == {c["id"] for c in mine}
    assert all(c["role"] == "owner" for c in body)


def test_owner_updates_company_and_only_changed_fields_are_audited(
    client: TestClient, db_session: Session
) -> None:
    _, headers = signed_up_user(client)
    company = create_company(client, headers)

    response = client.patch(
        f"{API}/companies/{company['id']}",
        json={"name": "Padaria Nova", "segment": "food_service"},  # segment não muda
        headers=headers,
    )

    assert response.status_code == 200
    assert response.json()["name"] == "Padaria Nova"
    [event] = _events(db_session, company["id"], AuditAction.UPDATE)
    assert event.changes == {"name": {"from": "Padaria Fictícia", "to": "Padaria Nova"}}


def test_update_without_changes_is_not_audited(client: TestClient, db_session: Session) -> None:
    _, headers = signed_up_user(client)
    company = create_company(client, headers)

    client.patch(f"{API}/companies/{company['id']}", json={}, headers=headers)

    assert _events(db_session, company["id"], AuditAction.UPDATE) == []


def test_legal_document_can_be_cleared_but_name_cannot_be_null(client: TestClient) -> None:
    _, headers = signed_up_user(client)
    company = create_company(client, headers, legal_document="11222333000181")
    url = f"{API}/companies/{company['id']}"

    cleared = client.patch(url, json={"legal_document": None}, headers=headers)
    assert cleared.status_code == 200
    assert cleared.json()["legal_document"] is None

    assert client.patch(url, json={"name": None}, headers=headers).status_code == 422


# --- Papéis ---------------------------------------------------------------------------


def _join_as(
    client: TestClient, db: Session, company: dict[str, Any], role: MembershipRole
) -> dict[str, str]:
    """Cria um usuário e o vincula à empresa com o papel informado."""
    _, headers = signed_up_user(client)
    me = client.get(f"{API}/users/me", headers=headers).json()
    db.add(
        CompanyMembership(
            user_id=uuid.UUID(me["id"]), company_id=uuid.UUID(company["id"]), role=role
        )
    )
    db.flush()
    return headers


@pytest.mark.parametrize(
    ("role", "can_update"),
    [
        (MembershipRole.VIEWER, False),
        (MembershipRole.MEMBER, False),
        (MembershipRole.ADMIN, True),
        (MembershipRole.OWNER, True),
    ],
)
def test_role_permissions_on_company(
    client: TestClient, db_session: Session, role: MembershipRole, can_update: bool
) -> None:
    _, owner_headers = signed_up_user(client)
    company = create_company(client, owner_headers)
    headers = _join_as(client, db_session, company, role)
    url = f"{API}/companies/{company['id']}"

    read = client.get(url, headers=headers)
    assert read.status_code == 200
    assert read.json()["role"] == role.value

    update = client.patch(url, json={"name": "Novo nome"}, headers=headers)
    assert update.status_code == (200 if can_update else 403)


def test_role_hierarchy() -> None:
    assert MembershipRole.OWNER.includes(MembershipRole.ADMIN)
    assert MembershipRole.ADMIN.includes(MembershipRole.ADMIN)
    assert not MembershipRole.MEMBER.includes(MembershipRole.ADMIN)
    assert not MembershipRole.VIEWER.includes(MembershipRole.MEMBER)
