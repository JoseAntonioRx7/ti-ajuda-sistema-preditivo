"""Contas a pagar e a receber ("títulos").

As duas têm as mesmas regras e diferem só no sentido do dinheiro; um `TitleSpec`
descreve essa diferença e o mesmo código atende às duas.

Regras centrais:
- Título não é saldo: é expectativa. Dinheiro só "existe" quando a liquidação gera o
  lançamento vinculado (regime de caixa).
- Valor pago = soma dos lançamentos vinculados (fonte única de verdade). O `status`
  é recalculado na mesma transação de cada liquidação ou estorno.
- Liquidação parcial é permitida; ultrapassar o valor do título, não.
- "Vencido" é derivado (vencimento < hoje no fuso da empresa e ainda em aberto).
"""

import uuid
from dataclasses import dataclass
from datetime import date
from decimal import Decimal

from sqlalchemy.orm import Session

from app.core.exceptions import BusinessRuleError, ConflictError, NotFoundError
from app.modules.audit import service as audit
from app.modules.audit.models import AuditAction
from app.modules.companies.dependencies import CompanyContext
from app.modules.financial import repository
from app.modules.financial.common import company_today, ensure_not_in_future, snapshot
from app.modules.financial.models import (
    AccountPayable,
    AccountReceivable,
    EntryKind,
    FinancialTransaction,
    SettlementStatus,
)
from app.modules.financial.repository import OPEN_STATUSES, ZERO, Title, TitleFilters, TitleModel
from app.modules.financial.schemas import SettlementCreate, TitleCreate, TitleUpdate
from app.modules.financial.services import accounts, categories, debts


@dataclass(frozen=True)
class TitleSpec:
    model: TitleModel
    kind: EntryKind
    entity_type: str
    not_found: str
    settle_verb: str  # usado na descrição padrão do lançamento

    def link(self, title_id: uuid.UUID) -> dict[str, uuid.UUID]:
        key = "payable_id" if self.model is AccountPayable else "receivable_id"
        return {key: title_id}


PAYABLE = TitleSpec(
    model=AccountPayable,
    kind=EntryKind.EXPENSE,
    entity_type="account_payable",
    not_found="Conta a pagar não encontrada.",
    settle_verb="Pagamento",
)
RECEIVABLE = TitleSpec(
    model=AccountReceivable,
    kind=EntryKind.INCOME,
    entity_type="account_receivable",
    not_found="Conta a receber não encontrada.",
    settle_verb="Recebimento",
)

_FIELDS = (
    "description",
    "counterparty",
    "amount",
    "issued_on",
    "due_on",
    "category_id",
    "notes",
    "status",
)


@dataclass(frozen=True)
class TitleView:
    title: Title
    settled_amount: Decimal
    today: date

    @property
    def outstanding_amount(self) -> Decimal:
        if self.title.status is SettlementStatus.CANCELLED:
            return ZERO
        return max(self.title.amount - self.settled_amount, ZERO)

    @property
    def is_overdue(self) -> bool:
        return self.title.status in OPEN_STATUSES and self.title.due_on < self.today


def _status_for(amount: Decimal, settled: Decimal) -> SettlementStatus:
    if settled <= ZERO:
        return SettlementStatus.OPEN
    return SettlementStatus.SETTLED if settled >= amount else SettlementStatus.PARTIALLY_SETTLED


def _record(
    session: Session,
    ctx: CompanyContext,
    spec: TitleSpec,
    action: AuditAction,
    title_id: uuid.UUID,
    changes: dict[str, object],
) -> None:
    audit.record(
        session,
        action=action,
        entity_type=spec.entity_type,
        entity_id=title_id,
        company_id=ctx.company_id,
        actor_user_id=ctx.user.id,
        changes=changes,
    )


def _settled(
    session: Session, ctx: CompanyContext, spec: TitleSpec, title_id: uuid.UUID
) -> Decimal:
    return repository.settled_amounts(session, spec.model, ctx.company_id, [title_id]).get(
        title_id, ZERO
    )


def _load(
    session: Session,
    ctx: CompanyContext,
    spec: TitleSpec,
    title_id: uuid.UUID,
    *,
    for_update: bool = False,
) -> Title:
    title = repository.get_title(
        session, spec.model, ctx.company_id, title_id, for_update=for_update
    )
    if title is None:
        raise NotFoundError(spec.not_found)
    return title


def view(session: Session, ctx: CompanyContext, spec: TitleSpec, title_id: uuid.UUID) -> TitleView:
    title = _load(session, ctx, spec, title_id)
    return TitleView(title, _settled(session, ctx, spec, title.id), company_today(ctx.company))


def settlements(
    session: Session, ctx: CompanyContext, spec: TitleSpec, title_id: uuid.UUID
) -> list[FinancialTransaction]:
    return list(repository.settlements_of(session, spec.model, ctx.company_id, title_id))


def list_views(
    session: Session,
    ctx: CompanyContext,
    spec: TitleSpec,
    filters: TitleFilters,
    limit: int,
    offset: int,
) -> tuple[list[TitleView], int]:
    today = company_today(ctx.company)
    titles, total = repository.list_titles(
        session, spec.model, ctx.company_id, filters, today, limit, offset
    )
    settled = repository.settled_amounts(
        session, spec.model, ctx.company_id, [t.id for t in titles]
    )
    return [TitleView(t, settled.get(t.id, ZERO), today) for t in titles], total


def create(session: Session, ctx: CompanyContext, spec: TitleSpec, data: TitleCreate) -> TitleView:
    if data.category_id is not None:
        categories.usable_category(session, ctx, data.category_id, spec.kind)
    title = spec.model(company_id=ctx.company_id, **data.model_dump())
    session.add(title)
    session.flush()
    _record(session, ctx, spec, AuditAction.CREATE, title.id, snapshot(title, _FIELDS))
    session.commit()
    return TitleView(title, ZERO, company_today(ctx.company))


def update(
    session: Session, ctx: CompanyContext, spec: TitleSpec, title_id: uuid.UUID, data: TitleUpdate
) -> TitleView:
    title = _load(session, ctx, spec, title_id, for_update=True)
    if title.status is SettlementStatus.CANCELLED:
        raise BusinessRuleError("Título cancelado não pode ser alterado.")
    updates = data.model_dump(exclude_unset=True)

    if updates.get("category_id") is not None and updates["category_id"] != title.category_id:
        categories.usable_category(session, ctx, updates["category_id"], spec.kind)
    issued_on = updates.get("issued_on", title.issued_on)
    if issued_on is not None and updates.get("due_on", title.due_on) < issued_on:
        raise BusinessRuleError("O vencimento não pode ser anterior à emissão.")

    settled = _settled(session, ctx, spec, title.id)
    if "amount" in updates and updates["amount"] < settled:
        raise BusinessRuleError(
            f"O valor não pode ser menor que o já liquidado (R$ {settled:.2f})."
        )

    before = snapshot(title, _FIELDS)
    for field, value in updates.items():
        setattr(title, field, value)
    title.status = _status_for(title.amount, settled)
    changes = audit.diff(before, snapshot(title, _FIELDS))
    if changes:
        _record(session, ctx, spec, AuditAction.UPDATE, title.id, changes)
        _after_status_change(session, ctx, title)
        session.commit()
    return TitleView(title, settled, company_today(ctx.company))


def delete(session: Session, ctx: CompanyContext, spec: TitleSpec, title_id: uuid.UUID) -> None:
    title = _load(session, ctx, spec, title_id, for_update=True)
    if _settled(session, ctx, spec, title.id) > ZERO:
        raise ConflictError(
            "O título tem pagamentos/recebimentos. Estorne-os antes ou cancele o restante."
        )
    _record(session, ctx, spec, AuditAction.DELETE, title.id, snapshot(title, _FIELDS))
    debt_id = getattr(title, "debt_id", None)
    session.delete(title)
    session.flush()
    if debt_id is not None:
        debts.sync_status(session, ctx, debt_id)
    session.commit()


def cancel(
    session: Session, ctx: CompanyContext, spec: TitleSpec, title_id: uuid.UUID
) -> TitleView:
    """Cancela o que falta. Se já houve liquidação parcial, o valor do título passa a ser
    o já liquidado e ele fica quitado (o histórico de pagamentos é preservado)."""
    title = _load(session, ctx, spec, title_id, for_update=True)
    if title.status not in OPEN_STATUSES:
        raise BusinessRuleError("Só títulos em aberto podem ser cancelados.")
    settled = _settled(session, ctx, spec, title.id)
    before = snapshot(title, _FIELDS)
    if settled > ZERO:
        title.amount = settled
        title.status = SettlementStatus.SETTLED
    else:
        title.status = SettlementStatus.CANCELLED
    _record(
        session,
        ctx,
        spec,
        AuditAction.UPDATE,
        title.id,
        audit.diff(before, snapshot(title, _FIELDS)),
    )
    _after_status_change(session, ctx, title)
    session.commit()
    return TitleView(title, settled, company_today(ctx.company))


def settle(
    session: Session,
    ctx: CompanyContext,
    spec: TitleSpec,
    title_id: uuid.UUID,
    data: SettlementCreate,
) -> tuple[TitleView, FinancialTransaction]:
    title = _load(session, ctx, spec, title_id, for_update=True)
    if title.status not in OPEN_STATUSES:
        raise BusinessRuleError("Este título não está em aberto.")

    account = accounts.usable_account(session, ctx, data.cash_account_id)
    occurred_on = data.occurred_on or company_today(ctx.company)
    ensure_not_in_future(ctx.company, occurred_on, "A data do pagamento")
    if occurred_on < account.opening_balance_on:
        raise BusinessRuleError(f"A data é anterior ao saldo inicial da conta '{account.name}'.")

    settled = _settled(session, ctx, spec, title.id)
    outstanding = title.amount - settled
    amount = data.amount if data.amount is not None else outstanding
    if amount > outstanding:
        raise BusinessRuleError(f"O valor ultrapassa o que falta liquidar (R$ {outstanding:.2f}).")

    transaction = FinancialTransaction(
        company_id=ctx.company_id,
        cash_account_id=account.id,
        category_id=title.category_id,
        kind=spec.kind,
        amount=amount,
        occurred_on=occurred_on,
        description=data.description or f"{spec.settle_verb}: {title.description}",
        created_by_user_id=ctx.user.id,
        **spec.link(title.id),
    )
    session.add(transaction)
    session.flush()

    settled += amount
    title.status = _status_for(title.amount, settled)
    _record(
        session,
        ctx,
        spec,
        AuditAction.SETTLE,
        title.id,
        {
            "transaction_id": str(transaction.id),
            "amount": str(amount),
            "occurred_on": occurred_on.isoformat(),
            "status": title.status.value,
        },
    )
    _after_status_change(session, ctx, title)
    session.commit()
    return TitleView(title, settled, company_today(ctx.company)), transaction


def reverse_settlement(
    session: Session, ctx: CompanyContext, transaction: FinancialTransaction
) -> None:
    """Estorno: remove o lançamento de liquidação e recalcula o título. Sem commit."""
    spec = PAYABLE if transaction.payable_id is not None else RECEIVABLE
    title_id = transaction.payable_id or transaction.receivable_id
    assert title_id is not None
    title = _load(session, ctx, spec, title_id, for_update=True)
    session.delete(transaction)
    session.flush()
    settled = _settled(session, ctx, spec, title.id)
    if title.status is not SettlementStatus.CANCELLED:
        title.status = _status_for(title.amount, settled)
    _record(
        session,
        ctx,
        spec,
        AuditAction.UPDATE,
        title.id,
        {
            "reversed_transaction_id": str(transaction.id),
            "amount": str(transaction.amount),
            "status": title.status.value,
        },
    )
    _after_status_change(session, ctx, title)


def _after_status_change(session: Session, ctx: CompanyContext, title: Title) -> None:
    debt_id = getattr(title, "debt_id", None)
    if debt_id is not None:
        session.flush()
        debts.sync_status(session, ctx, debt_id)
