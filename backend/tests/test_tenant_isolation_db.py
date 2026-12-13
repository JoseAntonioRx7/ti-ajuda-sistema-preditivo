"""Isolamento entre empresas no nível do banco de dados.

As FKs compostas (company_id, id) tornam impossível gravar um registro da empresa A
apontando para dados da empresa B. Os testes de isolamento via API (leitura,
alteração e exclusão) entram na Etapa 2, junto com a autenticação.
"""

from datetime import date
from decimal import Decimal

import pytest
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.modules.companies.models import Company
from app.modules.financial.models import (
    AccountPayable,
    EntryKind,
    FinancialCategory,
    FinancialTransaction,
)
from tests import factories

CompanyPair = tuple[Company, Company]


@pytest.fixture
def two_companies(db_session: Session) -> CompanyPair:
    return (
        factories.make_company(db_session, "Empresa Fictícia A"),
        factories.make_company(db_session, "Empresa Fictícia B"),
    )


def _flush_must_fail(session: Session, entity: object) -> None:
    with (
        pytest.raises(IntegrityError, match="violates foreign key constraint"),
        session.begin_nested(),
    ):
        session.add(entity)
        session.flush()


def _transaction(
    company_id: object, cash_account_id: object, **extra: object
) -> FinancialTransaction:
    defaults: dict[str, object] = {
        "kind": EntryKind.EXPENSE,
        "amount": Decimal("50.00"),
        "occurred_on": date(2026, 4, 1),
        "description": "Lançamento fictício",
    }
    return FinancialTransaction(
        company_id=company_id, cash_account_id=cash_account_id, **(defaults | extra)
    )


def test_same_company_references_are_accepted(
    db_session: Session, two_companies: CompanyPair
) -> None:
    company_a, _ = two_companies
    account = factories.make_cash_account(db_session, company_a)
    category = factories.make_category(db_session, company_a)
    payable = factories.make_payable(db_session, company_a)

    db_session.add(
        _transaction(company_a.id, account.id, category_id=category.id, payable_id=payable.id)
    )
    db_session.flush()


def test_transaction_cannot_use_another_company_cash_account(
    db_session: Session, two_companies: CompanyPair
) -> None:
    company_a, company_b = two_companies
    account_b = factories.make_cash_account(db_session, company_b)
    _flush_must_fail(db_session, _transaction(company_a.id, account_b.id))


def test_transaction_cannot_use_another_company_category(
    db_session: Session, two_companies: CompanyPair
) -> None:
    company_a, company_b = two_companies
    account_a = factories.make_cash_account(db_session, company_a)
    category_b = factories.make_category(db_session, company_b)
    _flush_must_fail(
        db_session, _transaction(company_a.id, account_a.id, category_id=category_b.id)
    )


def test_transaction_cannot_settle_another_company_payable(
    db_session: Session, two_companies: CompanyPair
) -> None:
    company_a, company_b = two_companies
    account_a = factories.make_cash_account(db_session, company_a)
    payable_b = factories.make_payable(db_session, company_b)
    _flush_must_fail(db_session, _transaction(company_a.id, account_a.id, payable_id=payable_b.id))


def test_payable_cannot_reference_another_company_debt(
    db_session: Session, two_companies: CompanyPair
) -> None:
    company_a, company_b = two_companies
    debt_b = factories.make_debt(db_session, company_b)
    _flush_must_fail(
        db_session,
        AccountPayable(
            company_id=company_a.id,
            debt_id=debt_b.id,
            description="Parcela",
            amount=Decimal("500.00"),
            due_on=date(2026, 5, 10),
        ),
    )


def test_category_parent_must_belong_to_same_company(
    db_session: Session, two_companies: CompanyPair
) -> None:
    company_a, company_b = two_companies
    parent_b = factories.make_category(db_session, company_b, name="Despesas fixas")
    _flush_must_fail(
        db_session,
        FinancialCategory(
            company_id=company_a.id, parent_id=parent_b.id, name="Aluguel", kind=EntryKind.EXPENSE
        ),
    )
