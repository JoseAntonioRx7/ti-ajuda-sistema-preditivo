"""Conversão dos resultados dos serviços para os schemas de resposta."""

from app.modules.financial.models import FinancialTransaction
from app.modules.financial.schemas import (
    CashAccountRead,
    DebtRead,
    TitleDetail,
    TitleRead,
    TransactionRead,
)
from app.modules.financial.services.accounts import AccountWithBalance
from app.modules.financial.services.debts import DebtSummary
from app.modules.financial.services.titles import TitleView
from app.modules.financial.services.transactions import origin_of


def account(item: AccountWithBalance) -> CashAccountRead:
    a = item.account
    return CashAccountRead(
        id=a.id,
        name=a.name,
        kind=a.kind,
        opening_balance=a.opening_balance,
        opening_balance_on=a.opening_balance_on,
        is_active=a.is_active,
        balance=item.balance,
        created_at=a.created_at,
        updated_at=a.updated_at,
    )


def transaction(t: FinancialTransaction) -> TransactionRead:
    return TransactionRead(
        id=t.id,
        kind=t.kind,
        amount=t.amount,
        occurred_on=t.occurred_on,
        cash_account_id=t.cash_account_id,
        category_id=t.category_id,
        description=t.description,
        origin=origin_of(t),
        payable_id=t.payable_id,
        receivable_id=t.receivable_id,
        transfer_id=t.transfer_id,
        created_by_user_id=t.created_by_user_id,
        created_at=t.created_at,
    )


def title(v: TitleView) -> TitleRead:
    t = v.title
    return TitleRead(
        id=t.id,
        description=t.description,
        counterparty=t.counterparty,
        amount=t.amount,
        settled_amount=v.settled_amount,
        outstanding_amount=v.outstanding_amount,
        issued_on=t.issued_on,
        due_on=t.due_on,
        status=t.status,
        is_overdue=v.is_overdue,
        category_id=t.category_id,
        notes=t.notes,
        debt_id=getattr(t, "debt_id", None),
        installment_number=getattr(t, "installment_number", None),
        created_at=t.created_at,
        updated_at=t.updated_at,
    )


def title_detail(v: TitleView, settlements: list[FinancialTransaction]) -> TitleDetail:
    return TitleDetail(**title(v).model_dump(), settlements=[transaction(s) for s in settlements])


def debt(s: DebtSummary) -> DebtRead:
    d = s.debt
    return DebtRead(
        id=d.id,
        creditor=d.creditor,
        description=d.description,
        kind=d.kind,
        principal_amount=d.principal_amount,
        monthly_interest_rate=d.monthly_interest_rate,
        contracted_on=d.contracted_on,
        installments_count=d.installments_count,
        reported_balance=d.reported_balance,
        reported_balance_on=d.reported_balance_on,
        status=d.status,
        outstanding_amount=s.outstanding_amount,
        outstanding_source=s.outstanding_source,
        installments_open=s.installments_open,
        installments_settled=s.installments_settled,
        created_at=d.created_at,
        updated_at=d.updated_at,
    )
