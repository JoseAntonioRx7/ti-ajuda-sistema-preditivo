"""Categorias de receita e despesa.

Hierarquia de no máximo dois níveis (categoria → subcategoria): suficiente para
relatórios de pequenos negócios e simples de exibir. Categoria em uso não é excluída,
é arquivada (`is_active = false`), para não apagar o significado do histórico.
"""

import uuid

from sqlalchemy.orm import Session

from app.core.exceptions import BusinessRuleError, ConflictError, NotFoundError
from app.modules.audit import service as audit
from app.modules.audit.models import AuditAction
from app.modules.companies.dependencies import CompanyContext
from app.modules.financial import repository
from app.modules.financial.common import flush_or_conflict, snapshot
from app.modules.financial.default_categories import templates_for
from app.modules.financial.models import CashFlowActivity, EntryKind, FinancialCategory
from app.modules.financial.schemas import CategoryCreate, CategoryUpdate

CATEGORY_NOT_FOUND = "Categoria não encontrada."
_NAME_TAKEN = "Já existe uma categoria deste tipo com este nome."
_FIELDS = ("name", "kind", "parent_id", "cost_behavior", "activity", "is_active")


def get(session: Session, ctx: CompanyContext, category_id: uuid.UUID) -> FinancialCategory:
    category = repository.get_category(session, ctx.company_id, category_id)
    if category is None:
        raise NotFoundError(CATEGORY_NOT_FOUND)
    return category


def usable_category(
    session: Session, ctx: CompanyContext, category_id: uuid.UUID, kind: EntryKind
) -> FinancialCategory:
    """Categoria referenciada no corpo: da empresa, ativa e do tipo certo."""
    category = repository.get_category(session, ctx.company_id, category_id)
    if category is None:
        raise BusinessRuleError(CATEGORY_NOT_FOUND)
    if category.kind is not kind:
        expected = "receita" if kind is EntryKind.INCOME else "despesa"
        raise BusinessRuleError(f"A categoria '{category.name}' não é de {expected}.")
    if not category.is_active:
        raise BusinessRuleError(f"A categoria '{category.name}' está arquivada.")
    return category


def _validate_parent(
    session: Session,
    ctx: CompanyContext,
    parent_id: uuid.UUID,
    kind: EntryKind,
    self_id: uuid.UUID | None = None,
) -> None:
    if parent_id == self_id:
        raise BusinessRuleError("Uma categoria não pode ser subcategoria de si mesma.")
    parent = repository.get_category(session, ctx.company_id, parent_id)
    if parent is None:
        raise BusinessRuleError("Categoria-mãe não encontrada.")
    if parent.kind is not kind:
        raise BusinessRuleError("A subcategoria deve ser do mesmo tipo da categoria-mãe.")
    if parent.parent_id is not None:
        raise BusinessRuleError("São permitidos apenas dois níveis: categoria e subcategoria.")


def _record(
    session: Session,
    ctx: CompanyContext,
    action: AuditAction,
    category: FinancialCategory,
    changes: dict[str, object],
) -> None:
    audit.record(
        session,
        action=action,
        entity_type="financial_category",
        entity_id=category.id,
        company_id=ctx.company_id,
        actor_user_id=ctx.user.id,
        changes=changes,
    )


def create(session: Session, ctx: CompanyContext, data: CategoryCreate) -> FinancialCategory:
    if data.parent_id is not None:
        _validate_parent(session, ctx, data.parent_id, data.kind)
    if (data.kind, data.name.lower()) in repository.category_names(session, ctx.company_id):
        raise ConflictError(_NAME_TAKEN)

    category = FinancialCategory(company_id=ctx.company_id, **data.model_dump())
    session.add(category)
    flush_or_conflict(session, _NAME_TAKEN)
    _record(session, ctx, AuditAction.CREATE, category, snapshot(category, _FIELDS))
    session.commit()
    return category


def update(
    session: Session, ctx: CompanyContext, category_id: uuid.UUID, data: CategoryUpdate
) -> FinancialCategory:
    category = get(session, ctx, category_id)
    updates = data.model_dump(exclude_unset=True)

    if updates.get("parent_id") is not None:
        _validate_parent(session, ctx, updates["parent_id"], category.kind, category.id)
    behavior = updates.get("cost_behavior", category.cost_behavior)
    activity = updates.get("activity", category.activity)
    if behavior is not None:
        if category.kind is not EntryKind.EXPENSE:
            raise BusinessRuleError("Custo fixo/variável só se aplica a despesas.")
        if activity is not CashFlowActivity.OPERATING:
            raise BusinessRuleError(
                "Custo fixo/variável só se aplica a despesas operacionais. "
                "Para mudar a natureza, envie também cost_behavior: null."
            )
    new_name: str | None = updates.get("name")
    if (
        new_name is not None
        and new_name.lower() != category.name.lower()
        and (category.kind, new_name.lower()) in repository.category_names(session, ctx.company_id)
    ):
        raise ConflictError(_NAME_TAKEN)

    before = snapshot(category, _FIELDS)
    for field, value in updates.items():
        setattr(category, field, value)
    flush_or_conflict(session, _NAME_TAKEN)
    changes = audit.diff(before, snapshot(category, _FIELDS))
    if changes:
        _record(session, ctx, AuditAction.UPDATE, category, changes)
        session.commit()
    return category


def delete(session: Session, ctx: CompanyContext, category_id: uuid.UUID) -> None:
    category = get(session, ctx, category_id)
    if repository.category_in_use(session, ctx.company_id, category.id):
        raise ConflictError(
            "Categoria em uso por lançamentos, contas ou subcategorias. "
            "Arquive-a em vez de excluir."
        )
    _record(session, ctx, AuditAction.DELETE, category, snapshot(category, _FIELDS))
    session.delete(category)
    session.commit()


def apply_defaults(session: Session, ctx: CompanyContext) -> list[FinancialCategory]:
    """Cria as categorias sugeridas para o segmento da empresa. Idempotente: nomes já
    existentes (de qualquer forma de maiúsculas) são mantidos como estão."""
    existing = repository.category_names(session, ctx.company_id)
    created: list[FinancialCategory] = []
    for template in templates_for(ctx.company.segment):
        if (template.kind, template.name.lower()) in existing:
            continue
        category = FinancialCategory(
            company_id=ctx.company_id,
            name=template.name,
            kind=template.kind,
            cost_behavior=template.cost_behavior,
            activity=template.activity,
        )
        session.add(category)
        created.append(category)
        existing.add((template.kind, template.name.lower()))

    if created:
        flush_or_conflict(session, _NAME_TAKEN)
        audit.record(
            session,
            action=AuditAction.CREATE,
            entity_type="financial_category",
            entity_id=None,
            company_id=ctx.company_id,
            actor_user_id=ctx.user.id,
            changes={"defaults_applied": [c.name for c in created]},
        )
        session.commit()
    return created
