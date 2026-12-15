"""Regras de negócio de empresas."""

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.modules.audit.models import AuditAction
from app.modules.audit.service import diff, record_event, to_json_value
from app.modules.companies.dependencies import CompanyContext
from app.modules.companies.models import Company, CompanyMembership, MembershipRole
from app.modules.companies.schemas import CompanyCreate, CompanyRead, CompanyUpdate
from app.modules.users.models import User

_AUDITED_FIELDS = ("name", "legal_document", "segment", "business_size", "timezone")


def _read(company: Company, role: MembershipRole) -> CompanyRead:
    return CompanyRead.model_validate({**_snapshot(company), **_meta(company), "role": role})


def _snapshot(company: Company) -> dict[str, object]:
    return {field: getattr(company, field) for field in _AUDITED_FIELDS}


def _meta(company: Company) -> dict[str, object]:
    return {"id": company.id, "created_at": company.created_at, "updated_at": company.updated_at}


def create_company(db: Session, user: User, data: CompanyCreate) -> CompanyRead:
    """Cria a empresa e torna o criador seu proprietário, na mesma transação."""
    company = Company(**data.model_dump())
    db.add(company)
    db.flush()
    db.add(CompanyMembership(user_id=user.id, company_id=company.id, role=MembershipRole.OWNER))
    record_event(
        db,
        action=AuditAction.CREATE,
        entity_type="company",
        entity_id=company.id,
        actor_user_id=user.id,
        company_id=company.id,
        changes={k: to_json_value(v) for k, v in _snapshot(company).items()},
    )
    db.commit()
    db.refresh(company)
    return _read(company, MembershipRole.OWNER)


def list_user_companies(db: Session, user: User) -> list[CompanyRead]:
    rows = db.execute(
        select(Company, CompanyMembership.role)
        .join(CompanyMembership, CompanyMembership.company_id == Company.id)
        .where(CompanyMembership.user_id == user.id)
        .order_by(Company.name, Company.id)
    ).all()
    return [_read(company, role) for company, role in rows]


def get_company(context: CompanyContext) -> CompanyRead:
    return _read(context.company, context.role)


def update_company(db: Session, context: CompanyContext, data: CompanyUpdate) -> CompanyRead:
    company = context.company
    before = _snapshot(company)
    for field, value in data.model_dump(exclude_unset=True).items():
        setattr(company, field, value)

    changes = diff(before, _snapshot(company))
    if changes:
        record_event(
            db,
            action=AuditAction.UPDATE,
            entity_type="company",
            entity_id=company.id,
            actor_user_id=context.user.id,
            company_id=company.id,
            changes=changes,
        )
        db.commit()
        db.refresh(company)
    return _read(company, context.role)
