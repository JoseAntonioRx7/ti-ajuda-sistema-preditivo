"""Fábricas de dados FICTÍCIOS para testes.

Nenhum dado aqui representa empresa ou pessoa real, e nada calculado a partir
deles deve ser usado como evidência de desempenho do sistema.
"""

import uuid
from datetime import date
from decimal import Decimal

from sqlalchemy.orm import Session

from app.core.security import hash_password
from app.modules.companies.models import (
    BusinessSegment,
    BusinessSize,
    Company,
    CompanyMembership,
    MembershipRole,
)
from app.modules.financial.models import (
    AccountPayable,
    CashAccount,
    CashAccountKind,
    Debt,
    DebtKind,
    EntryKind,
    FinancialCategory,
)
from app.modules.users.models import User

DEFAULT_PASSWORD = "senha-ficticia-123"


def make_user(
    session: Session,
    email: str | None = None,
    *,
    password: str | None = None,
    is_platform_admin: bool = False,
    is_active: bool = True,
) -> User:
    """Sem `password`, grava um hash inválido (rápido) — use quando não houver login."""
    user = User(
        email=email or f"usuario.{uuid.uuid4().hex[:8]}@tientrega-teste.com.br",
        password_hash=hash_password(password) if password else "hash-ficticio",
        full_name="Usuário Fictício",
        is_platform_admin=is_platform_admin,
        is_active=is_active,
    )
    session.add(user)
    session.flush()
    return user


def add_member(
    session: Session, company: Company, user: User, role: MembershipRole
) -> CompanyMembership:
    membership = CompanyMembership(company_id=company.id, user_id=user.id, role=role)
    session.add(membership)
    session.flush()
    return membership


def make_company(session: Session, name: str = "Empresa Fictícia") -> Company:
    company = Company(
        name=name,
        segment=BusinessSegment.FOOD_SERVICE,
        business_size=BusinessSize.MEI,
    )
    session.add(company)
    session.flush()
    return company


def make_cash_account(session: Session, company: Company) -> CashAccount:
    account = CashAccount(
        company_id=company.id,
        name="Caixa",
        kind=CashAccountKind.CASH,
        opening_balance=Decimal("1000.00"),
        opening_balance_on=date(2026, 1, 1),
    )
    session.add(account)
    session.flush()
    return account


def make_category(
    session: Session, company: Company, kind: EntryKind = EntryKind.EXPENSE, name: str = "Aluguel"
) -> FinancialCategory:
    category = FinancialCategory(company_id=company.id, name=name, kind=kind)
    session.add(category)
    session.flush()
    return category


def make_debt(session: Session, company: Company) -> Debt:
    debt = Debt(
        company_id=company.id,
        creditor="Banco Fictício",
        kind=DebtKind.LOAN,
        principal_amount=Decimal("5000.00"),
        contracted_on=date(2026, 1, 10),
        installments_count=10,
    )
    session.add(debt)
    session.flush()
    return debt


def make_payable(session: Session, company: Company) -> AccountPayable:
    payable = AccountPayable(
        company_id=company.id,
        description="Fornecedor fictício",
        amount=Decimal("300.00"),
        due_on=date(2026, 2, 10),
    )
    session.add(payable)
    session.flush()
    return payable
