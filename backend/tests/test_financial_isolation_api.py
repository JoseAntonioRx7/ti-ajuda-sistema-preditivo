"""Isolamento do módulo financeiro.

Ataque testado: o dono da empresa B (papel máximo, mas em OUTRA empresa) usa ids de
recursos da empresa A:
1. no caminho da própria empresa (`/companies/B/transactions/<id de A>`);
2. no corpo de uma requisição (`cash_account_id` de A num lançamento de B).

Esperado: 404 / 422 com a mesma mensagem de "não encontrado", e nenhum dado de A lido
ou alterado. As FKs compostas do banco são a última barreira (ver
test_tenant_isolation_db.py); aqui testamos que a aplicação barra antes.
"""

from typing import Any

import pytest
from fastapi.testclient import TestClient
from sqlalchemy.orm import Session

from tests.financial_api import FinancialScenario, build_scenario


@pytest.fixture
def victim_and_attacker(
    client: TestClient, db_session: Session
) -> tuple[FinancialScenario, FinancialScenario, dict[str, str]]:
    victim = build_scenario(client, db_session, "Empresa Fictícia Vítima")
    attacker = build_scenario(client, db_session, "Empresa do Atacante")

    transaction = victim.transaction("income", "999.00")
    payable = victim.title("payables", "111.00")
    receivable = victim.title("receivables", "222.00")
    debt = victim.ok(
        "POST",
        "/debts",
        {
            "creditor": "Banco",
            "kind": "loan",
            "principal_amount": "100.00",
            "contracted_on": "2026-01-01",
        },
        201,
    )
    ids = {
        "cash_account": victim.account_id,
        "category": victim.expense_category_id,
        "transaction": transaction["id"],
        "payable": payable["id"],
        "receivable": receivable["id"],
        "debt": debt["id"],
    }
    return victim, attacker, ids


PATH_ATTACKS: list[tuple[str, str, str, dict[str, Any] | None]] = [
    ("GET", "/cash-accounts/{id}", "cash_account", None),
    ("PATCH", "/cash-accounts/{id}", "cash_account", {"name": "Invadida"}),
    ("GET", "/categories/{id}", "category", None),
    ("PATCH", "/categories/{id}", "category", {"name": "Invadida"}),
    ("DELETE", "/categories/{id}", "category", None),
    ("GET", "/transactions/{id}", "transaction", None),
    ("PATCH", "/transactions/{id}", "transaction", {"amount": "1.00"}),
    ("DELETE", "/transactions/{id}", "transaction", None),
    ("GET", "/payables/{id}", "payable", None),
    ("PATCH", "/payables/{id}", "payable", {"amount": "1.00"}),
    ("DELETE", "/payables/{id}", "payable", None),
    ("POST", "/payables/{id}/cancel", "payable", None),
    ("GET", "/receivables/{id}", "receivable", None),
    ("DELETE", "/receivables/{id}", "receivable", None),
    ("GET", "/debts/{id}", "debt", None),
    ("PATCH", "/debts/{id}", "debt", {"creditor": "Invadido"}),
    ("DELETE", "/debts/{id}", "debt", None),
]


@pytest.mark.parametrize(("method", "path", "resource", "body"), PATH_ATTACKS)
def test_foreign_resource_id_in_own_company_path_is_404(
    victim_and_attacker: tuple[FinancialScenario, FinancialScenario, dict[str, str]],
    method: str,
    path: str,
    resource: str,
    body: dict[str, Any] | None,
) -> None:
    victim, attacker, ids = victim_and_attacker
    before = victim.ok("GET", "/transactions")["total"], victim.balance()

    response = attacker.call(method, path.format(id=ids[resource]), body)

    assert response.status_code == 404, f"{method} {path}: {response.text}"
    assert "Vítima" not in response.text
    assert (victim.ok("GET", "/transactions")["total"], victim.balance()) == before


def test_settling_foreign_title_through_own_company_is_404(
    victim_and_attacker: tuple[FinancialScenario, FinancialScenario, dict[str, str]],
) -> None:
    victim, attacker, ids = victim_and_attacker
    response = attacker.call(
        "POST", f"/payables/{ids['payable']}/settle", {"cash_account_id": attacker.account_id}
    )
    assert response.status_code == 404
    assert victim.ok("GET", f"/payables/{ids['payable']}")["status"] == "open"


@pytest.mark.parametrize(
    ("path", "body_builder"),
    [
        (
            "/transactions",
            lambda a, ids: {
                "kind": "expense",
                "amount": "1.00",
                "occurred_on": "2026-03-01",
                "cash_account_id": ids["cash_account"],  # conta da vítima
                "category_id": a.expense_category_id,
                "description": "x",
            },
        ),
        (
            "/transactions",
            lambda a, ids: {
                "kind": "expense",
                "amount": "1.00",
                "occurred_on": "2026-03-01",
                "cash_account_id": a.account_id,
                "category_id": ids["category"],  # categoria da vítima
                "description": "x",
            },
        ),
        (
            "/transfers",
            lambda a, ids: {
                "from_cash_account_id": ids["cash_account"],  # sacar da vítima
                "to_cash_account_id": a.account_id,
                "amount": "500.00",
                "occurred_on": "2026-03-01",
            },
        ),
        (
            "/payables",
            lambda a, ids: {
                "description": "x",
                "amount": "1.00",
                "due_on": "2026-05-01",
                "category_id": ids["category"],
            },
        ),
        (
            "/categories",
            lambda a, ids: {"name": "Filha", "kind": "expense", "parent_id": ids["category"]},
        ),
    ],
    ids=["conta-alheia", "categoria-alheia", "transferencia-de-alheia", "titulo", "categoria-mae"],
)
def test_foreign_ids_in_request_body_are_rejected(
    victim_and_attacker: tuple[FinancialScenario, FinancialScenario, dict[str, str]],
    path: str,
    body_builder: Any,
) -> None:
    victim, attacker, ids = victim_and_attacker
    response = attacker.call("POST", path, body_builder(attacker, ids))
    assert response.status_code == 422
    assert "não encontrada" in response.json()["detail"]
    assert victim.balance() == "1999.00"


def test_settlement_into_foreign_cash_account_is_rejected(
    victim_and_attacker: tuple[FinancialScenario, FinancialScenario, dict[str, str]],
) -> None:
    victim, attacker, ids = victim_and_attacker
    own = attacker.title("receivables", "50.00")
    response = attacker.call(
        "POST", f"/receivables/{own['id']}/settle", {"cash_account_id": ids["cash_account"]}
    )
    assert response.status_code == 422
    assert victim.balance() == "1999.00"


def test_listings_never_include_other_company_data(
    victim_and_attacker: tuple[FinancialScenario, FinancialScenario, dict[str, str]],
) -> None:
    _, attacker, ids = victim_and_attacker
    collected = (
        [a["id"] for a in attacker.ok("GET", "/cash-accounts?include_inactive=true")]
        + [c["id"] for c in attacker.ok("GET", "/categories?include_inactive=true")]
        + [t["id"] for t in attacker.ok("GET", "/transactions")["items"]]
        + [t["id"] for t in attacker.ok("GET", "/payables")["items"]]
        + [t["id"] for t in attacker.ok("GET", "/receivables")["items"]]
        + [d["id"] for d in attacker.ok("GET", "/debts")]
    )
    assert not set(ids.values()) & set(collected)


def test_indicators_only_aggregate_own_company(client: TestClient, db_session: Session) -> None:
    """As consultas agregadas também filtram por empresa: nenhum número de B vaza em A."""
    a = build_scenario(client, db_session, "Empresa Fictícia A")
    b = build_scenario(client, db_session, "Empresa Fictícia B")
    a.transaction("income", "100.00", "2026-03-10")
    b.transaction("income", "5000.00", "2026-03-10")
    b.transaction("expense", "700.00", "2026-03-11")
    b.title("receivables", "900.00", "2026-03-01")
    b.title("payables", "300.00", "2026-03-01")

    period = "?start=2026-03-01&end=2026-03-31"
    summary = a.ok("GET", f"/analytics/summary{period}")
    values = {i["code"]: i["value"] for i in summary["period"] + summary["position"]}
    assert values["operating_income"] == "100.00"
    assert values["operating_expenses"] == "0.00"
    assert values["closing_balance"] == values["cash_balance"] == "1100.00"
    assert values["receivables_open"] == values["payables_open"] == "0.00"

    monthly = a.ok("GET", f"/analytics/monthly{period}")["months"]
    assert [m["operating_income"] for m in monthly] == ["100.00"]
    categories = a.ok("GET", f"/analytics/categories{period}")["categories"]
    assert [(c["name"], c["total"]) for c in categories] == [("Vendas", "100.00")]

    # A projeção também só enxerga os títulos e lançamentos da própria empresa.
    projection = a.ok("GET", "/analytics/projection?horizon_days=30")
    assert projection["scheduled_inflows"] == projection["scheduled_outflows"] == "0.00"
    assert projection["starting_balance"] == "1100.00"
