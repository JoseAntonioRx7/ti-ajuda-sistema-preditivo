"""Contas a pagar/receber (liquidação, estorno, cancelamento) e dívidas com parcelas."""

from datetime import date, timedelta

import pytest

from tests.financial_api import FinancialScenario

KINDS = ["payables", "receivables"]


@pytest.mark.parametrize("kind", KINDS)
def test_title_is_expectation_not_balance(fin: FinancialScenario, kind: str) -> None:
    title = fin.title(kind, "500.00")
    assert title["status"] == "open"
    assert title["outstanding_amount"] == "500.00"
    assert fin.balance() == "1000.00"  # nada entrou nem saiu ainda


@pytest.mark.parametrize(
    ("kind", "balance_after"), [("payables", "800.00"), ("receivables", "1200.00")]
)
def test_full_settlement_generates_linked_transaction(
    fin: FinancialScenario, kind: str, balance_after: str
) -> None:
    title = fin.title(kind, "200.00")
    result = fin.ok(
        "POST",
        f"/{kind}/{title['id']}/settle",
        {"cash_account_id": fin.account_id, "occurred_on": "2026-04-08"},
    )
    assert result["status"] == "settled"
    assert result["outstanding_amount"] == "0.00"
    assert result["transaction"]["origin"] == kind[:-1]  # payable / receivable
    assert fin.balance() == balance_after

    detail = fin.ok("GET", f"/{kind}/{title['id']}")
    assert [s["id"] for s in detail["settlements"]] == [result["transaction"]["id"]]


@pytest.mark.parametrize("kind", KINDS)
def test_partial_settlements_and_overpayment_guard(fin: FinancialScenario, kind: str) -> None:
    title = fin.title(kind, "300.00")
    settle = f"/{kind}/{title['id']}/settle"

    first = fin.ok("POST", settle, {"cash_account_id": fin.account_id, "amount": "100.00"})
    assert first["status"] == "partially_settled"
    assert first["outstanding_amount"] == "200.00"

    too_much = fin.call("POST", settle, {"cash_account_id": fin.account_id, "amount": "250.00"})
    assert too_much.status_code == 422
    assert "200.00" in too_much.json()["detail"]

    # Sem `amount`, liquida o que falta.
    rest = fin.ok("POST", settle, {"cash_account_id": fin.account_id})
    assert rest["status"] == "settled"
    assert rest["transaction"]["amount"] == "200.00"

    again = fin.call("POST", settle, {"cash_account_id": fin.account_id})
    assert again.status_code == 422


def test_reversing_a_settlement_reopens_the_title(fin: FinancialScenario) -> None:
    title = fin.title("payables", "150.00")
    result = fin.ok("POST", f"/payables/{title['id']}/settle", {"cash_account_id": fin.account_id})
    assert fin.balance() == "850.00"

    assert fin.call("DELETE", f"/transactions/{result['transaction']['id']}").status_code == 204
    reopened = fin.ok("GET", f"/payables/{title['id']}")
    assert reopened["status"] == "open"
    assert reopened["settlements"] == []
    assert fin.balance() == "1000.00"


def test_settlement_transaction_cannot_be_edited_directly(fin: FinancialScenario) -> None:
    title = fin.title("receivables", "90.00")
    result = fin.ok(
        "POST", f"/receivables/{title['id']}/settle", {"cash_account_id": fin.account_id}
    )
    response = fin.call("PATCH", f"/transactions/{result['transaction']['id']}", {"amount": "1.00"})
    assert response.status_code == 422


def test_amount_cannot_drop_below_settled(fin: FinancialScenario) -> None:
    title = fin.title("payables", "400.00")
    fin.ok(
        "POST",
        f"/payables/{title['id']}/settle",
        {"cash_account_id": fin.account_id, "amount": "250.00"},
    )
    assert fin.call("PATCH", f"/payables/{title['id']}", {"amount": "200.00"}).status_code == 422
    # Reduzir para exatamente o que foi pago quita o título.
    assert fin.ok("PATCH", f"/payables/{title['id']}", {"amount": "250.00"})["status"] == "settled"


def test_cancel_open_title_and_cancel_remainder_of_partial(fin: FinancialScenario) -> None:
    untouched = fin.title("receivables", "100.00")
    cancelled = fin.ok("POST", f"/receivables/{untouched['id']}/cancel")
    assert cancelled["status"] == "cancelled"
    assert cancelled["outstanding_amount"] == "0.00"

    partial = fin.title("receivables", "100.00")
    fin.ok(
        "POST",
        f"/receivables/{partial['id']}/settle",
        {"cash_account_id": fin.account_id, "amount": "40.00"},
    )
    closed = fin.ok("POST", f"/receivables/{partial['id']}/cancel")
    assert closed["status"] == "settled"
    assert closed["amount"] == "40.00"  # cliente pagou 40 e o resto foi perdoado


def test_title_with_settlements_cannot_be_deleted(fin: FinancialScenario) -> None:
    title = fin.title("payables", "60.00")
    fin.ok(
        "POST",
        f"/payables/{title['id']}/settle",
        {"cash_account_id": fin.account_id, "amount": "10.00"},
    )
    assert fin.call("DELETE", f"/payables/{title['id']}").status_code == 409

    clean = fin.title("payables", "60.00")
    assert fin.call("DELETE", f"/payables/{clean['id']}").status_code == 204


def test_overdue_is_derived_from_due_date(fin: FinancialScenario) -> None:
    past = fin.title("receivables", "70.00", due_on="2026-02-01")
    future_due = (date.today() + timedelta(days=30)).isoformat()
    fin.title("receivables", "80.00", due_on=future_due)

    assert fin.ok("GET", f"/receivables/{past['id']}")["is_overdue"] is True
    overdue = fin.ok("GET", "/receivables?status=overdue")
    assert [t["id"] for t in overdue["items"]] == [past["id"]]

    fin.ok("POST", f"/receivables/{past['id']}/settle", {"cash_account_id": fin.account_id})
    assert fin.ok("GET", "/receivables?status=overdue")["total"] == 0


def test_payable_category_must_be_expense(fin: FinancialScenario) -> None:
    response = fin.call(
        "POST",
        "/payables",
        {
            "description": "x",
            "amount": "10.00",
            "due_on": "2026-05-01",
            "category_id": fin.income_category_id,
        },
    )
    assert response.status_code == 422


def test_settlement_inherits_title_category(fin: FinancialScenario) -> None:
    title = fin.title("payables", "1200.00", category_id=fin.expense_category_id)
    result = fin.ok("POST", f"/payables/{title['id']}/settle", {"cash_account_id": fin.account_id})
    assert result["transaction"]["category_id"] == fin.expense_category_id


# --- Dívidas --------------------------------------------------------------------------


def _loan(fin: FinancialScenario, **extra: object) -> dict[str, object]:
    body = {
        "creditor": "Banco Fictício",
        "kind": "loan",
        "principal_amount": "3000.00",
        "monthly_interest_rate": "0.0199",
        "contracted_on": "2026-01-15",
        "installments_count": 3,
        "schedule": {"installment_amount": "1050.00", "first_due_on": "2026-01-31"},
    } | extra
    result: dict[str, object] = fin.ok("POST", "/debts", body, 201)
    return result


def test_debt_schedule_generates_monthly_installments(fin: FinancialScenario) -> None:
    debt = _loan(fin)
    assert debt["outstanding_amount"] == "3150.00"
    assert debt["outstanding_source"] == "installments"
    assert debt["installments_open"] == 3

    page = fin.ok("GET", "/payables")
    installments = [t for t in page["items"] if t["debt_id"] == debt["id"]]
    # 31/01 → 28/02 → 31/03: o dia é ajustado ao fim do mês.
    assert [t["due_on"] for t in installments] == ["2026-01-31", "2026-02-28", "2026-03-31"]
    assert [t["installment_number"] for t in installments] == [1, 2, 3]
    assert installments[1]["description"] == "Banco Fictício — parcela 2/3"


def test_paying_all_installments_settles_debt_and_reversal_reactivates(
    fin: FinancialScenario,
) -> None:
    debt = _loan(fin)
    installments = [t for t in fin.ok("GET", "/payables")["items"] if t["debt_id"] == debt["id"]]

    transaction_ids = []
    for installment in installments:
        result = fin.ok(
            "POST",
            f"/payables/{installment['id']}/settle",
            {"cash_account_id": fin.account_id, "occurred_on": "2026-04-01"},
        )
        transaction_ids.append(result["transaction"]["id"])

    paid = fin.ok("GET", f"/debts/{debt['id']}")
    assert paid["status"] == "settled"
    assert paid["outstanding_amount"] == "0.00"

    fin.call("DELETE", f"/transactions/{transaction_ids[-1]}")
    reopened = fin.ok("GET", f"/debts/{debt['id']}")
    assert reopened["status"] == "active"
    assert reopened["outstanding_amount"] == "1050.00"


def test_debt_without_schedule_uses_reported_balance(fin: FinancialScenario) -> None:
    debt = fin.ok(
        "POST",
        "/debts",
        {
            "creditor": "Cheque especial",
            "kind": "overdraft",
            "principal_amount": "2000.00",
            "contracted_on": "2026-02-01",
            "reported_balance": "1830.40",
        },
        201,
    )
    assert debt["outstanding_source"] == "reported"
    assert debt["outstanding_amount"] == "1830.40"
    assert debt["reported_balance_on"] is not None  # data preenchida automaticamente

    unknown = fin.ok(
        "POST",
        "/debts",
        {
            "creditor": "Fornecedor",
            "kind": "supplier",
            "principal_amount": "500.00",
            "contracted_on": "2026-02-01",
        },
        201,
    )
    assert unknown["outstanding_source"] == "unknown"
    assert unknown["outstanding_amount"] is None


def test_debt_with_paid_installment_cannot_be_deleted(fin: FinancialScenario) -> None:
    debt = _loan(fin)
    first = next(t for t in fin.ok("GET", "/payables")["items"] if t["debt_id"] == debt["id"])
    fin.ok("POST", f"/payables/{first['id']}/settle", {"cash_account_id": fin.account_id})
    assert fin.call("DELETE", f"/debts/{debt['id']}").status_code == 409

    other = _loan(fin, creditor="Outro Banco")
    assert fin.call("DELETE", f"/debts/{other['id']}").status_code == 204
    remaining = [t for t in fin.ok("GET", "/payables")["items"] if t["debt_id"] == other["id"]]
    assert remaining == []


def test_schedule_requires_installments_count(fin: FinancialScenario) -> None:
    response = fin.call(
        "POST",
        "/debts",
        {
            "creditor": "Banco",
            "kind": "loan",
            "principal_amount": "100.00",
            "contracted_on": "2026-01-01",
            "schedule": {"installment_amount": "10.00", "first_due_on": "2026-02-01"},
        },
    )
    assert response.status_code == 422
