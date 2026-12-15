"""Consultas do módulo financeiro.

Regra do projeto: toda função recebe `company_id` e filtra por ele. Não existe busca de
recurso financeiro só pelo id; um id de outra empresa simplesmente "não existe".
"""

import uuid
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import date
from decimal import Decimal
from typing import Any, cast

from sqlalchemy import Select, case, exists, func, or_, select
from sqlalchemy.orm import InstrumentedAttribute, Session

from app.modules.financial.models import (
    AccountPayable,
    AccountReceivable,
    CashAccount,
    Debt,
    EntryKind,
    FinancialCategory,
    FinancialTransaction,
    SettlementStatus,
)

Title = AccountPayable | AccountReceivable
TitleModel = type[AccountPayable] | type[AccountReceivable]

ZERO = Decimal("0.00")
OPEN_STATUSES = (SettlementStatus.OPEN, SettlementStatus.PARTIALLY_SETTLED)

# --- Contas de caixa ------------------------------------------------------------------

_signed_amount = case(
    (FinancialTransaction.kind == EntryKind.INCOME, FinancialTransaction.amount),
    else_=-FinancialTransaction.amount,
)


def get_cash_account(
    session: Session, company_id: uuid.UUID, account_id: uuid.UUID
) -> CashAccount | None:
    return session.scalar(
        select(CashAccount).where(
            CashAccount.company_id == company_id, CashAccount.id == account_id
        )
    )


def account_name_taken(
    session: Session, company_id: uuid.UUID, name: str, exclude_id: uuid.UUID | None = None
) -> bool:
    stmt = select(CashAccount.id).where(
        CashAccount.company_id == company_id, func.lower(CashAccount.name) == name.lower()
    )
    if exclude_id is not None:
        stmt = stmt.where(CashAccount.id != exclude_id)
    return session.scalar(stmt) is not None


def account_movements(session: Session, company_id: uuid.UUID) -> dict[uuid.UUID, Decimal]:
    """Entradas menos saídas por conta (sem o saldo inicial)."""
    rows = session.execute(
        select(FinancialTransaction.cash_account_id, func.sum(_signed_amount))
        .where(FinancialTransaction.company_id == company_id)
        .group_by(FinancialTransaction.cash_account_id)
    ).all()
    return {account_id: total for account_id, total in rows}


def list_cash_accounts(
    session: Session, company_id: uuid.UUID, include_inactive: bool
) -> Sequence[CashAccount]:
    stmt = select(CashAccount).where(CashAccount.company_id == company_id)
    if not include_inactive:
        stmt = stmt.where(CashAccount.is_active.is_(True))
    return session.scalars(stmt.order_by(func.lower(CashAccount.name))).all()


def earliest_transaction_on(
    session: Session, company_id: uuid.UUID, account_id: uuid.UUID
) -> date | None:
    return session.scalar(
        select(func.min(FinancialTransaction.occurred_on)).where(
            FinancialTransaction.company_id == company_id,
            FinancialTransaction.cash_account_id == account_id,
        )
    )


# --- Categorias -----------------------------------------------------------------------


def get_category(
    session: Session, company_id: uuid.UUID, category_id: uuid.UUID
) -> FinancialCategory | None:
    return session.scalar(
        select(FinancialCategory).where(
            FinancialCategory.company_id == company_id, FinancialCategory.id == category_id
        )
    )


def list_categories(
    session: Session, company_id: uuid.UUID, kind: EntryKind | None, include_inactive: bool
) -> Sequence[FinancialCategory]:
    stmt = select(FinancialCategory).where(FinancialCategory.company_id == company_id)
    if kind is not None:
        stmt = stmt.where(FinancialCategory.kind == kind)
    if not include_inactive:
        stmt = stmt.where(FinancialCategory.is_active.is_(True))
    return session.scalars(
        stmt.order_by(FinancialCategory.kind, func.lower(FinancialCategory.name))
    ).all()


def category_names(session: Session, company_id: uuid.UUID) -> set[tuple[EntryKind, str]]:
    rows = session.execute(
        select(FinancialCategory.kind, func.lower(FinancialCategory.name)).where(
            FinancialCategory.company_id == company_id
        )
    ).all()
    return {(kind, name) for kind, name in rows}


def category_in_use(session: Session, company_id: uuid.UUID, category_id: uuid.UUID) -> bool:
    """Usada por lançamento, título ou subcategoria?"""
    checks = [
        exists().where(
            FinancialTransaction.company_id == company_id,
            FinancialTransaction.category_id == category_id,
        ),
        exists().where(
            AccountPayable.company_id == company_id, AccountPayable.category_id == category_id
        ),
        exists().where(
            AccountReceivable.company_id == company_id,
            AccountReceivable.category_id == category_id,
        ),
        exists().where(
            FinancialCategory.company_id == company_id,
            FinancialCategory.parent_id == category_id,
        ),
    ]
    return bool(session.scalar(select(or_(*checks))))


# --- Lançamentos ----------------------------------------------------------------------


def get_transaction(
    session: Session, company_id: uuid.UUID, transaction_id: uuid.UUID
) -> FinancialTransaction | None:
    return session.scalar(
        select(FinancialTransaction).where(
            FinancialTransaction.company_id == company_id,
            FinancialTransaction.id == transaction_id,
        )
    )


def transfer_legs(
    session: Session, company_id: uuid.UUID, transfer_id: uuid.UUID
) -> Sequence[FinancialTransaction]:
    return session.scalars(
        select(FinancialTransaction).where(
            FinancialTransaction.company_id == company_id,
            FinancialTransaction.transfer_id == transfer_id,
        )
    ).all()


@dataclass(frozen=True)
class TransactionFilters:
    start: date | None = None
    end: date | None = None
    kind: EntryKind | None = None
    cash_account_id: uuid.UUID | None = None
    category_id: uuid.UUID | None = None
    include_transfers: bool = True


def list_transactions(
    session: Session, company_id: uuid.UUID, filters: TransactionFilters, limit: int, offset: int
) -> tuple[Sequence[FinancialTransaction], int]:
    stmt = select(FinancialTransaction).where(FinancialTransaction.company_id == company_id)
    if filters.start is not None:
        stmt = stmt.where(FinancialTransaction.occurred_on >= filters.start)
    if filters.end is not None:
        stmt = stmt.where(FinancialTransaction.occurred_on <= filters.end)
    if filters.kind is not None:
        stmt = stmt.where(FinancialTransaction.kind == filters.kind)
    if filters.cash_account_id is not None:
        stmt = stmt.where(FinancialTransaction.cash_account_id == filters.cash_account_id)
    if filters.category_id is not None:
        stmt = stmt.where(FinancialTransaction.category_id == filters.category_id)
    if not filters.include_transfers:
        stmt = stmt.where(FinancialTransaction.transfer_id.is_(None))
    return _paginate(
        session,
        stmt.order_by(
            FinancialTransaction.occurred_on.desc(),
            FinancialTransaction.created_at.desc(),
            FinancialTransaction.id,
        ),
        limit,
        offset,
    )


def _paginate(
    session: Session, stmt: Select[Any], limit: int, offset: int
) -> tuple[Sequence[Any], int]:
    total = session.scalar(select(func.count()).select_from(stmt.order_by(None).subquery()))
    items = session.scalars(stmt.limit(limit).offset(offset)).all()
    return items, total or 0


# --- Contas a pagar / a receber -------------------------------------------------------


def _link_column(model: TitleModel) -> InstrumentedAttribute[uuid.UUID | None]:
    return (
        FinancialTransaction.payable_id
        if model is AccountPayable
        else FinancialTransaction.receivable_id
    )


def get_title(
    session: Session,
    model: TitleModel,
    company_id: uuid.UUID,
    title_id: uuid.UUID,
    *,
    for_update: bool = False,
) -> Title | None:
    stmt = select(model).where(model.company_id == company_id, model.id == title_id)
    if for_update:
        # Duas liquidações simultâneas do mesmo título não podem ultrapassar o valor.
        stmt = stmt.with_for_update()
    return cast(Title | None, session.scalar(stmt))


def settled_amounts(
    session: Session, model: TitleModel, company_id: uuid.UUID, title_ids: Sequence[uuid.UUID]
) -> dict[uuid.UUID, Decimal]:
    if not title_ids:
        return {}
    link = _link_column(model)
    rows = session.execute(
        select(link, func.sum(FinancialTransaction.amount))
        .where(FinancialTransaction.company_id == company_id, link.in_(title_ids))
        .group_by(link)
    ).all()
    return {title_id: total for title_id, total in rows if title_id is not None}


def settlements_of(
    session: Session, model: TitleModel, company_id: uuid.UUID, title_id: uuid.UUID
) -> Sequence[FinancialTransaction]:
    return session.scalars(
        select(FinancialTransaction)
        .where(FinancialTransaction.company_id == company_id, _link_column(model) == title_id)
        .order_by(FinancialTransaction.occurred_on, FinancialTransaction.created_at)
    ).all()


@dataclass(frozen=True)
class TitleFilters:
    status: str | None = None  # SettlementStatus ou "overdue"
    due_from: date | None = None
    due_to: date | None = None
    debt_id: uuid.UUID | None = None


def list_titles(
    session: Session,
    model: TitleModel,
    company_id: uuid.UUID,
    filters: TitleFilters,
    today: date,
    limit: int,
    offset: int,
) -> tuple[Sequence[Title], int]:
    stmt = select(model).where(model.company_id == company_id)
    if filters.status == "overdue":
        stmt = stmt.where(model.status.in_(OPEN_STATUSES), model.due_on < today)
    elif filters.status is not None:
        stmt = stmt.where(model.status == SettlementStatus(filters.status))
    if filters.due_from is not None:
        stmt = stmt.where(model.due_on >= filters.due_from)
    if filters.due_to is not None:
        stmt = stmt.where(model.due_on <= filters.due_to)
    if filters.debt_id is not None and model is AccountPayable:
        stmt = stmt.where(AccountPayable.debt_id == filters.debt_id)
    return _paginate(
        session, stmt.order_by(model.due_on, model.created_at, model.id), limit, offset
    )


# --- Dívidas --------------------------------------------------------------------------


def get_debt(
    session: Session, company_id: uuid.UUID, debt_id: uuid.UUID, *, for_update: bool = False
) -> Debt | None:
    stmt = select(Debt).where(Debt.company_id == company_id, Debt.id == debt_id)
    if for_update:
        stmt = stmt.with_for_update()
    return session.scalar(stmt)


def list_debts(session: Session, company_id: uuid.UUID) -> Sequence[Debt]:
    return session.scalars(
        select(Debt).where(Debt.company_id == company_id).order_by(Debt.contracted_on.desc())
    ).all()


def installments_of(
    session: Session, company_id: uuid.UUID, debt_ids: Sequence[uuid.UUID]
) -> Sequence[AccountPayable]:
    if not debt_ids:
        return []
    return session.scalars(
        select(AccountPayable).where(
            AccountPayable.company_id == company_id, AccountPayable.debt_id.in_(debt_ids)
        )
    ).all()
