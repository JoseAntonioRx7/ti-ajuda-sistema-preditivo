"""Consultas agregadas para os indicadores.

Agregação no PostgreSQL (GROUP BY sobre o índice company_id + occurred_on) e aritmética
em `Decimal`. Pandas não entra nesta etapa: converteria dinheiro para float e não traz
ganho para somas por grupo. Volta a ser avaliado na Etapa 5 (séries temporais).

Regras de classificação, iguais em todas as consultas:
- transferências entre contas (`transfer_id`) nunca entram;
- pagamento de parcela de dívida (conta a pagar com `debt_id`) é `financing`,
  qualquer que seja a categoria;
- lançamento sem categoria (liquidação de título sem categoria) é operacional e
  "não classificado" quanto a fixo/variável.
"""

import uuid
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import date
from decimal import Decimal
from typing import Any

from sqlalchemy import Date, String, and_, case, cast, func, select
from sqlalchemy.orm import Session

from app.modules.analytics.facts import (
    ZERO,
    FlowRow,
    ReceivablesDue,
    TitleDelay,
    TitlePosition,
)
from app.modules.analytics.projection import DailyFlow, ScheduledItem
from app.modules.financial.models import (
    AccountPayable,
    AccountReceivable,
    CashAccount,
    CashAccountKind,
    CashFlowActivity,
    CostBehavior,
    EntryKind,
    FinancialCategory,
    FinancialTransaction,
    SettlementStatus,
)
from app.modules.financial.repository import OPEN_STATUSES, TitleModel, signed_amount

Tx = FinancialTransaction


def _link(model: TitleModel) -> Any:
    return Tx.payable_id if model is AccountPayable else Tx.receivable_id


# --- Fluxos ---------------------------------------------------------------------------


def flows(
    session: Session,
    company_id: uuid.UUID,
    start: date,
    end: date,
    *,
    by_month: bool = False,
    by_category: bool = False,
) -> list[FlowRow]:
    # Classificação numa subconsulta; o agrupamento é feito sobre as colunas dela.
    # (Agrupar direto por um CASE com parâmetros falha no PostgreSQL: o SELECT e o
    # GROUP BY recebem parâmetros distintos e deixam de ser "a mesma expressão".)
    activity = case(
        (AccountPayable.debt_id.is_not(None), CashFlowActivity.FINANCING.value),
        else_=func.coalesce(
            cast(FinancialCategory.activity, String), CashFlowActivity.OPERATING.value
        ),
    )
    classified = (
        select(
            Tx.kind,
            activity.label("activity"),
            cast(FinancialCategory.cost_behavior, String).label("cost_behavior"),
            cast(func.date_trunc("month", Tx.occurred_on), Date).label("month"),
            Tx.category_id,
            Tx.amount,
        )
        .select_from(Tx)
        .outerjoin(
            FinancialCategory,
            and_(
                FinancialCategory.company_id == Tx.company_id,
                FinancialCategory.id == Tx.category_id,
            ),
        )
        .outerjoin(
            AccountPayable,
            and_(AccountPayable.company_id == Tx.company_id, AccountPayable.id == Tx.payable_id),
        )
        .where(
            Tx.company_id == company_id,
            Tx.transfer_id.is_(None),
            Tx.occurred_on >= start,
            Tx.occurred_on <= end,
        )
        .subquery()
    )
    groups: list[Any] = [classified.c.kind, classified.c.activity, classified.c.cost_behavior]
    if by_month:
        groups.append(classified.c.month)
    if by_category:
        groups.append(classified.c.category_id)
    stmt = select(*groups, func.sum(classified.c.amount).label("total")).group_by(*groups)

    rows = []
    for row in session.execute(stmt).mappings():
        kind = EntryKind(row["kind"])
        activity_value = CashFlowActivity(row["activity"])
        behavior = row["cost_behavior"]
        rows.append(
            FlowRow(
                kind=kind,
                activity=activity_value,
                # Fixo/variável só tem sentido na operação (ex.: parcela de dívida numa
                # categoria "Juros e multas" continua sendo financiamento).
                cost_behavior=(
                    CostBehavior(behavior)
                    if behavior is not None
                    and activity_value is CashFlowActivity.OPERATING
                    and kind is EntryKind.EXPENSE
                    else None
                ),
                total=row["total"],
                month=row.get("month"),
                category_id=row.get("category_id"),
            )
        )
    return rows


# --- Contas e saldos ------------------------------------------------------------------


@dataclass(frozen=True)
class AccountInfo:
    id: uuid.UUID
    name: str
    kind: CashAccountKind
    opening_balance: Decimal
    opening_balance_on: date


def accounts(session: Session, company_id: uuid.UUID) -> list[AccountInfo]:
    """Todas as contas, inclusive desativadas: o histórico de saldo passa por elas."""
    rows = session.execute(
        select(
            CashAccount.id,
            CashAccount.name,
            CashAccount.kind,
            CashAccount.opening_balance,
            CashAccount.opening_balance_on,
        ).where(CashAccount.company_id == company_id)
    ).all()
    return [AccountInfo(*row) for row in rows]


def movements_until(session: Session, company_id: uuid.UUID, day: date) -> Decimal:
    """Entradas menos saídas até `day`, inclusive (transferências se anulam no total)."""
    total = session.scalar(
        select(func.sum(signed_amount)).where(Tx.company_id == company_id, Tx.occurred_on <= day)
    )
    return total if total is not None else ZERO


def balance_at(
    session: Session, company_id: uuid.UUID, account_list: Sequence[AccountInfo], day: date
) -> Decimal:
    opening = sum((a.opening_balance for a in account_list if a.opening_balance_on <= day), ZERO)
    return opening + movements_until(session, company_id, day)


def last_entry_on(session: Session, company_id: uuid.UUID) -> date | None:
    return session.scalar(select(func.max(Tx.occurred_on)).where(Tx.company_id == company_id))


def negative_cash_accounts(session: Session, company_id: uuid.UUID) -> tuple[str, ...]:
    """Contas de dinheiro físico cujo saldo ficou negativo em algum dia.

    Dinheiro na gaveta não fica negativo: isso indica lançamento faltando ou saldo
    inicial errado. Contas bancárias podem ficar negativas (cheque especial) e não
    entram nesta verificação.
    """
    daily = (
        select(
            Tx.cash_account_id.label("account_id"),
            Tx.occurred_on.label("day"),
            func.sum(signed_amount).label("delta"),
        )
        .where(Tx.company_id == company_id)
        .group_by(Tx.cash_account_id, Tx.occurred_on)
        .subquery()
    )
    running = select(
        daily.c.account_id,
        func.sum(daily.c.delta)
        .over(partition_by=daily.c.account_id, order_by=daily.c.day)
        .label("cumulative"),
    ).subquery()
    stmt = (
        select(CashAccount.name)
        .select_from(CashAccount)
        .outerjoin(running, running.c.account_id == CashAccount.id)
        .where(CashAccount.company_id == company_id, CashAccount.kind == CashAccountKind.CASH)
        .group_by(CashAccount.id, CashAccount.name, CashAccount.opening_balance)
        .having(
            func.least(
                CashAccount.opening_balance,
                CashAccount.opening_balance + func.min(running.c.cumulative),
            )
            < 0
        )
        .order_by(CashAccount.name)
    )
    return tuple(session.scalars(stmt).all())


# --- Títulos --------------------------------------------------------------------------


def settlement_delay(
    session: Session, model: TitleModel, company_id: uuid.UUID, start: date, end: date
) -> TitleDelay:
    link = _link(model)
    days_late = Tx.occurred_on - model.due_on
    weighted, amount = session.execute(
        select(func.sum(Tx.amount * days_late), func.sum(Tx.amount))
        .select_from(Tx)
        .join(model, and_(model.company_id == Tx.company_id, model.id == link))
        .where(Tx.company_id == company_id, Tx.occurred_on >= start, Tx.occurred_on <= end)
    ).one()
    if amount is None:
        return TitleDelay()
    return TitleDelay(weighted_days=Decimal(weighted), amount=amount)


def _paid(model: TitleModel, company_id: uuid.UUID, until: date | None = None) -> Any:
    link = _link(model)
    stmt = select(link.label("title_id"), func.sum(Tx.amount).label("paid")).where(
        Tx.company_id == company_id, link.is_not(None)
    )
    if until is not None:
        stmt = stmt.where(Tx.occurred_on <= until)
    return stmt.group_by(link).subquery()


def receivables_due(
    session: Session, company_id: uuid.UUID, start: date, end: date
) -> ReceivablesDue:
    """Vencidas entre `start` e a véspera de `end`, e quanto não foi recebido até `end`.

    Títulos cancelados ficam de fora: o sistema não sabe se foram perda ou engano.
    """
    paid = _paid(AccountReceivable, company_id, until=end)
    unpaid = AccountReceivable.amount - func.coalesce(paid.c.paid, 0)
    due, missing = session.execute(
        select(func.sum(AccountReceivable.amount), func.sum(unpaid))
        .select_from(AccountReceivable)
        .outerjoin(paid, paid.c.title_id == AccountReceivable.id)
        .where(
            AccountReceivable.company_id == company_id,
            AccountReceivable.status != SettlementStatus.CANCELLED,
            AccountReceivable.due_on >= start,
            AccountReceivable.due_on < end,
        )
    ).one()
    if due is None:
        return ReceivablesDue()
    return ReceivablesDue(due_amount=due, unpaid_amount=missing)


def title_position(
    session: Session, model: TitleModel, company_id: uuid.UUID, today: date
) -> TitlePosition:
    paid = _paid(model, company_id)
    remaining = model.amount - func.coalesce(paid.c.paid, 0)
    overdue = model.due_on < today
    open_count, open_amount, overdue_count, overdue_amount = session.execute(
        select(
            func.count(model.id),
            func.sum(remaining),
            func.count(model.id).filter(overdue),
            func.sum(remaining).filter(overdue),
        )
        .select_from(model)
        .outerjoin(paid, paid.c.title_id == model.id)
        .where(model.company_id == company_id, model.status.in_(OPEN_STATUSES))
    ).one()
    return TitlePosition(
        open_amount=open_amount or ZERO,
        open_count=open_count,
        overdue_amount=overdue_amount or ZERO,
        overdue_count=overdue_count,
    )


# --- Projeção -------------------------------------------------------------------------


def open_titles(session: Session, model: TitleModel, company_id: uuid.UUID) -> list[ScheduledItem]:
    """Títulos em aberto, com o que falta liquidar."""
    paid = _paid(model, company_id)
    remaining = model.amount - func.coalesce(paid.c.paid, 0)
    kind = EntryKind.EXPENSE if model is AccountPayable else EntryKind.INCOME
    rows = session.execute(
        select(model.due_on, remaining, model.category_id)
        .select_from(model)
        .outerjoin(paid, paid.c.title_id == model.id)
        .where(model.company_id == company_id, model.status.in_(OPEN_STATUSES))
    ).all()
    return [
        ScheduledItem(kind=kind, due_on=due_on, amount=amount, category_id=category_id)
        for due_on, amount, category_id in rows
        if amount > 0
    ]


@dataclass(frozen=True)
class OpenPayable:
    """Conta a pagar em aberto, com o que falta pagar: candidata a renegociar o prazo."""

    id: uuid.UUID
    description: str
    counterparty: str | None
    due_on: date
    remaining: Decimal
    installment: bool  # parcela de dívida: o prazo se renegocia com o credor


def open_payables(session: Session, company_id: uuid.UUID, until: date) -> list[OpenPayable]:
    """Contas a pagar em aberto que vencem até `until` (inclui as vencidas)."""
    paid = _paid(AccountPayable, company_id)
    remaining = AccountPayable.amount - func.coalesce(paid.c.paid, 0)
    rows = session.execute(
        select(
            AccountPayable.id,
            AccountPayable.description,
            AccountPayable.counterparty,
            AccountPayable.due_on,
            remaining,
            AccountPayable.debt_id,
        )
        .outerjoin(paid, paid.c.title_id == AccountPayable.id)
        .where(
            AccountPayable.company_id == company_id,
            AccountPayable.status.in_(OPEN_STATUSES),
            AccountPayable.due_on <= until,
        )
        .order_by(AccountPayable.due_on, AccountPayable.id)
    ).all()
    return [
        OpenPayable(id_, description, counterparty, due_on, amount, debt_id is not None)
        for id_, description, counterparty, due_on, amount, debt_id in rows
        if amount > 0
    ]


def unscheduled_flows(
    session: Session, company_id: uuid.UUID, start: date, end: date
) -> list[DailyFlow]:
    """Lançamentos operacionais diretos (sem título e sem transferência), por dia e categoria.

    É o "dia a dia" que a projeção estima pela média. Liquidações de títulos ficam de
    fora porque o futuro delas já está nas contas a pagar e a receber.
    """
    rows = session.execute(
        select(Tx.occurred_on, Tx.kind, Tx.category_id, func.sum(Tx.amount))
        .join(
            FinancialCategory,
            and_(
                FinancialCategory.company_id == Tx.company_id,
                FinancialCategory.id == Tx.category_id,
            ),
        )
        .where(
            Tx.company_id == company_id,
            Tx.transfer_id.is_(None),
            Tx.payable_id.is_(None),
            Tx.receivable_id.is_(None),
            FinancialCategory.activity == CashFlowActivity.OPERATING,
            Tx.occurred_on >= start,
            Tx.occurred_on <= end,
        )
        .group_by(Tx.occurred_on, Tx.kind, Tx.category_id)
    ).all()
    return [
        DailyFlow(day=day, kind=kind, amount=amount, category_id=category_id)
        for day, kind, category_id, amount in rows
    ]
