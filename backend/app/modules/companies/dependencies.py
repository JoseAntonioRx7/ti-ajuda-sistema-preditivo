"""Contexto de empresa: a camada de autorização multiempresa da aplicação.

Toda rota `/companies/{company_id}/...` deve depender de `get_company_context` (ou de
`require_role`). A dependência garante que o usuário autenticado participa da empresa
e expõe o papel dele.

Usuário sem vínculo recebe 404, não 403: a API não confirma a existência de empresas
de terceiros.
"""

import uuid
from collections.abc import Callable
from dataclasses import dataclass
from typing import Annotated

from fastapi import Depends
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.database import get_db
from app.core.errors import NotFoundError, PermissionDeniedError
from app.modules.authentication.dependencies import CurrentUser
from app.modules.companies.models import Company, CompanyMembership, MembershipRole
from app.modules.users.models import User

COMPANY_NOT_FOUND_MESSAGE = "Empresa não encontrada."


@dataclass(frozen=True, slots=True)
class CompanyContext:
    company: Company
    user: User
    role: MembershipRole


def get_company_context(
    company_id: uuid.UUID, user: CurrentUser, db: Annotated[Session, Depends(get_db)]
) -> CompanyContext:
    row = db.execute(
        select(Company, CompanyMembership.role)
        .join(CompanyMembership, CompanyMembership.company_id == Company.id)
        .where(Company.id == company_id, CompanyMembership.user_id == user.id)
    ).one_or_none()
    if row is None:
        raise NotFoundError(COMPANY_NOT_FOUND_MESSAGE)
    company, role = row
    return CompanyContext(company=company, user=user, role=role)


def require_role(minimum: MembershipRole) -> Callable[[CompanyContext], CompanyContext]:
    """Exige um papel mínimo na empresa (owner > admin > member > viewer)."""

    def dependency(
        context: Annotated[CompanyContext, Depends(get_company_context)],
    ) -> CompanyContext:
        if not context.role.includes(minimum):
            raise PermissionDeniedError()
        return context

    return dependency


AnyMember = Annotated[CompanyContext, Depends(get_company_context)]
AdminOrOwner = Annotated[CompanyContext, Depends(require_role(MembershipRole.ADMIN))]
