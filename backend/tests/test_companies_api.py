"""Empresas e gestão de membros via API."""

import uuid

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.modules.audit.models import AuditAction, AuditLog
from app.modules.companies.models import Company, MembershipRole
from tests import factories
from tests.api import API, LoggedUser, logged_user

COMPANY_PAYLOAD = {
    "name": "Padaria Fictícia",
    "legal_document": "12.abc.345/01de-35",
    "segment": "food_service",
    "business_size": "mei",
    "timezone": "America/Fortaleza",
}


def _create_company(client: TestClient, owner: LoggedUser) -> str:
    response = client.post(f"{API}/companies", json=COMPANY_PAYLOAD, headers=owner.headers)
    assert response.status_code == 201, response.text
    company_id: str = response.json()["id"]
    return company_id


def _member(client: TestClient, db: Session, company_id: str, role: MembershipRole) -> LoggedUser:
    """Cria um usuário logado já vinculado à empresa com o papel indicado."""
    logged = logged_user(client, db)
    company = db.get(Company, uuid.UUID(company_id))
    assert company is not None
    factories.add_member(db, company, logged.user, role)
    return logged


def test_create_company_makes_creator_owner_and_audits(
    client: TestClient, db_session: Session
) -> None:
    owner = logged_user(client, db_session)
    response = client.post(
        f"{API}/companies",
        json=COMPANY_PAYLOAD,
        headers={**owner.headers, "X-Request-ID": "req-empresa-0001"},
    )
    assert response.status_code == 201
    body = response.json()
    assert body["my_role"] == "owner"
    assert body["legal_document"] == "12ABC34501DE35"  # normalizado

    entry = db_session.scalar(
        select(AuditLog).where(
            AuditLog.entity_type == "company", AuditLog.action == AuditAction.CREATE
        )
    )
    assert entry is not None
    assert entry.actor_user_id == owner.user.id
    assert entry.request_id == "req-empresa-0001"


@pytest.mark.parametrize(
    ("field", "value"),
    [
        ("legal_document", "11.111.111/1111-11"),
        ("segment", "cassino"),
        ("timezone", "Marte/Base"),
        ("name", " "),
    ],
)
def test_invalid_company_data_is_rejected(
    client: TestClient, db_session: Session, field: str, value: str
) -> None:
    owner = logged_user(client, db_session)
    payload = {**COMPANY_PAYLOAD, field: value}
    assert client.post(f"{API}/companies", json=payload, headers=owner.headers).status_code == 422


def test_list_shows_only_my_companies(client: TestClient, db_session: Session) -> None:
    alice = logged_user(client, db_session)
    bob = logged_user(client, db_session)
    _create_company(client, alice)

    assert len(client.get(f"{API}/companies", headers=alice.headers).json()) == 1
    assert client.get(f"{API}/companies", headers=bob.headers).json() == []


def test_update_company_requires_admin(client: TestClient, db_session: Session) -> None:
    owner = logged_user(client, db_session)
    company_id = _create_company(client, owner)
    member = _member(client, db_session, company_id, MembershipRole.MEMBER)

    url = f"{API}/companies/{company_id}"
    assert client.patch(url, json={"name": "Novo"}, headers=member.headers).status_code == 403

    response = client.patch(url, json={"name": "Nova Padaria"}, headers=owner.headers)
    assert response.status_code == 200
    assert response.json()["name"] == "Nova Padaria"

    cleared = client.patch(url, json={"legal_document": None}, headers=owner.headers)
    assert cleared.json()["legal_document"] is None

    required = client.patch(url, json={"name": None}, headers=owner.headers)
    assert required.status_code == 422


def test_admin_adds_members_but_cannot_grant_admin_or_owner(
    client: TestClient, db_session: Session
) -> None:
    owner = logged_user(client, db_session)
    company_id = _create_company(client, owner)
    admin = _member(client, db_session, company_id, MembershipRole.ADMIN)
    newcomer = factories.make_user(db_session)
    url = f"{API}/companies/{company_id}/members"

    for role in ("admin", "owner"):
        response = client.post(
            url, json={"email": newcomer.email, "role": role}, headers=admin.headers
        )
        assert response.status_code == 403

    ok = client.post(url, json={"email": newcomer.email, "role": "member"}, headers=admin.headers)
    assert ok.status_code == 201
    assert ok.json()["role"] == "member"

    duplicate = client.post(
        url, json={"email": newcomer.email, "role": "viewer"}, headers=admin.headers
    )
    assert duplicate.status_code == 409

    unknown = client.post(
        url,
        json={"email": "naoexiste@tientrega-teste.com.br", "role": "viewer"},
        headers=admin.headers,
    )
    assert unknown.status_code == 404


def test_member_cannot_manage_members(client: TestClient, db_session: Session) -> None:
    owner = logged_user(client, db_session)
    company_id = _create_company(client, owner)
    member = _member(client, db_session, company_id, MembershipRole.MEMBER)
    other = factories.make_user(db_session)
    response = client.post(
        f"{API}/companies/{company_id}/members",
        json={"email": other.email, "role": "viewer"},
        headers=member.headers,
    )
    assert response.status_code == 403


def test_last_owner_cannot_be_demoted_or_removed(client: TestClient, db_session: Session) -> None:
    owner = logged_user(client, db_session)
    company_id = _create_company(client, owner)
    members = client.get(f"{API}/companies/{company_id}/members", headers=owner.headers).json()
    own_membership = members[0]["membership_id"]
    url = f"{API}/companies/{company_id}/members/{own_membership}"

    assert client.patch(url, json={"role": "admin"}, headers=owner.headers).status_code == 422
    assert client.delete(url, headers=owner.headers).status_code == 422

    # Com um segundo owner, a saída passa a ser permitida.
    second = _member(client, db_session, company_id, MembershipRole.OWNER)
    assert second.user.id
    assert client.delete(url, headers=owner.headers).status_code == 204


def test_admin_cannot_change_or_remove_another_admin(
    client: TestClient, db_session: Session
) -> None:
    owner = logged_user(client, db_session)
    company_id = _create_company(client, owner)
    admin_a = _member(client, db_session, company_id, MembershipRole.ADMIN)
    _member(client, db_session, company_id, MembershipRole.ADMIN)
    members = client.get(f"{API}/companies/{company_id}/members", headers=owner.headers).json()
    admin_b_id = next(
        m["membership_id"]
        for m in members
        if m["role"] == "admin" and m["user_id"] != str(admin_a.user.id)
    )
    url = f"{API}/companies/{company_id}/members/{admin_b_id}"

    assert client.patch(url, json={"role": "viewer"}, headers=admin_a.headers).status_code == 403
    assert client.delete(url, headers=admin_a.headers).status_code == 403
    # O owner pode.
    assert client.patch(url, json={"role": "viewer"}, headers=owner.headers).status_code == 200


def test_viewer_can_leave_company(client: TestClient, db_session: Session) -> None:
    owner = logged_user(client, db_session)
    company_id = _create_company(client, owner)
    viewer = _member(client, db_session, company_id, MembershipRole.VIEWER)
    members = client.get(f"{API}/companies/{company_id}/members", headers=viewer.headers).json()
    mine = next(m for m in members if m["user_id"] == str(viewer.user.id))

    url = f"{API}/companies/{company_id}/members/{mine['membership_id']}"
    assert client.delete(url, headers=viewer.headers).status_code == 204
    assert client.get(f"{API}/companies/{company_id}", headers=viewer.headers).status_code == 404


def test_platform_admin_has_no_implicit_access_to_companies(
    client: TestClient, db_session: Session
) -> None:
    owner = logged_user(client, db_session)
    company_id = _create_company(client, owner)
    platform_admin = logged_user(client, db_session, is_platform_admin=True)
    response = client.get(f"{API}/companies/{company_id}", headers=platform_admin.headers)
    assert response.status_code == 404
