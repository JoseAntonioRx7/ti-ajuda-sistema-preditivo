"""Lançamentos realizados (dinheiro que efetivamente entrou ou saiu) e transferências.

Origem de um lançamento:
- manual: registrado diretamente (venda no balcão, conta paga na hora);
- payable / receivable: gerado pela liquidação de um título;
- transfer: uma das duas pernas de uma transferência entre contas.

Só lançamentos manuais são editados aqui. Os demais são desfeitos com DELETE (estorno
do título ou da transferência inteira) e refeitos pelo fluxo próprio. Isso mantém o
status dos títulos e o par da transferência sempre coerentes.
"""

import uuid
from datetime import date

from sqlalchemy.orm import Session

from app.core.exceptions import BusinessRuleError, NotFoundError
from app.modules.audit import service as audit
from app.modules.audit.models import AuditAction
from app.modules.companies.dependencies import CompanyContext
from app.modules.financial import repository
from app.modules.financial.common import ensure_not_in_future, snapshot
from app.modules.financial.models import CashAccount, EntryKind, FinancialTransaction
from app.modules.financial.repository import TransactionFilters
from app.modules.financial.schemas import (
    TransactionCreate,
    TransactionOrigin,
    TransactionUpdate,
    TransferCreate,
)
from app.modules.financial.services import accounts, categories, titles

TRANSACTION_NOT_FOUND = "Lançamento não encontrado."
_FIELDS = ("kind", "amount", "occurred_on", "cash_account_id", "category_id", "description")


def origin_of(transaction: FinancialTransaction) -> TransactionOrigin:
    if transaction.transfer_id is not None:
        return "transfer"
    if transaction.payable_id is not None:
        return "payable"
    if transaction.receivable_id is not None:
        return "receivable"
    return "manual"


def _check_date(ctx: CompanyContext, account: CashAccount, occurred_on: date) -> None:
    ensure_not_in_future(ctx.company, occurred_on)
    if occurred_on < account.opening_balance_on:
        raise BusinessRuleError(
            f"A data é anterior ao saldo inicial da conta '{account.name}' "
            f"({account.opening_balance_on:%d/%m/%Y})."
        )


def _record(
    session: Session,
    ctx: CompanyContext,
    action: AuditAction,
    entity_id: uuid.UUID,
    changes: dict[str, object],
) -> None:
    audit.record(
        session,
        action=action,
        entity_type="financial_transaction",
        entity_id=entity_id,
        company_id=ctx.company_id,
        actor_user_id=ctx.user.id,
        changes=changes,
    )


def get(session: Session, ctx: CompanyContext, transaction_id: uuid.UUID) -> FinancialTransaction:
    transaction = repository.get_transaction(session, ctx.company_id, transaction_id)
    if transaction is None:
        raise NotFoundError(TRANSACTION_NOT_FOUND)
    return transaction


def list_page(
    session: Session, ctx: CompanyContext, filters: TransactionFilters, limit: int, offset: int
) -> tuple[list[FinancialTransaction], int]:
    items, total = repository.list_transactions(session, ctx.company_id, filters, limit, offset)
    return list(items), total


def create(session: Session, ctx: CompanyContext, data: TransactionCreate) -> FinancialTransaction:
    account = accounts.usable_account(session, ctx, data.cash_account_id)
    categories.usable_category(session, ctx, data.category_id, data.kind)
    _check_date(ctx, account, data.occurred_on)

    transaction = FinancialTransaction(
        company_id=ctx.company_id, created_by_user_id=ctx.user.id, **data.model_dump()
    )
    session.add(transaction)
    session.flush()
    _record(session, ctx, AuditAction.CREATE, transaction.id, snapshot(transaction, _FIELDS))
    session.commit()
    return transaction


def update(
    session: Session, ctx: CompanyContext, transaction_id: uuid.UUID, data: TransactionUpdate
) -> FinancialTransaction:
    transaction = get(session, ctx, transaction_id)
    if origin_of(transaction) != "manual":
        raise BusinessRuleError(
            "Este lançamento foi gerado por uma liquidação ou transferência. "
            "Exclua-o (estorno) e registre de novo pelo fluxo de origem."
        )
    updates = data.model_dump(exclude_unset=True)

    account_id = updates.get("cash_account_id", transaction.cash_account_id)
    if "cash_account_id" in updates and account_id != transaction.cash_account_id:
        account = accounts.usable_account(session, ctx, account_id)
    else:
        account = accounts.get(session, ctx, account_id)
    if "category_id" in updates and updates["category_id"] != transaction.category_id:
        categories.usable_category(session, ctx, updates["category_id"], transaction.kind)
    if "occurred_on" in updates or "cash_account_id" in updates:
        _check_date(ctx, account, updates.get("occurred_on", transaction.occurred_on))

    before = snapshot(transaction, _FIELDS)
    for field, value in updates.items():
        setattr(transaction, field, value)
    changes = audit.diff(before, snapshot(transaction, _FIELDS))
    if changes:
        _record(session, ctx, AuditAction.UPDATE, transaction.id, changes)
        session.commit()
    return transaction


def delete(session: Session, ctx: CompanyContext, transaction_id: uuid.UUID) -> None:
    """Exclui um lançamento manual, estorna uma liquidação ou desfaz uma transferência."""
    transaction = get(session, ctx, transaction_id)
    origin = origin_of(transaction)
    if origin == "transfer":
        assert transaction.transfer_id is not None
        legs = repository.transfer_legs(session, ctx.company_id, transaction.transfer_id)
        for leg in legs:
            _record(session, ctx, AuditAction.DELETE, leg.id, snapshot(leg, _FIELDS))
            session.delete(leg)
    elif origin in ("payable", "receivable"):
        _record(session, ctx, AuditAction.DELETE, transaction.id, snapshot(transaction, _FIELDS))
        titles.reverse_settlement(session, ctx, transaction)
    else:
        _record(session, ctx, AuditAction.DELETE, transaction.id, snapshot(transaction, _FIELDS))
        session.delete(transaction)
    session.commit()


def transfer(
    session: Session, ctx: CompanyContext, data: TransferCreate
) -> tuple[uuid.UUID, FinancialTransaction, FinancialTransaction]:
    """Duas pernas na mesma transação do banco: ou as duas existem, ou nenhuma."""
    source = accounts.usable_account(session, ctx, data.from_cash_account_id)
    target = accounts.usable_account(session, ctx, data.to_cash_account_id)
    for account in (source, target):
        _check_date(ctx, account, data.occurred_on)

    transfer_id = uuid.uuid4()
    legs = []
    for account, kind in ((source, EntryKind.EXPENSE), (target, EntryKind.INCOME)):
        leg = FinancialTransaction(
            company_id=ctx.company_id,
            cash_account_id=account.id,
            kind=kind,
            amount=data.amount,
            occurred_on=data.occurred_on,
            description=data.description,
            transfer_id=transfer_id,
            created_by_user_id=ctx.user.id,
        )
        session.add(leg)
        legs.append(leg)
    session.flush()
    for leg in legs:
        _record(
            session,
            ctx,
            AuditAction.CREATE,
            leg.id,
            {**snapshot(leg, _FIELDS), "transfer_id": str(transfer_id)},
        )
    session.commit()
    return transfer_id, legs[0], legs[1]
