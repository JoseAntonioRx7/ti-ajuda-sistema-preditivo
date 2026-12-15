"""Contexto de empresa: a peça central do isolamento na camada de aplicação.

Toda rota sob /companies/{company_id} deve depender de `get_company_context` (ou de
`require_role`). Ela confirma que o usuário autenticado participa da empresa; caso
contrário responde 404, sem revelar se a empresa existe.

Administradores da plataforma NÃO têm acesso implícito: dados financeiros de clientes
só são visíveis com vínculo explícito (princípio do menor privilégio / LGPD).
"""

import uuid
from collections.abc import Callable
from dataclasses import dataclass
from typing import Annotated

from fastapi import Depends

from app.core.exceptions import NotFoundError, PermissionDeniedError
from app.modules.authentication.dependencies import CurrentUser, DbSession
from app.modules.companies import repository
from app.modules.companies.models import Company, CompanyMembership, MembershipRole
from app.modules.companies.permissions import has_at_least
from app.modules.users.models import User

COMPANY_NOT_FOUND = "Empresa não encontrada."


@dataclass(frozen=True)
class CompanyContext:
    company: Company
    membership: CompanyMembership
    user: User

    @property
    def company_id(self) -> uuid.UUID:
        return self.company.id

    @property
    def role(self) -> MembershipRole:
        return self.membership.role


def get_company_context(company_id: uuid.UUID, user: CurrentUser, db: DbSession) -> CompanyContext:
    row = repository.get_membership_for_user(db, company_id, user.id)
    if row is None:
        raise NotFoundError(COMPANY_NOT_FOUND)
    membership, company = row
    return CompanyContext(company=company, membership=membership, user=user)


CompanyAccess = Annotated[CompanyContext, Depends(get_company_context)]


def require_role(minimum: MembershipRole) -> Callable[[CompanyContext], CompanyContext]:
    def dependency(ctx: CompanyAccess) -> CompanyContext:
        if not has_at_least(ctx.role, minimum):
            raise PermissionDeniedError("Seu papel nesta empresa não permite esta ação.")
        return ctx

    return dependency


CompanyAdmin = Annotated[CompanyContext, Depends(require_role(MembershipRole.ADMIN))]
CompanyMember = Annotated[CompanyContext, Depends(require_role(MembershipRole.MEMBER))]
