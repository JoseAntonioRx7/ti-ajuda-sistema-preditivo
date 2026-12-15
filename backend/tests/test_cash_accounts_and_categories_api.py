"""Contas de caixa (saldo) e categorias (padrões por segmento, arquivamento)."""

from fastapi.testclient import TestClient
from sqlalchemy.orm import Session

from app.modules.companies.models import BusinessSegment, MembershipRole
from app.modules.financial.default_categories import templates_for
from tests.financial_api import FinancialScenario, random_id

# --- Contas de caixa ------------------------------------------------------------------


def test_balance_is_opening_plus_income_minus_expense(fin: FinancialScenario) -> None:
    assert fin.balance() == "1000.00"
    fin.transaction("income", "350.50")
    fin.transaction("expense", "200.25")
    assert fin.balance() == "1150.25"


def test_balance_can_be_negative(fin: FinancialScenario) -> None:
    """Conta bancária no cheque especial: o sistema registra a realidade."""
    fin.transaction("expense", "1500.00")
    assert fin.balance() == "-500.00"


def test_money_is_serialized_as_exact_text(fin: FinancialScenario) -> None:
    fin.transaction("income", "0.10")
    fin.transaction("income", "0.20")
    # Com float, 1000 + 0.1 + 0.2 daria 1000.3000000000000682.
    assert fin.balance() == "1000.30"


def test_account_name_is_unique_case_insensitive(fin: FinancialScenario) -> None:
    response = fin.call(
        "POST", "/cash-accounts", {"name": "CAIXA", "kind": "cash", "opening_balance": "0"}
    )
    assert response.status_code == 409


def test_opening_date_cannot_move_after_first_transaction(fin: FinancialScenario) -> None:
    fin.transaction("income", "10.00", day="2026-02-01")
    response = fin.call(
        "PATCH", f"/cash-accounts/{fin.account_id}", {"opening_balance_on": "2026-03-01"}
    )
    assert response.status_code == 422
    assert "primeiro lançamento" in response.json()["detail"]


def test_inactive_account_is_hidden_and_rejects_new_entries(fin: FinancialScenario) -> None:
    fin.ok("PATCH", f"/cash-accounts/{fin.account_id}", {"is_active": False})

    assert fin.ok("GET", "/cash-accounts") == []
    assert len(fin.ok("GET", "/cash-accounts?include_inactive=true")) == 1
    response = fin.call(
        "POST",
        "/transactions",
        {
            "kind": "income",
            "amount": "10.00",
            "occurred_on": "2026-03-01",
            "cash_account_id": fin.account_id,
            "category_id": fin.income_category_id,
            "description": "Venda",
        },
    )
    assert response.status_code == 422
    assert "desativada" in response.json()["detail"]


def test_only_admins_manage_cash_accounts(fin: FinancialScenario) -> None:
    member = fin.member(MembershipRole.MEMBER)
    body = {"name": "Banco", "kind": "bank"}
    assert fin.call("POST", "/cash-accounts", body, as_user=member).status_code == 403
    assert fin.call("GET", "/cash-accounts", as_user=member).status_code == 200


def test_null_is_rejected_for_required_fields(fin: FinancialScenario) -> None:
    response = fin.call("PATCH", f"/cash-accounts/{fin.account_id}", {"name": None})
    assert response.status_code == 422


# --- Categorias -----------------------------------------------------------------------


def test_default_categories_follow_segment_and_are_idempotent(
    fin: FinancialScenario,
) -> None:
    created = fin.ok("POST", "/categories/defaults")
    expected = templates_for(BusinessSegment.FOOD_SERVICE)
    # "Aluguel" já existia no cenário e foi preservada.
    assert len(created) == len(expected) - 1
    names = {c["name"] for c in created}
    assert "Insumos e ingredientes" in names
    assert "Mercadorias para revenda" not in names  # é do varejo

    assert fin.ok("POST", "/categories/defaults") == []


def test_cost_behavior_only_for_expenses(fin: FinancialScenario) -> None:
    response = fin.call(
        "POST", "/categories", {"name": "Serviços", "kind": "income", "cost_behavior": "fixed"}
    )
    assert response.status_code == 422


def test_categories_default_to_operating_activity(fin: FinancialScenario) -> None:
    category = fin.ok("GET", f"/categories/{fin.expense_category_id}")
    assert category["activity"] == "operating"


def test_default_categories_include_non_operating_flows(fin: FinancialScenario) -> None:
    created = {c["name"]: c for c in fin.ok("POST", "/categories/defaults")}
    assert created["Empréstimos recebidos"]["activity"] == "financing"
    assert created["Pagamento de empréstimos"]["activity"] == "financing"
    assert created["Aportes dos sócios"]["activity"] == "owner"
    assert created["Retiradas dos sócios"]["activity"] == "owner"
    assert created["Compra de equipamentos"]["activity"] == "investing"
    assert created["Pró-labore"]["activity"] == "operating"  # remuneração, não retirada


def test_cost_behavior_only_for_operating_expenses(fin: FinancialScenario) -> None:
    body = {"name": "Parcela", "kind": "expense", "activity": "financing", "cost_behavior": "fixed"}
    assert fin.call("POST", "/categories", body).status_code == 422

    # Aluguel é fixo: mudar a natureza exige limpar o fixo/variável junto.
    path = f"/categories/{fin.expense_category_id}"
    assert fin.call("PATCH", path, {"activity": "investing"}).status_code == 422
    updated = fin.ok("PATCH", path, {"activity": "investing", "cost_behavior": None})
    assert (updated["activity"], updated["cost_behavior"]) == ("investing", None)
    # E o caminho inverso também é barrado.
    assert fin.call("PATCH", path, {"cost_behavior": "fixed"}).status_code == 422


def test_activity_cannot_be_null(fin: FinancialScenario) -> None:
    path = f"/categories/{fin.expense_category_id}"
    assert fin.call("PATCH", path, {"activity": None}).status_code == 422


def test_subcategory_must_match_parent_kind_and_depth(fin: FinancialScenario) -> None:
    sub = fin.ok(
        "POST",
        "/categories",
        {"name": "Aluguel da loja", "kind": "expense", "parent_id": fin.expense_category_id},
        201,
    )
    wrong_kind = fin.call(
        "POST",
        "/categories",
        {"name": "Venda X", "kind": "income", "parent_id": fin.expense_category_id},
    )
    too_deep = fin.call(
        "POST", "/categories", {"name": "Neta", "kind": "expense", "parent_id": sub["id"]}
    )
    assert wrong_kind.status_code == 422
    assert too_deep.status_code == 422


def test_category_in_use_is_archived_not_deleted(fin: FinancialScenario) -> None:
    fin.transaction("expense", "100.00")
    path = f"/categories/{fin.expense_category_id}"

    assert fin.call("DELETE", path).status_code == 409
    archived = fin.ok("PATCH", path, {"is_active": False})
    assert archived["is_active"] is False

    # Arquivada: some da lista padrão e não aceita novos lançamentos.
    ids = {c["id"] for c in fin.ok("GET", "/categories")}
    assert fin.expense_category_id not in ids
    response = fin.call(
        "POST",
        "/transactions",
        {
            "kind": "expense",
            "amount": "1.00",
            "occurred_on": "2026-03-01",
            "cash_account_id": fin.account_id,
            "category_id": fin.expense_category_id,
            "description": "x",
        },
    )
    assert response.status_code == 422


def test_unused_category_can_be_deleted(fin: FinancialScenario) -> None:
    category = fin.ok("POST", "/categories", {"name": "Temporária", "kind": "expense"}, 201)
    assert fin.call("DELETE", f"/categories/{category['id']}").status_code == 204
    assert fin.call("GET", f"/categories/{category['id']}").status_code == 404


def test_viewer_reads_but_cannot_create_categories(fin: FinancialScenario) -> None:
    viewer = fin.member(MembershipRole.VIEWER)
    assert fin.call("GET", "/categories", as_user=viewer).status_code == 200
    body = {"name": "Nova", "kind": "income"}
    assert fin.call("POST", "/categories", body, as_user=viewer).status_code == 403


def test_unknown_category_returns_404(fin: FinancialScenario) -> None:
    assert fin.call("GET", f"/categories/{random_id()}").status_code == 404


def test_scenario_fixture_is_isolated(client: TestClient, db_session: Session) -> None:
    """Sanidade: dois cenários na mesma sessão não enxergam os dados um do outro."""
    from tests.financial_api import build_scenario

    a = build_scenario(client, db_session, "Empresa Fictícia A")
    b = build_scenario(client, db_session, "Empresa Fictícia B")
    assert {c["id"] for c in a.ok("GET", "/cash-accounts")} == {a.account_id}
    assert {c["id"] for c in b.ok("GET", "/cash-accounts")} == {b.account_id}
