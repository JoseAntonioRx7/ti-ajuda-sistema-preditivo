"""Regras de negócio de empresas e de seus membros."""

import uuid
from dataclasses import dataclass
from datetime import datetime

from sqlalchemy.orm import Session

from app.core.exceptions import (
    BusinessRuleError,
    ConflictError,
    NotFoundError,
    PermissionDeniedError,
)
from app.modules.audit import service as audit
from app.modules.audit.models import AuditAction
from app.modules.companies import repository
from app.modules.companies.dependencies import CompanyContext
from app.modules.companies.models import Company, CompanyMembership, MembershipRole
from app.modules.companies.permissions import can_assign, can_manage
from app.modules.companies.schemas import CompanyCreate, CompanyUpdate
from app.modules.users import service as users_service
from app.modules.users.models import User

_COMPANY_FIELDS = ("name", "legal_document", "segment", "business_size", "timezone")
_LAST_OWNER = "A empresa precisa ter ao menos um proprietário (owner)."


@dataclass(frozen=True)
class Member:
    membership_id: uuid.UUID
    user_id: uuid.UUID
    email: str
    full_name: str
    role: MembershipRole
    joined_at: datetime


def _snapshot(company: Company) -> dict[str, str | None]:
    """Valores serializáveis em JSON para a auditoria."""
    values = {field: getattr(company, field) for field in _COMPANY_FIELDS}
    return {key: None if value is None else str(value) for key, value in values.items()}


def create_company(session: Session, data: CompanyCreate, owner: User) -> Company:
    """Cria a empresa e torna o criador seu primeiro proprietário, na mesma transação."""
    company = Company(**data.model_dump())
    session.add(company)
    session.flush()
    session.add(
        CompanyMembership(user_id=owner.id, company_id=company.id, role=MembershipRole.OWNER)
    )
    audit.record(
        session,
        action=AuditAction.CREATE,
        entity_type="company",
        entity_id=company.id,
        company_id=company.id,
        actor_user_id=owner.id,
        changes=_snapshot(company),
    )
    session.commit()
    return company


def update_company(session: Session, ctx: CompanyContext, data: CompanyUpdate) -> Company:
    company = ctx.company
    updates = data.model_dump(exclude_unset=True)
    required = {"name", "segment", "business_size", "timezone"}
    if any(updates.get(field, "") is None for field in required):
        raise BusinessRuleError("Somente o documento (CPF/CNPJ) pode ser removido.")

    before = _snapshot(company)
    for field, value in updates.items():
        setattr(company, field, value)
    changes = audit.diff(before, _snapshot(company))
    if changes:
        audit.record(
            session,
            action=AuditAction.UPDATE,
            entity_type="company",
            entity_id=company.id,
            company_id=company.id,
            actor_user_id=ctx.user.id,
            changes=changes,
        )
        session.commit()
    return company


# --- Membros ---------------------------------------------------------------------------


def _to_member(session: Session, membership: CompanyMembership, user: User | None = None) -> Member:
    user = user or session.get(User, membership.user_id)
    assert user is not None  # FK garante a existência
    return Member(
        membership_id=membership.id,
        user_id=user.id,
        email=user.email,
        full_name=user.full_name,
        role=membership.role,
        joined_at=membership.created_at,
    )


def list_members(session: Session, ctx: CompanyContext) -> list[Member]:
    return [
        _to_member(session, membership, user)
        for membership, user in repository.list_members(session, ctx.company_id)
    ]


def add_member(session: Session, ctx: CompanyContext, email: str, role: MembershipRole) -> Member:
    if not can_assign(ctx.role, role):
        raise PermissionDeniedError("Seu papel não permite conceder este nível de acesso.")

    user = users_service.get_by_email(session, email)
    if user is None or not user.is_active:
        # Fase interna: só é possível vincular contas já criadas pela equipe TIentrega.
        raise NotFoundError("Nenhuma conta ativa encontrada com este e-mail.")
    if repository.membership_exists(session, ctx.company_id, user.id):
        raise ConflictError("Este usuário já participa da empresa.")

    membership = CompanyMembership(user_id=user.id, company_id=ctx.company_id, role=role)
    session.add(membership)
    session.flush()
    audit.record(
        session,
        action=AuditAction.CREATE,
        entity_type="company_membership",
        entity_id=membership.id,
        company_id=ctx.company_id,
        actor_user_id=ctx.user.id,
        changes={"user_id": str(user.id), "role": role.value},
    )
    session.commit()
    return _to_member(session, membership, user)


def _load_target(
    session: Session, ctx: CompanyContext, membership_id: uuid.UUID
) -> CompanyMembership:
    target = repository.get_membership(session, ctx.company_id, membership_id, for_update=True)
    if target is None:
        raise NotFoundError("Membro não encontrado.")
    return target


def _ensure_not_last_owner(
    session: Session, ctx: CompanyContext, target: CompanyMembership
) -> None:
    if (
        target.role is MembershipRole.OWNER
        and repository.count_owners(session, ctx.company_id) <= 1
    ):
        raise BusinessRuleError(_LAST_OWNER)


def change_role(
    session: Session, ctx: CompanyContext, membership_id: uuid.UUID, new_role: MembershipRole
) -> Member:
    target = _load_target(session, ctx, membership_id)
    if not can_manage(ctx.role, target.role) or not can_assign(ctx.role, new_role):
        raise PermissionDeniedError("Seu papel não permite alterar este membro para este nível.")
    if target.role is new_role:
        return _to_member(session, target)
    if new_role is not MembershipRole.OWNER:
        _ensure_not_last_owner(session, ctx, target)

    old_role = target.role
    target.role = new_role
    audit.record(
        session,
        action=AuditAction.UPDATE,
        entity_type="company_membership",
        entity_id=target.id,
        company_id=ctx.company_id,
        actor_user_id=ctx.user.id,
        changes={"role": {"de": old_role.value, "para": new_role.value}},
    )
    session.commit()
    return _to_member(session, target)


def remove_member(session: Session, ctx: CompanyContext, membership_id: uuid.UUID) -> None:
    target = _load_target(session, ctx, membership_id)
    leaving_by_choice = target.user_id == ctx.user.id
    if not leaving_by_choice and not can_manage(ctx.role, target.role):
        raise PermissionDeniedError("Seu papel não permite remover este membro.")
    _ensure_not_last_owner(session, ctx, target)

    audit.record(
        session,
        action=AuditAction.DELETE,
        entity_type="company_membership",
        entity_id=target.id,
        company_id=ctx.company_id,
        actor_user_id=ctx.user.id,
        changes={"user_id": str(target.user_id), "role": target.role.value},
    )
    session.delete(target)
    session.commit()
