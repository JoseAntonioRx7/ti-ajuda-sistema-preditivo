"""Regras financeiras garantidas pelo próprio banco de dados.

Estas são a última linha de defesa: mesmo que a camada de serviço falhe, o banco
recusa dados financeiramente inválidos.
"""

from datetime import date
from decimal import Decimal

import pytest
from sqlalchemy import select, text
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.db.base import Base
from app.modules.companies.models import BusinessSegment, BusinessSize, Company
from app.modules.financial.models import (
    AccountPayable,
    AccountReceivable,
    Debt,
    DebtKind,
    EntryKind,
    FinancialCategory,
    FinancialTransaction,
    SettlementStatus,
)
from app.modules.users.models import User
from tests import factories


def _assert_rejected(session: Session, entity: Base, constraint: str) -> None:
    """Garante que a falha veio da constraint esperada, e não de outro erro qualquer."""
    with pytest.raises(IntegrityError, match=constraint), session.begin_nested():
        session.add(entity)
        session.flush()


def test_money_is_stored_as_exact_decimal(db_session: Session) -> None:
    company = factories.make_company(db_session)
    account = factories.make_cash_account(db_session, company)
    amount = Decimal("0.10") + Decimal("0.20")
    db_session.add(
        FinancialTransaction(
            company_id=company.id,
            cash_account_id=account.id,
            kind=EntryKind.INCOME,
            amount=amount,
            occurred_on=date(2026, 3, 1),
            description="Venda fictícia",
        )
    )
    db_session.flush()
    db_session.expire_all()

    stored = db_session.scalars(select(FinancialTransaction.amount)).one()
    assert isinstance(stored, Decimal)
    assert stored == Decimal("0.30")


@pytest.mark.parametrize("amount", [Decimal("0"), Decimal("-10.00")])
def test_transaction_amount_must_be_positive(db_session: Session, amount: Decimal) -> None:
    company = factories.make_company(db_session)
    account = factories.make_cash_account(db_session, company)
    _assert_rejected(
        db_session,
        FinancialTransaction(
            company_id=company.id,
            cash_account_id=account.id,
            kind=EntryKind.EXPENSE,
            amount=amount,
            occurred_on=date(2026, 3, 1),
            description="Valor inválido",
        ),
        "ck_financial_transactions_amount_positive",
    )


def test_settling_a_payable_must_be_an_expense(db_session: Session) -> None:
    company = factories.make_company(db_session)
    account = factories.make_cash_account(db_session, company)
    payable = factories.make_payable(db_session, company)
    _assert_rejected(
        db_session,
        FinancialTransaction(
            company_id=company.id,
            cash_account_id=account.id,
            payable_id=payable.id,
            kind=EntryKind.INCOME,
            amount=Decimal("300.00"),
            occurred_on=date(2026, 2, 10),
            description="Pagamento registrado como entrada",
        ),
        "ck_financial_transactions_settlement_kind_matches",
    )


def test_payable_settlement_is_accepted_when_coherent(db_session: Session) -> None:
    company = factories.make_company(db_session)
    account = factories.make_cash_account(db_session, company)
    payable = factories.make_payable(db_session, company)
    # Pagamento parcial: o título continua existindo; vários lançamentos podem liquidá-lo.
    db_session.add(
        FinancialTransaction(
            company_id=company.id,
            cash_account_id=account.id,
            payable_id=payable.id,
            kind=EntryKind.EXPENSE,
            amount=Decimal("100.00"),
            occurred_on=date(2026, 2, 10),
            description="Pagamento parcial",
        )
    )
    db_session.flush()
    assert payable.status is SettlementStatus.OPEN


def test_due_date_cannot_precede_issue_date(db_session: Session) -> None:
    company = factories.make_company(db_session)
    _assert_rejected(
        db_session,
        AccountReceivable(
            company_id=company.id,
            description="Venda a prazo",
            amount=Decimal("250.00"),
            issued_on=date(2026, 3, 10),
            due_on=date(2026, 3, 1),
        ),
        "ck_accounts_receivable_due_after_issue",
    )


def test_payable_amount_must_be_positive(db_session: Session) -> None:
    company = factories.make_company(db_session)
    _assert_rejected(
        db_session,
        AccountPayable(
            company_id=company.id,
            description="Conta zerada",
            amount=Decimal("0.00"),
            due_on=date(2026, 3, 1),
        ),
        "ck_accounts_payable_amount_positive",
    )


def test_debt_reported_balance_requires_a_date(db_session: Session) -> None:
    company = factories.make_company(db_session)
    _assert_rejected(
        db_session,
        Debt(
            company_id=company.id,
            creditor="Cartão fictício",
            kind=DebtKind.CREDIT_CARD,
            principal_amount=Decimal("2000.00"),
            contracted_on=date(2026, 1, 1),
            reported_balance=Decimal("1500.00"),
        ),
        "ck_debts_reported_balance_dated",
    )


def test_invalid_enum_values_are_rejected_by_the_database(db_session: Session) -> None:
    company = factories.make_company(db_session)
    with (
        pytest.raises(IntegrityError, match="ck_financial_categories_kind"),
        db_session.begin_nested(),
    ):
        db_session.execute(
            text(
                "INSERT INTO financial_categories (company_id, name, kind) "
                "VALUES (:company_id, 'Categoria', 'outro')"
            ),
            {"company_id": company.id},
        )


def test_category_cannot_be_its_own_parent(db_session: Session) -> None:
    company = factories.make_company(db_session)
    category = factories.make_category(db_session, company)
    category.parent_id = category.id
    with (
        pytest.raises(IntegrityError, match="ck_financial_categories_not_self_parent"),
        db_session.begin_nested(),
    ):
        db_session.flush()


def test_user_email_must_be_normalized(db_session: Session) -> None:
    _assert_rejected(
        db_session,
        User(email="Pessoa@Exemplo.test", password_hash="x", full_name="Pessoa Fictícia"),
        "ck_users_email_lowercase",
    )


@pytest.mark.parametrize("document", ["123", "123.456.789-01", "abcdefghijk", "12abc34501de35"])
def test_company_document_format_is_enforced_by_database(
    db_session: Session, document: str
) -> None:
    _assert_rejected(
        db_session,
        Company(
            name="Empresa Fictícia",
            legal_document=document,
            segment=BusinessSegment.RETAIL,
            business_size=BusinessSize.MEI,
        ),
        "ck_companies_legal_document_format",
    )


def test_category_name_is_unique_per_company_and_kind(db_session: Session) -> None:
    company = factories.make_company(db_session)
    factories.make_category(db_session, company, EntryKind.EXPENSE, "Energia")
    _assert_rejected(
        db_session,
        FinancialCategory(company_id=company.id, name="Energia", kind=EntryKind.EXPENSE),
        "uq_financial_categories_company_id_kind_name",
    )


# --- Etapa 3: garantias no banco, independentes do serviço ----------------------------


def _manual_transaction(company: Company, account_id: object, **extra: object) -> object:
    from app.modules.financial.models import FinancialTransaction

    defaults: dict[str, object] = {
        "kind": EntryKind.INCOME,
        "amount": Decimal("10.00"),
        "occurred_on": date(2026, 3, 1),
        "description": "Fictício",
    }
    return FinancialTransaction(
        company_id=company.id, cash_account_id=account_id, **(defaults | extra)
    )


def test_db_rejects_income_in_expense_category(db_session: Session) -> None:
    company = factories.make_company(db_session)
    account = factories.make_cash_account(db_session, company)
    expense = factories.make_category(db_session, company, EntryKind.EXPENSE)
    _assert_rejected(
        db_session,
        _manual_transaction(company, account.id, category_id=expense.id),  # type: ignore[arg-type]
        "fk_financial_transactions_company_id_category_id_kind",
    )


def test_db_rejects_subcategory_of_other_kind(db_session: Session) -> None:
    company = factories.make_company(db_session)
    income = factories.make_category(db_session, company, EntryKind.INCOME, "Vendas")
    _assert_rejected(
        db_session,
        FinancialCategory(
            company_id=company.id, parent_id=income.id, name="Aluguel", kind=EntryKind.EXPENSE
        ),
        "fk_financial_categories_company_id_parent_id_kind",
    )


def test_db_rejects_transfer_with_category(db_session: Session) -> None:
    import uuid

    company = factories.make_company(db_session)
    account = factories.make_cash_account(db_session, company)
    income = factories.make_category(db_session, company, EntryKind.INCOME, "Vendas")
    _assert_rejected(
        db_session,
        _manual_transaction(  # type: ignore[arg-type]
            company, account.id, category_id=income.id, transfer_id=uuid.uuid4()
        ),
        "ck_financial_transactions_transfer_is_not_income_or_expense",
    )


def test_db_rejects_cost_behavior_on_income_category(db_session: Session) -> None:
    from app.modules.financial.models import CostBehavior

    company = factories.make_company(db_session)
    _assert_rejected(
        db_session,
        FinancialCategory(
            company_id=company.id,
            name="Vendas",
            kind=EntryKind.INCOME,
            cost_behavior=CostBehavior.FIXED,
        ),
        "ck_financial_categories_cost_behavior_expense_only",
    )


def test_db_rejects_cost_behavior_outside_operations(db_session: Session) -> None:
    from app.modules.financial.models import CashFlowActivity, CostBehavior

    company = factories.make_company(db_session)
    _assert_rejected(
        db_session,
        FinancialCategory(
            company_id=company.id,
            name="Pagamento de empréstimos",
            kind=EntryKind.EXPENSE,
            cost_behavior=CostBehavior.FIXED,
            activity=CashFlowActivity.FINANCING,
        ),
        "ck_financial_categories_cost_behavior_operating_only",
    )


def test_db_rejects_financial_parameters_out_of_range(db_session: Session) -> None:
    from app.modules.analytics.models import FinancialParameters

    company = factories.make_company(db_session)
    for field, value, constraint in (
        ("min_cash_reserve_days", 366, "reserve_days_range"),
        ("target_operating_margin", Decimal("1.5"), "target_margin_range"),
        ("max_debt_service_ratio", Decimal("-0.1"), "debt_service_range"),
    ):
        _assert_rejected(
            db_session,
            FinancialParameters(company_id=company.id, **{field: value}),
            f"ck_financial_parameters_{constraint}",
        )
        db_session.expunge_all()


def test_db_rejects_installment_number_without_debt(db_session: Session) -> None:
    company = factories.make_company(db_session)
    _assert_rejected(
        db_session,
        AccountPayable(
            company_id=company.id,
            description="Parcela solta",
            amount=Decimal("10.00"),
            due_on=date(2026, 5, 1),
            installment_number=1,
        ),
        "ck_accounts_payable_installment_requires_debt",
    )
