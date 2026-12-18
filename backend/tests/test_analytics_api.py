"""Indicadores pela API, com números conferidos À MÃO. Todos os dados são fictícios.

Cenário "trimestre" (fev-abr/2026, 89 dias, três meses inteiros):

    Contas: Caixa (dinheiro) R$ 1.000 e Banco R$ 0, ambas em 01/01/2026.
    Antes do período: venda de R$ 500 em 15/01.

    Operacional   vendas 3 x 3.000 + conta a receber de 1.000 recebida  = 10.000
                  aluguel (fixo) 3 x 1.000                             =  3.000
                  insumos (variável) 3 x 900                           =  2.700
                  diversos (sem fixo/variável) 300                     =    300
                  resultado = 10.000 - 6.000                           =  4.000
    Investimento  compra de equipamento                                = -2.000
    Dívidas       empréstimo recebido 5.000 - parcelas pagas 2 x 500   = +4.000
    Sócios        retirada                                             =   -800
    Transferência Caixa -> Banco 1.000 (não entra em nada)

    Variação do caixa = 4.000 - 2.000 + 4.000 - 800 = 5.200
    Saldo final = 1.000 + 500 + 5.200 = 6.700
"""

from datetime import datetime, timedelta
from decimal import Decimal
from typing import Any
from zoneinfo import ZoneInfo

import pytest
from sqlalchemy import select

from app.modules.audit.models import AuditLog
from app.modules.companies.models import MembershipRole
from tests import factories
from tests.financial_api import FinancialScenario

PERIOD = "?start=2026-02-01&end=2026-04-30"


def _category(fin: FinancialScenario, name: str, kind: str, **extra: str) -> str:
    category_id: str = fin.ok("POST", "/categories", {"name": name, "kind": kind} | extra, 201)[
        "id"
    ]
    return category_id


def _tx(
    fin: FinancialScenario, kind: str, amount: str, day: str, category: str, account: str = ""
) -> None:
    fin.ok(
        "POST",
        "/transactions",
        {
            "kind": kind,
            "amount": amount,
            "occurred_on": day,
            "cash_account_id": account or fin.account_id,
            "category_id": category,
            "description": "Lançamento fictício",
        },
        201,
    )


def _settle(fin: FinancialScenario, path: str, title_id: str, day: str, account: str) -> None:
    fin.ok("POST", f"/{path}/{title_id}/settle", {"cash_account_id": account, "occurred_on": day})


def _quarter(fin: FinancialScenario) -> dict[str, str]:
    bank = fin.new_account("Banco", "0.00")
    sales, rent = fin.income_category_id, fin.expense_category_id
    supplies = _category(fin, "Insumos", "expense", cost_behavior="variable")
    misc = _category(fin, "Diversos", "expense")
    loan_in = _category(fin, "Empréstimos recebidos", "income", activity="financing")
    withdrawals = _category(fin, "Retiradas", "expense", activity="owner")
    equipment = _category(fin, "Equipamentos", "expense", activity="investing")

    _tx(fin, "income", "500.00", "2026-01-15", sales)
    for month in ("02", "03", "04"):
        _tx(fin, "expense", "1000.00", f"2026-{month}-05", rent)
        _tx(fin, "income", "3000.00", f"2026-{month}-10", sales)
        _tx(fin, "expense", "900.00", f"2026-{month}-20", supplies)
    _tx(fin, "expense", "300.00", "2026-03-25", misc)
    _tx(fin, "income", "5000.00", "2026-02-01", loan_in, bank)
    _tx(fin, "expense", "2000.00", "2026-03-28", equipment, bank)
    _tx(fin, "expense", "800.00", "2026-04-15", withdrawals)

    debt = fin.ok(
        "POST",
        "/debts",
        {
            "creditor": "Banco Fictício",
            "kind": "loan",
            "principal_amount": "5000.00",
            "contracted_on": "2026-02-01",
            "installments_count": 10,
            "schedule": {"installment_amount": "500.00", "first_due_on": "2026-03-01"},
        },
        201,
    )
    installments = [
        t for t in fin.ok("GET", "/payables?limit=50")["items"] if t["debt_id"] == debt["id"]
    ]
    _settle(fin, "payables", installments[0]["id"], "2026-03-01", bank)  # em dia
    _settle(fin, "payables", installments[1]["id"], "2026-04-06", bank)  # 5 dias de atraso

    received = fin.title("receivables", "1000.00", "2026-03-15", category_id=sales)
    _settle(fin, "receivables", received["id"], "2026-03-20", fin.account_id)  # 5 dias
    fin.title("receivables", "600.00", "2026-04-10")  # nunca recebida

    fin.ok(
        "POST",
        "/transfers",
        {
            "from_cash_account_id": fin.account_id,
            "to_cash_account_id": bank,
            "amount": "1000.00",
            "occurred_on": "2026-04-28",
        },
        201,
    )
    return {"bank": bank, "misc": misc}


def _by_code(items: list[dict[str, Any]]) -> dict[str, dict[str, Any]]:
    return {item["code"]: item for item in items}


def _values(items: list[dict[str, Any]]) -> dict[str, str | None]:
    return {item["code"]: item["value"] for item in items}


def test_period_indicators_match_hand_calculation(fin: FinancialScenario) -> None:
    _quarter(fin)
    body = fin.ok("GET", f"/analytics/summary{PERIOD}")

    assert body["analyzed_period"] == {"start": "2026-02-01", "end": "2026-04-30", "days": 89}
    assert _values(body["period"]) == {
        "operating_income": "10000.00",
        "operating_expenses": "6000.00",
        "fixed_expenses": "3000.00",
        "variable_expenses": "2700.00",
        "unclassified_expenses": "300.00",
        "operating_result": "4000.00",
        "operating_margin": "0.4000",  # 4.000 / 10.000
        "contribution_margin_ratio": "0.7300",  # (10.000 - 2.700) / 10.000
        "break_even_revenue": "1369.86",  # (3.000 / 3 meses) / 0,73
        "break_even_revenue_with_debt": "1826.48",  # ((3.000 + 1.000) / 3) / 0,73
        "investing_net": "-2000.00",
        "financing_net": "4000.00",
        "owner_net": "-800.00",
        "net_cash_flow": "5200.00",
        "debt_service_ratio": "0.1000",  # 1.000 / 10.000
        "receivables_average_delay_days": "5.0",
        "payables_average_delay_days": "2.5",  # (500 x 0 + 500 x 5) / 1.000
        "receivables_default_rate": "0.3750",  # 600 não recebidos / 1.600 vencidos
        "closing_balance": "6700.00",
    }


def test_position_of_today(fin: FinancialScenario) -> None:
    _quarter(fin)
    position = _by_code(fin.ok("GET", f"/analytics/summary{PERIOD}")["position"])

    assert position["cash_balance"]["value"] == "6700.00"
    # Saídas do período: 6.000 operacionais + 1.000 de dívidas, em 89 dias.
    # 7.000 / 89 = 78,65 por dia -> 6.700 / 78,6517 = 85,2 dias.
    assert position["days_of_cash"]["value"] == "85.2"
    assert position["days_of_cash"]["details"]["daily_outflow"] == "78.65"
    assert position["receivables_open"]["value"] == "600.00"
    assert position["receivables_overdue"]["details"]["count"] == "1"
    # Oito parcelas de 500 em aberto, todas vencidas até dez/2026.
    assert position["payables_open"]["value"] == "4000.00"
    assert position["payables_overdue"]["value"] == "4000.00"
    assert position["debt_outstanding"]["value"] == "4000.00"
    assert position["debt_outstanding"]["details"]["active"] == "1"


def test_each_indicator_explains_itself(fin: FinancialScenario) -> None:
    _quarter(fin)
    body = fin.ok("GET", f"/analytics/summary{PERIOD}")
    for indicator in body["period"] + body["position"]:
        assert indicator["label"]
        assert indicator["formula"]
        assert indicator["unit"] in {"brl", "ratio", "days"}
    result = _by_code(body["period"])["operating_result"]
    assert "Não é lucro contábil" in result["limitation"]


def test_quality_warnings_mark_indicators_without_hiding_them(fin: FinancialScenario) -> None:
    _quarter(fin)
    body = fin.ok("GET", f"/analytics/summary{PERIOD}")
    issues = _by_code(body["quality"])

    # 300 de 6.000 = 5% sem fixo/variável: abaixo do limite de 20%, só ressalva.
    unclassified = issues["unclassified_expenses"]
    assert unclassified["severity"] == "warning"
    assert unclassified["details"]["share"] == "0.0500"
    margin = _by_code(body["period"])["contribution_margin_ratio"]
    assert margin["status"] == "warning"
    assert margin["value"] == "0.7300"
    assert "unclassified_expenses" in margin["issues"]
    # O último lançamento é de abril: o saldo de hoje pode estar desatualizado.
    assert issues["stale_entries"]["severity"] == "warning"
    assert _by_code(body["position"])["cash_balance"]["status"] == "warning"


def test_too_many_unclassified_expenses_block_break_even(fin: FinancialScenario) -> None:
    ids = _quarter(fin)
    _tx(fin, "expense", "1500.00", "2026-04-25", ids["misc"])  # 1.800 de 7.500 = 24%

    body = fin.ok("GET", f"/analytics/summary{PERIOD}")
    assert _by_code(body["quality"])["unclassified_expenses"]["severity"] == "blocking"
    period = _by_code(body["period"])
    for code in ("contribution_margin_ratio", "break_even_revenue"):
        assert period[code]["status"] == "unavailable"
        assert period[code]["value"] is None
        assert "24%" in period[code]["reason"]
    assert period["operating_margin"]["status"] == "ok"  # não depende de fixo/variável


def test_transfers_are_not_income_or_expense(fin: FinancialScenario) -> None:
    bank = fin.new_account("Banco", "0.00")
    fin.ok(
        "POST",
        "/transfers",
        {
            "from_cash_account_id": fin.account_id,
            "to_cash_account_id": bank,
            "amount": "700.00",
            "occurred_on": "2026-02-10",
        },
        201,
    )
    values = _values(fin.ok("GET", f"/analytics/summary{PERIOD}")["period"])
    assert values["operating_income"] == values["operating_expenses"] == "0.00"
    assert values["net_cash_flow"] == "0.00"
    assert values["closing_balance"] == "1000.00"


def test_period_before_records_is_clipped_or_blocked(fin: FinancialScenario) -> None:
    clipped = fin.ok("GET", "/analytics/summary?start=2025-12-01&end=2026-01-31")
    assert clipped["analyzed_period"]["start"] == "2026-01-01"
    assert _by_code(clipped["quality"])["period_before_tracking"]["severity"] == "info"

    before = fin.ok("GET", "/analytics/summary?start=2025-10-01&end=2025-12-31")
    assert before["analyzed_period"] is None
    assert _by_code(before["quality"])["period_without_data"]["severity"] == "blocking"
    assert all(i["status"] == "unavailable" for i in before["period"])


def test_short_history_blocks_monthly_extrapolation(fin: FinancialScenario) -> None:
    _tx(fin, "expense", "1000.00", "2026-01-05", fin.expense_category_id)
    _tx(fin, "income", "3000.00", "2026-01-08", fin.income_category_id)

    body = fin.ok("GET", "/analytics/summary?start=2026-01-01&end=2026-01-10")
    period = _by_code(body["period"])
    # Um aluguel em 10 dias viraria três aluguéis por mês: melhor não calcular.
    assert period["break_even_revenue"]["status"] == "unavailable"
    assert _by_code(body["position"])["days_of_cash"]["status"] == "unavailable"
    assert period["operating_margin"]["status"] == "warning"
    assert period["operating_result"]["status"] == "ok"


def test_empty_months_are_flagged(fin: FinancialScenario) -> None:
    _tx(fin, "income", "3000.00", "2026-02-10", fin.income_category_id)
    _tx(fin, "income", "3000.00", "2026-04-10", fin.income_category_id)

    issues = _by_code(fin.ok("GET", f"/analytics/summary{PERIOD}")["quality"])
    assert issues["months_without_entries"]["details"]["months"] == "03/2026"


def test_negative_physical_cash_is_flagged(fin: FinancialScenario) -> None:
    _tx(fin, "expense", "1500.00", "2026-02-05", fin.expense_category_id)
    _tx(fin, "income", "2000.00", "2026-02-10", fin.income_category_id)

    issues = _by_code(fin.ok("GET", f"/analytics/summary{PERIOD}")["quality"])
    # O saldo final é positivo, mas no dia 05/02 o caixa físico ficou em -500.
    assert issues["negative_physical_cash"]["details"]["account"] == "Caixa"


def test_company_without_accounts_gets_guidance_not_zeros(fin: FinancialScenario) -> None:
    company = factories.make_company(fin.db, "Empresa Nova Fictícia")
    factories.add_member(fin.db, company, fin.owner.user, MembershipRole.OWNER)
    url = f"/api/v1/companies/{company.id}/analytics/summary"
    body = fin.client.get(url, headers=fin.owner.headers).json()

    assert _by_code(body["quality"])["no_cash_accounts"]["severity"] == "blocking"
    assert _by_code(body["position"])["cash_balance"]["status"] == "unavailable"
    # Contas a receber não dependem de conta de caixa: continuam calculadas.
    assert _by_code(body["position"])["receivables_open"]["value"] == "0.00"


@pytest.mark.parametrize(
    ("query", "message"),
    [
        ("?start=2026-03-01&end=2026-02-01", "anterior ao fim"),
        ("?end=2099-01-01", "futuro"),
        ("?start=2020-01-01&end=2026-01-01", "três anos"),
    ],
)
def test_invalid_periods_are_rejected(fin: FinancialScenario, query: str, message: str) -> None:
    response = fin.call("GET", f"/analytics/summary{query}")
    assert response.status_code == 422
    assert message in response.json()["detail"]


# --- Série mensal e categorias --------------------------------------------------------


def test_monthly_series_with_closing_balances(fin: FinancialScenario) -> None:
    _quarter(fin)
    body = fin.ok("GET", "/analytics/monthly?start=2026-01-01&end=2026-04-30")
    months = {m["month"]: m for m in body["months"]}

    assert list(months) == ["2026-01-01", "2026-02-01", "2026-03-01", "2026-04-01"]
    # jan: 1.000 + 500 | fev: + 3.000 - 1.900 + 5.000 | mar: + 4.000 - 2.200 - 500 - 2.000
    # abr: + 3.000 - 1.900 - 500 - 800
    assert [m["closing_balance"] for m in months.values()] == [
        "1500.00",
        "7600.00",
        "6900.00",
        "6700.00",
    ]
    assert months["2026-03-01"]["operating_income"] == "4000.00"
    assert months["2026-03-01"]["investing_net"] == "-2000.00"
    assert months["2026-04-01"]["owner_net"] == "-800.00"
    assert not any(m["partial"] for m in months.values())


def test_monthly_default_covers_twelve_months_up_to_today(fin: FinancialScenario) -> None:
    months = fin.ok("GET", "/analytics/monthly")["months"]
    # A conta abre em 01/01/2026: o recorte começa lá, nunca antes.
    assert months[0]["start"] >= "2026-01-01"
    assert 1 <= len(months) <= 12
    assert months[-1]["end"] == _days_ago(0)


def test_category_breakdown(fin: FinancialScenario) -> None:
    _quarter(fin)
    rows = fin.ok("GET", f"/analytics/categories{PERIOD}")["categories"]
    operating = [
        (r["name"], r["total"], r["share"])
        for r in rows
        if r["kind"] == "expense" and r["activity"] == "operating"
    ]
    assert operating == [
        ("Aluguel", "3000.00", "0.5000"),
        ("Insumos", "2700.00", "0.4500"),
        ("Diversos", "300.00", "0.0500"),
    ]
    # Parcelas sem categoria contam como dívida, não como despesa operacional.
    financing = [r for r in rows if r["kind"] == "expense" and r["activity"] == "financing"]
    assert [(r["name"], r["total"]) for r in financing] == [("Sem categoria", "1000.00")]


# --- Parâmetros -----------------------------------------------------------------------

_PARAMS = {
    "min_cash_reserve_days": 30,
    "target_operating_margin": "0.15",
    "max_debt_service_ratio": "0.3",
}


def test_parameters_start_undefined_and_are_replaced(fin: FinancialScenario) -> None:
    empty = fin.ok("GET", "/analytics/parameters")
    assert empty == {
        "min_cash_reserve_days": None,
        "target_operating_margin": None,
        "max_debt_service_ratio": None,
        "updated_at": None,
    }
    saved = fin.ok("PUT", "/analytics/parameters", _PARAMS)
    assert saved["target_operating_margin"] == "0.1500"
    assert saved["max_debt_service_ratio"] == "0.3000"
    assert saved["updated_at"] is not None

    cleared = fin.ok("PUT", "/analytics/parameters", _PARAMS | {"min_cash_reserve_days": None})
    assert cleared["min_cash_reserve_days"] is None


def test_parameters_are_audited_only_when_changed(fin: FinancialScenario) -> None:
    fin.ok("PUT", "/analytics/parameters", _PARAMS)
    fin.ok("PUT", "/analytics/parameters", _PARAMS | {"target_operating_margin": "0.1500"})
    fin.ok("PUT", "/analytics/parameters", _PARAMS | {"min_cash_reserve_days": 45})

    logs = fin.db.scalars(
        select(AuditLog)
        .where(AuditLog.entity_type == "financial_parameters")
        .order_by(AuditLog.created_at)
    ).all()
    assert [log.action.value for log in logs] == ["create", "update"]
    # O segundo PUT ("0.1500" = "0.15") não muda nada e não gera registro.
    assert logs[1].changes == {"min_cash_reserve_days": {"de": 30, "para": 45}}


@pytest.mark.parametrize(
    "body",
    [
        {"min_cash_reserve_days": 30, "target_operating_margin": "0.15"},  # campo faltando
        _PARAMS | {"min_cash_reserve_days": 400},
        _PARAMS | {"target_operating_margin": "1.5"},
        _PARAMS | {"max_debt_service_ratio": "-0.1"},
        _PARAMS | {"max_debt_service_ratio": "0.12345"},
    ],
)
def test_invalid_parameters_are_rejected(fin: FinancialScenario, body: dict[str, Any]) -> None:
    assert fin.call("PUT", "/analytics/parameters", body).status_code == 422


@pytest.mark.parametrize(
    ("role", "status"),
    [(MembershipRole.VIEWER, 403), (MembershipRole.MEMBER, 403), (MembershipRole.ADMIN, 200)],
)
def test_only_admins_change_parameters(
    fin: FinancialScenario, role: MembershipRole, status: int
) -> None:
    user = fin.member(role)
    assert fin.call("GET", "/analytics/parameters", as_user=user).status_code == 200
    assert fin.call("GET", "/analytics/summary", as_user=user).status_code == 200
    assert fin.call("PUT", "/analytics/parameters", _PARAMS, as_user=user).status_code == status


# --- Alertas (sobre os últimos 90 dias, relativos a hoje) -----------------------------


def _days_ago(days: int) -> str:
    today = datetime.now(ZoneInfo("America/Sao_Paulo")).date()
    return (today - timedelta(days=days)).isoformat()


def _alerts(fin: FinancialScenario) -> dict[str, Any]:
    body: dict[str, Any] = fin.ok("GET", "/analytics/alerts")
    return body


def _codes(body: dict[str, Any]) -> list[str]:
    return [a["code"] for a in body["alerts"]]


def test_without_parameters_only_facts_are_alerted(fin: FinancialScenario) -> None:
    _tx(fin, "income", "1000.00", _days_ago(60), fin.income_category_id)
    _tx(fin, "expense", "2000.00", _days_ago(30), fin.expense_category_id)

    body = _alerts(fin)
    # Saldo de hoje: 1.000 + 1.000 - 2.000 = 0, e o dia a dia consome 1.000 / 90 por dia:
    # a projeção (que também não depende de parâmetro) avisa que fica negativo amanhã.
    assert _codes(body) == ["projected_negative_balance", "operating_loss"]
    assert body["alerts"][0]["severity"] == "critical"
    assert body["missing_parameters"] == [
        "max_debt_service_ratio",
        "min_cash_reserve_days",
        "target_operating_margin",
    ]
    skipped = {n["code"] for n in body["not_evaluated"]}
    assert {"cash_reserve_below_target", "debt_service_above_limit"} <= skipped


def test_reserve_below_target_shows_the_gap(fin: FinancialScenario) -> None:
    fin.ok("PUT", "/analytics/parameters", _PARAMS)
    _tx(fin, "income", "1000.00", _days_ago(60), fin.income_category_id)
    _tx(fin, "expense", "1900.00", _days_ago(30), fin.expense_category_id)
    # Saldo: 1.000 + 1.000 - 1.900 = 100. Saídas: 1.900 em 90 dias = 21,11 por dia.
    # Cobre 100 / 21,11 = 4,7 dias; a meta de 30 dias pede 633,30 -> faltam 533,30.

    body = _alerts(fin)
    assert body["missing_parameters"] == []
    reserve = next(a for a in body["alerts"] if a["code"] == "cash_reserve_below_target")
    assert reserve["evidence"]["days_of_cash"] == "4.7"
    assert reserve["evidence"]["gap"] == "533.30"
    assert "R$ 533,30" in reserve["message"]
    # Prejuízo já alertado: o alerta de margem não se repete.
    assert "operating_loss" in _codes(body)
    assert "margin_below_target" not in _codes(body)


def test_negative_balance_is_critical_and_comes_first(fin: FinancialScenario) -> None:
    fin.ok("PUT", "/analytics/parameters", _PARAMS)
    _tx(fin, "expense", "1500.00", _days_ago(10), fin.expense_category_id)

    body = _alerts(fin)
    assert body["alerts"][0]["code"] == "negative_cash_balance"
    assert body["alerts"][0]["severity"] == "critical"
    assert "R$ 500,00" in body["alerts"][0]["message"]
    assert "cash_reserve_below_target" not in _codes(body)


def test_withdrawals_debt_and_overdue_alerts(fin: FinancialScenario) -> None:
    fin.ok("PUT", "/analytics/parameters", _PARAMS | {"max_debt_service_ratio": "0.1"})
    owner = _category(fin, "Retiradas", "expense", activity="owner")
    debt = _category(fin, "Pagamento de empréstimos", "expense", activity="financing")
    _tx(fin, "income", "3000.00", _days_ago(20), fin.income_category_id)
    _tx(fin, "expense", "1000.00", _days_ago(19), fin.expense_category_id)
    _tx(fin, "expense", "2500.00", _days_ago(18), owner)
    _tx(fin, "expense", "500.00", _days_ago(17), debt)
    fin.ok(
        "POST",
        "/payables",
        {"description": "Fornecedor fictício", "amount": "100.00", "due_on": _days_ago(3)},
        201,
    )

    alerts = {a["code"]: a for a in _alerts(fin)["alerts"]}
    # Resultado operacional 2.000; retiradas 2.500.
    assert alerts["withdrawals_exceed_result"]["evidence"] == {
        "owner_withdrawals": "2500.00",
        "operating_result": "2000.00",
    }
    # 500 / 3.000 = 16,7% contra limite de 10%.
    assert alerts["debt_service_above_limit"]["evidence"]["debt_service_ratio"] == "0.1667"
    assert alerts["overdue_payables"]["evidence"] == {"amount": "100.00", "count": "1"}
    # Margem 66,7% acima da meta de 15%: sem alerta.
    assert "margin_below_target" not in alerts


def test_viewer_sees_alerts(fin: FinancialScenario) -> None:
    viewer = fin.member(MembershipRole.VIEWER)
    assert fin.call("GET", "/analytics/alerts", as_user=viewer).status_code == 200


def test_money_never_travels_as_float(fin: FinancialScenario) -> None:
    _quarter(fin)
    body = fin.ok("GET", f"/analytics/summary{PERIOD}")
    for indicator in body["period"] + body["position"]:
        assert indicator["value"] is None or isinstance(indicator["value"], str)
    assert Decimal(_by_code(body["period"])["operating_result"]["value"]) == Decimal("4000")
