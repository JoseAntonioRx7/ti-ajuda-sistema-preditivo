"""Contas de caixa: onde o dinheiro está (caixa físico, banco, carteira digital)."""

import uuid
from dataclasses import dataclass
from decimal import Decimal

from sqlalchemy.orm import Session

from app.core.exceptions import BusinessRuleError, ConflictError, NotFoundError
from app.modules.audit import service as audit
from app.modules.audit.models import AuditAction
from app.modules.companies.dependencies import CompanyContext
from app.modules.financial import repository
from app.modules.financial.common import company_today, flush_or_conflict, snapshot
from app.modules.financial.models import CashAccount
from app.modules.financial.schemas import CashAccountCreate, CashAccountUpdate

ACCOUNT_NOT_FOUND = "Conta de caixa não encontrada."
_NAME_TAKEN = "Já existe uma conta de caixa com este nome."
_FIELDS = ("name", "kind", "opening_balance", "opening_balance_on", "is_active")


@dataclass(frozen=True)
class AccountWithBalance:
    account: CashAccount
    balance: Decimal


def _with_balance(account: CashAccount, movements: dict[uuid.UUID, Decimal]) -> AccountWithBalance:
    return AccountWithBalance(account, account.opening_balance + movements.get(account.id, 0))


def get(session: Session, ctx: CompanyContext, account_id: uuid.UUID) -> CashAccount:
    account = repository.get_cash_account(session, ctx.company_id, account_id)
    if account is None:
        raise NotFoundError(ACCOUNT_NOT_FOUND)
    return account


def get_with_balance(
    session: Session, ctx: CompanyContext, account_id: uuid.UUID
) -> AccountWithBalance:
    return _with_balance(
        get(session, ctx, account_id), repository.account_movements(session, ctx.company_id)
    )


def list_with_balances(
    session: Session, ctx: CompanyContext, include_inactive: bool
) -> list[AccountWithBalance]:
    movements = repository.account_movements(session, ctx.company_id)
    return [
        _with_balance(account, movements)
        for account in repository.list_cash_accounts(session, ctx.company_id, include_inactive)
    ]


def usable_account(session: Session, ctx: CompanyContext, account_id: uuid.UUID) -> CashAccount:
    """Conta referenciada no corpo de uma requisição: precisa existir NA empresa e estar ativa.

    Id de outra empresa recebe a mesma resposta de id inexistente.
    """
    account = repository.get_cash_account(session, ctx.company_id, account_id)
    if account is None:
        raise BusinessRuleError(ACCOUNT_NOT_FOUND)
    if not account.is_active:
        raise BusinessRuleError(f"A conta '{account.name}' está desativada.")
    return account


def create(session: Session, ctx: CompanyContext, data: CashAccountCreate) -> AccountWithBalance:
    if repository.account_name_taken(session, ctx.company_id, data.name):
        raise ConflictError(_NAME_TAKEN)
    account = CashAccount(
        company_id=ctx.company_id,
        name=data.name,
        kind=data.kind,
        opening_balance=data.opening_balance,
        opening_balance_on=data.opening_balance_on or company_today(ctx.company),
    )
    session.add(account)
    flush_or_conflict(session, _NAME_TAKEN)
    audit.record(
        session,
        action=AuditAction.CREATE,
        entity_type="cash_account",
        entity_id=account.id,
        company_id=ctx.company_id,
        actor_user_id=ctx.user.id,
        changes=snapshot(account, _FIELDS),
    )
    session.commit()
    return AccountWithBalance(account, account.opening_balance)


def update(
    session: Session, ctx: CompanyContext, account_id: uuid.UUID, data: CashAccountUpdate
) -> AccountWithBalance:
    account = get(session, ctx, account_id)
    updates = data.model_dump(exclude_unset=True)

    if "name" in updates and repository.account_name_taken(
        session, ctx.company_id, updates["name"], exclude_id=account.id
    ):
        raise ConflictError(_NAME_TAKEN)
    if "opening_balance_on" in updates:
        earliest = repository.earliest_transaction_on(session, ctx.company_id, account.id)
        if earliest is not None and updates["opening_balance_on"] > earliest:
            raise BusinessRuleError(
                "A data do saldo inicial não pode ser posterior ao primeiro lançamento da conta "
                f"({earliest:%d/%m/%Y})."
            )

    before = snapshot(account, _FIELDS)
    for field, value in updates.items():
        setattr(account, field, value)
    flush_or_conflict(session, _NAME_TAKEN)
    changes = audit.diff(before, snapshot(account, _FIELDS))
    if changes:
        audit.record(
            session,
            action=AuditAction.UPDATE,
            entity_type="cash_account",
            entity_id=account.id,
            company_id=ctx.company_id,
            actor_user_id=ctx.user.id,
            changes=changes,
        )
        session.commit()
    return get_with_balance(session, ctx, account.id)
