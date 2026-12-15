"""Lançamentos realizados e transferências entre contas."""

from datetime import date, timedelta

import pytest
from sqlalchemy import select

from app.modules.audit.models import AuditAction, AuditLog
from app.modules.companies.models import MembershipRole
from tests.financial_api import FinancialScenario


def test_create_and_read_manual_transaction(fin: FinancialScenario) -> None:
    created = fin.transaction("income", "120.00")
    assert created["origin"] == "manual"
    assert created["created_by_user_id"] == str(fin.owner.user.id)
    assert fin.ok("GET", f"/transactions/{created['id']}")["amount"] == "120.00"


def test_transaction_requires_matching_category_kind(fin: FinancialScenario) -> None:
    response = fin.call(
        "POST",
        "/transactions",
        {
            "kind": "income",
            "amount": "50.00",
            "occurred_on": "2026-03-01",
            "cash_account_id": fin.account_id,
            "category_id": fin.expense_category_id,
            "description": "Receita na categoria errada",
        },
    )
    assert response.status_code == 422
    assert "não é de receita" in response.json()["detail"]


@pytest.mark.parametrize("amount", ["0", "-10.00", "10.001", "1000000000000.00"])
def test_invalid_amounts_are_rejected(fin: FinancialScenario, amount: str) -> None:
    response = fin.call(
        "POST",
        "/transactions",
        {
            "kind": "income",
            "amount": amount,
            "occurred_on": "2026-03-01",
            "cash_account_id": fin.account_id,
            "category_id": fin.income_category_id,
            "description": "x",
        },
    )
    assert response.status_code == 422


def test_future_dates_are_rejected(fin: FinancialScenario) -> None:
    """Regime de caixa: o futuro é conta a pagar/receber, não lançamento."""
    future = (date.today() + timedelta(days=5)).isoformat()
    response = fin.call(
        "POST",
        "/transactions",
        {
            "kind": "income",
            "amount": "10.00",
            "occurred_on": future,
            "cash_account_id": fin.account_id,
            "category_id": fin.income_category_id,
            "description": "x",
        },
    )
    assert response.status_code == 422
    assert "futuro" in response.json()["detail"]


def test_date_before_opening_balance_is_rejected(fin: FinancialScenario) -> None:
    response = fin.call(
        "POST",
        "/transactions",
        {
            "kind": "income",
            "amount": "10.00",
            "occurred_on": "2025-12-31",
            "cash_account_id": fin.account_id,
            "category_id": fin.income_category_id,
            "description": "x",
        },
    )
    assert response.status_code == 422


def test_update_is_audited_with_only_changed_fields(fin: FinancialScenario) -> None:
    created = fin.transaction("expense", "80.00")
    fin.ok("PATCH", f"/transactions/{created['id']}", {"amount": "85.00"})

    entry = fin.db.scalar(
        select(AuditLog).where(
            AuditLog.entity_type == "financial_transaction",
            AuditLog.action == AuditAction.UPDATE,
        )
    )
    assert entry is not None
    assert entry.changes == {"amount": {"de": "80.00", "para": "85.00"}}
    assert fin.balance() == "915.00"


def test_delete_manual_transaction_restores_balance(fin: FinancialScenario) -> None:
    created = fin.transaction("expense", "300.00")
    assert fin.balance() == "700.00"
    assert fin.call("DELETE", f"/transactions/{created['id']}").status_code == 204
    assert fin.balance() == "1000.00"


def test_list_filters_and_paginates(fin: FinancialScenario) -> None:
    for day in ("2026-02-01", "2026-03-01", "2026-04-01"):
        fin.transaction("income", "10.00", day=day)
    fin.transaction("expense", "5.00", day="2026-03-15")

    page = fin.ok("GET", "/transactions?limit=2")
    assert page["total"] == 4
    assert [t["occurred_on"] for t in page["items"]] == ["2026-04-01", "2026-03-15"]

    march = fin.ok("GET", "/transactions?start=2026-03-01&end=2026-03-31&kind=income")
    assert march["total"] == 1


def test_viewer_cannot_create_transactions(fin: FinancialScenario) -> None:
    viewer = fin.member(MembershipRole.VIEWER)
    body = {
        "kind": "income",
        "amount": "10.00",
        "occurred_on": "2026-03-01",
        "cash_account_id": fin.account_id,
        "category_id": fin.income_category_id,
        "description": "x",
    }
    assert fin.call("POST", "/transactions", body, as_user=viewer).status_code == 403
    member = fin.member(MembershipRole.MEMBER)
    assert fin.call("POST", "/transactions", body, as_user=member).status_code == 201


# --- Transferências -------------------------------------------------------------------


def test_transfer_moves_money_without_creating_income_or_expense(fin: FinancialScenario) -> None:
    bank = fin.new_account("Banco Fictício", "0.00")
    result = fin.ok(
        "POST",
        "/transfers",
        {
            "from_cash_account_id": fin.account_id,
            "to_cash_account_id": bank,
            "amount": "400.00",
            "occurred_on": "2026-03-05",
        },
        201,
    )
    assert result["outgoing"]["kind"] == "expense"
    assert result["incoming"]["kind"] == "income"
    assert result["outgoing"]["origin"] == result["incoming"]["origin"] == "transfer"
    assert result["outgoing"]["category_id"] is None
    assert fin.balance() == "600.00"
    assert fin.balance(bank) == "400.00"

    # Para análise, transferências podem ser excluídas da listagem.
    assert fin.ok("GET", "/transactions?include_transfers=false")["total"] == 0


def test_deleting_one_leg_undoes_the_whole_transfer(fin: FinancialScenario) -> None:
    bank = fin.new_account("Banco Fictício", "0.00")
    result = fin.ok(
        "POST",
        "/transfers",
        {
            "from_cash_account_id": fin.account_id,
            "to_cash_account_id": bank,
            "amount": "250.00",
            "occurred_on": "2026-03-05",
        },
        201,
    )
    assert fin.call("DELETE", f"/transactions/{result['incoming']['id']}").status_code == 204
    assert fin.balance() == "1000.00"
    assert fin.balance(bank) == "0.00"
    assert fin.call("GET", f"/transactions/{result['outgoing']['id']}").status_code == 404


def test_transfer_legs_cannot_be_edited(fin: FinancialScenario) -> None:
    bank = fin.new_account("Banco Fictício", "0.00")
    result = fin.ok(
        "POST",
        "/transfers",
        {
            "from_cash_account_id": fin.account_id,
            "to_cash_account_id": bank,
            "amount": "10.00",
            "occurred_on": "2026-03-05",
        },
        201,
    )
    response = fin.call("PATCH", f"/transactions/{result['outgoing']['id']}", {"amount": "999.00"})
    assert response.status_code == 422


def test_transfer_to_same_account_is_rejected(fin: FinancialScenario) -> None:
    response = fin.call(
        "POST",
        "/transfers",
        {
            "from_cash_account_id": fin.account_id,
            "to_cash_account_id": fin.account_id,
            "amount": "10.00",
            "occurred_on": "2026-03-05",
        },
    )
    assert response.status_code == 422
