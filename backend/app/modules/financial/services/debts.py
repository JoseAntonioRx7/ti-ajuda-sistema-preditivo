"""Dívidas.

- Com cronograma: as parcelas são contas a pagar (`debt_id`, `installment_number`),
  geradas na criação. O saldo devedor é a soma do que falta pagar nelas.
- Sem cronograma (cheque especial, rotativo): o saldo é o informado pelo usuário, sempre
  acompanhado da data da informação. O sistema não inventa saldo.

O status alterna automaticamente entre `active` e `settled` conforme as parcelas são
pagas ou estornadas. `renegotiated` e `cancelled` são decisões do usuário e não são
alterados pelo sistema.
"""

import uuid
from collections import defaultdict
from dataclasses import dataclass
from decimal import Decimal

from sqlalchemy.orm import Session

from app.core.exceptions import BusinessRuleError, ConflictError, NotFoundError
from app.modules.audit import service as audit
from app.modules.audit.models import AuditAction
from app.modules.companies.dependencies import CompanyContext
from app.modules.financial import repository
from app.modules.financial.common import add_months, company_today, snapshot
from app.modules.financial.models import (
    AccountPayable,
    Debt,
    DebtStatus,
    EntryKind,
    SettlementStatus,
)
from app.modules.financial.repository import ZERO
from app.modules.financial.schemas import DebtCreate, DebtUpdate, OutstandingSource
from app.modules.financial.services import categories

DEBT_NOT_FOUND = "Dívida não encontrada."
_FIELDS = (
    "creditor",
    "description",
    "kind",
    "principal_amount",
    "monthly_interest_rate",
    "contracted_on",
    "installments_count",
    "reported_balance",
    "reported_balance_on",
    "status",
)


@dataclass(frozen=True)
class DebtSummary:
    debt: Debt
    outstanding_amount: Decimal | None
    outstanding_source: OutstandingSource
    installments_open: int
    installments_settled: int


def _summaries(session: Session, ctx: CompanyContext, debts: list[Debt]) -> list[DebtSummary]:
    installments = repository.installments_of(session, ctx.company_id, [d.id for d in debts])
    settled = repository.settled_amounts(
        session, AccountPayable, ctx.company_id, [i.id for i in installments]
    )
    by_debt: dict[uuid.UUID, list[AccountPayable]] = defaultdict(list)
    for installment in installments:
        assert installment.debt_id is not None
        by_debt[installment.debt_id].append(installment)

    result = []
    for debt in debts:
        items = [i for i in by_debt[debt.id] if i.status is not SettlementStatus.CANCELLED]
        open_items = [i for i in items if i.status in repository.OPEN_STATUSES]
        outstanding: Decimal | None
        source: OutstandingSource
        if items:
            outstanding = sum((i.amount - settled.get(i.id, ZERO) for i in open_items), ZERO)
            source = "installments"
        elif debt.reported_balance is not None:
            outstanding, source = debt.reported_balance, "reported"
        else:
            outstanding, source = None, "unknown"
        result.append(
            DebtSummary(
                debt=debt,
                outstanding_amount=outstanding,
                outstanding_source=source,
                installments_open=len(open_items),
                installments_settled=len(items) - len(open_items),
            )
        )
    return result


def get(session: Session, ctx: CompanyContext, debt_id: uuid.UUID) -> Debt:
    debt = repository.get_debt(session, ctx.company_id, debt_id)
    if debt is None:
        raise NotFoundError(DEBT_NOT_FOUND)
    return debt


def get_summary(session: Session, ctx: CompanyContext, debt_id: uuid.UUID) -> DebtSummary:
    return _summaries(session, ctx, [get(session, ctx, debt_id)])[0]


def list_summaries(session: Session, ctx: CompanyContext) -> list[DebtSummary]:
    return _summaries(session, ctx, list(repository.list_debts(session, ctx.company_id)))


def _record(
    session: Session,
    ctx: CompanyContext,
    action: AuditAction,
    debt: Debt,
    changes: dict[str, object],
) -> None:
    audit.record(
        session,
        action=action,
        entity_type="debt",
        entity_id=debt.id,
        company_id=ctx.company_id,
        actor_user_id=ctx.user.id,
        changes=changes,
    )


def create(session: Session, ctx: CompanyContext, data: DebtCreate) -> DebtSummary:
    schedule = data.schedule
    if schedule is not None and schedule.category_id is not None:
        categories.usable_category(session, ctx, schedule.category_id, kind=EntryKind.EXPENSE)

    fields = data.model_dump(exclude={"schedule"})
    if fields["reported_balance"] is not None and fields["reported_balance_on"] is None:
        fields["reported_balance_on"] = company_today(ctx.company)
    debt = Debt(company_id=ctx.company_id, **fields)
    session.add(debt)
    session.flush()

    changes = snapshot(debt, _FIELDS)
    if schedule is not None:
        assert data.installments_count is not None  # garantido pelo schema
        total = data.installments_count
        for number in range(1, total + 1):
            session.add(
                AccountPayable(
                    company_id=ctx.company_id,
                    debt_id=debt.id,
                    installment_number=number,
                    description=f"{debt.creditor} — parcela {number}/{total}",
                    counterparty=debt.creditor,
                    amount=schedule.installment_amount,
                    issued_on=debt.contracted_on,
                    due_on=add_months(schedule.first_due_on, number - 1),
                    category_id=schedule.category_id,
                )
            )
        changes["schedule"] = {
            "installment_amount": str(schedule.installment_amount),
            "first_due_on": schedule.first_due_on.isoformat(),
        }
    _record(session, ctx, AuditAction.CREATE, debt, changes)
    session.commit()
    return get_summary(session, ctx, debt.id)


def update(
    session: Session, ctx: CompanyContext, debt_id: uuid.UUID, data: DebtUpdate
) -> DebtSummary:
    debt = get(session, ctx, debt_id)
    updates = data.model_dump(exclude_unset=True)
    if "reported_balance" in updates:
        if updates["reported_balance"] is None:
            updates["reported_balance_on"] = None
        elif updates.get("reported_balance_on") is None:
            updates["reported_balance_on"] = company_today(ctx.company)
    elif updates.get("reported_balance_on") is not None and debt.reported_balance is None:
        raise BusinessRuleError("Informe o saldo junto com a data do saldo.")

    before = snapshot(debt, _FIELDS)
    for field, value in updates.items():
        setattr(debt, field, value)
    changes = audit.diff(before, snapshot(debt, _FIELDS))
    if changes:
        _record(session, ctx, AuditAction.UPDATE, debt, changes)
        session.commit()
    return get_summary(session, ctx, debt.id)


def delete(session: Session, ctx: CompanyContext, debt_id: uuid.UUID) -> None:
    debt = get(session, ctx, debt_id)
    installments = repository.installments_of(session, ctx.company_id, [debt.id])
    if repository.settled_amounts(
        session, AccountPayable, ctx.company_id, [i.id for i in installments]
    ):
        raise ConflictError(
            "A dívida tem parcelas pagas. Para encerrá-la, altere o status para 'cancelled'."
        )
    _record(
        session,
        ctx,
        AuditAction.DELETE,
        debt,
        {**snapshot(debt, _FIELDS), "installments_removed": len(installments)},
    )
    for installment in installments:
        session.delete(installment)
    session.flush()
    session.delete(debt)
    session.commit()


def sync_status(session: Session, ctx: CompanyContext, debt_id: uuid.UUID) -> None:
    """Chamado após pagamento/estorno de parcela. Não faz commit (roda dentro da
    transação de quem chamou)."""
    debt = repository.get_debt(session, ctx.company_id, debt_id, for_update=True)
    if debt is None or debt.status not in (DebtStatus.ACTIVE, DebtStatus.SETTLED):
        return
    installments = [
        i
        for i in repository.installments_of(session, ctx.company_id, [debt_id])
        if i.status is not SettlementStatus.CANCELLED
    ]
    if not installments:
        return
    all_paid = all(i.status is SettlementStatus.SETTLED for i in installments)
    new_status = DebtStatus.SETTLED if all_paid else DebtStatus.ACTIVE
    if new_status is not debt.status:
        _record(
            session,
            ctx,
            AuditAction.UPDATE,
            debt,
            {"status": {"de": debt.status.value, "para": new_status.value}, "automatic": True},
        )
        debt.status = new_status
