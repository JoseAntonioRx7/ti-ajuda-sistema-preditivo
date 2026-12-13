"""Endpoints de empresas e membros.

Toda rota com {company_id} passa pelo contexto de empresa (ver dependencies.py).
"""

import uuid

from fastapi import APIRouter, Response, status

from app.modules.authentication.dependencies import CurrentUser, DbSession
from app.modules.companies import repository, service
from app.modules.companies.dependencies import CompanyAccess, CompanyAdmin
from app.modules.companies.models import Company, MembershipRole
from app.modules.companies.schemas import (
    CompanyCreate,
    CompanyRead,
    CompanyUpdate,
    CompanyWithRole,
    MemberCreate,
    MemberRead,
    MemberRoleUpdate,
)

router = APIRouter(prefix="/companies", tags=["empresas"])


def _with_role(company: Company, role: MembershipRole) -> CompanyWithRole:
    base = CompanyRead.model_validate(company).model_dump()
    return CompanyWithRole(**base, my_role=role)


@router.post("", response_model=CompanyWithRole, status_code=status.HTTP_201_CREATED)
def create_company(payload: CompanyCreate, user: CurrentUser, db: DbSession) -> CompanyWithRole:
    company = service.create_company(db, payload, user)
    return _with_role(company, MembershipRole.OWNER)


@router.get("", response_model=list[CompanyWithRole])
def list_my_companies(user: CurrentUser, db: DbSession) -> list[CompanyWithRole]:
    return [
        _with_role(company, role)
        for company, role in repository.list_companies_for_user(db, user.id)
    ]


@router.get("/{company_id}", response_model=CompanyWithRole)
def read_company(ctx: CompanyAccess) -> CompanyWithRole:
    return _with_role(ctx.company, ctx.role)


@router.patch("/{company_id}", response_model=CompanyWithRole)
def update_company(payload: CompanyUpdate, ctx: CompanyAdmin, db: DbSession) -> CompanyWithRole:
    company = service.update_company(db, ctx, payload)
    return _with_role(company, ctx.role)


@router.get("/{company_id}/members", response_model=list[MemberRead])
def list_members(ctx: CompanyAccess, db: DbSession) -> list[MemberRead]:
    return [
        MemberRead.model_validate(m, from_attributes=True) for m in service.list_members(db, ctx)
    ]


@router.post(
    "/{company_id}/members", response_model=MemberRead, status_code=status.HTTP_201_CREATED
)
def add_member(payload: MemberCreate, ctx: CompanyAdmin, db: DbSession) -> MemberRead:
    member = service.add_member(db, ctx, payload.email, payload.role)
    return MemberRead.model_validate(member, from_attributes=True)


@router.patch("/{company_id}/members/{membership_id}", response_model=MemberRead)
def change_member_role(
    membership_id: uuid.UUID, payload: MemberRoleUpdate, ctx: CompanyAdmin, db: DbSession
) -> MemberRead:
    member = service.change_role(db, ctx, membership_id, payload.role)
    return MemberRead.model_validate(member, from_attributes=True)


@router.delete("/{company_id}/members/{membership_id}", status_code=status.HTTP_204_NO_CONTENT)
def remove_member(membership_id: uuid.UUID, ctx: CompanyAccess, db: DbSession) -> Response:
    """Admins removem membros; qualquer membro pode remover a si mesmo (sair da empresa)."""
    service.remove_member(db, ctx, membership_id)
    return Response(status_code=status.HTTP_204_NO_CONTENT)
