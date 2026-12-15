"""Consultas do módulo de empresas.

Regra do projeto: toda consulta a dados de uma empresa recebe `company_id` como
parâmetro obrigatório. Não há função que busque um vínculo ou recurso só pelo id.
"""

import uuid
from collections.abc import Sequence

from sqlalchemy import Row, func, select
from sqlalchemy.orm import Session

from app.modules.companies.models import Company, CompanyMembership, MembershipRole
from app.modules.users.models import User


def get_membership_for_user(
    session: Session, company_id: uuid.UUID, user_id: uuid.UUID
) -> Row[CompanyMembership, Company] | None:
    stmt = (
        select(CompanyMembership, Company)
        .join(Company, Company.id == CompanyMembership.company_id)
        .where(CompanyMembership.company_id == company_id, CompanyMembership.user_id == user_id)
    )
    return session.execute(stmt).one_or_none()


def get_membership(
    session: Session, company_id: uuid.UUID, membership_id: uuid.UUID, *, for_update: bool = False
) -> CompanyMembership | None:
    stmt = select(CompanyMembership).where(
        CompanyMembership.company_id == company_id, CompanyMembership.id == membership_id
    )
    if for_update:
        stmt = stmt.with_for_update()
    return session.scalar(stmt)


def membership_exists(session: Session, company_id: uuid.UUID, user_id: uuid.UUID) -> bool:
    stmt = select(CompanyMembership.id).where(
        CompanyMembership.company_id == company_id, CompanyMembership.user_id == user_id
    )
    return session.scalar(stmt) is not None


def list_members(session: Session, company_id: uuid.UUID) -> Sequence[Row[CompanyMembership, User]]:
    stmt = (
        select(CompanyMembership, User)
        .join(User, User.id == CompanyMembership.user_id)
        .where(CompanyMembership.company_id == company_id)
        .order_by(CompanyMembership.created_at)
    )
    return session.execute(stmt).all()


def count_owners(session: Session, company_id: uuid.UUID) -> int:
    """Conta proprietários com bloqueio das linhas, evitando que duas remoções
    simultâneas deixem a empresa sem nenhum proprietário."""
    owners = session.scalars(
        select(CompanyMembership.id)
        .where(
            CompanyMembership.company_id == company_id,
            CompanyMembership.role == MembershipRole.OWNER,
        )
        .with_for_update()
    ).all()
    return len(owners)


def list_companies_for_user(
    session: Session, user_id: uuid.UUID
) -> Sequence[Row[Company, MembershipRole]]:
    stmt = (
        select(Company, CompanyMembership.role)
        .join(CompanyMembership, CompanyMembership.company_id == Company.id)
        .where(CompanyMembership.user_id == user_id)
        .order_by(func.lower(Company.name))
    )
    return session.execute(stmt).all()
