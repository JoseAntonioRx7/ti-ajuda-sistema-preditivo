"""Projeção de caixa pela API. Datas relativas a hoje (fuso da empresa); dados fictícios.

O cenário base (Caixa com R$ 1.000 desde 01/01/2026) recebe:
- aluguel de R$ 900 pago há 10 dias -> saldo de hoje R$ 100;
  dia a dia nos últimos 90 dias: -900 / 90 = -10 por dia;
- conta a receber de R$ 300 vencendo em 2 dias (sem histórico de atraso -> no vencimento);
- conta a pagar de R$ 500 vencendo em 5 dias.

    dia 1: 100 - 10 = 90        dia 2: 90 - 10 + 300 = 380
    dia 5: 380 - 3 x 10 - 500 = -150 (primeiro dia negativo)
    dia 30: -150 - 25 x 10 = -400 (menor saldo)
"""

from datetime import datetime, timedelta
from decimal import Decimal
from typing import Any
from zoneinfo import ZoneInfo

from app.modules.companies.models import MembershipRole
from tests import factories
from tests.financial_api import FinancialScenario


def _day(offset: int) -> str:
    today = datetime.now(ZoneInfo("America/Sao_Paulo")).date()
    return (today + timedelta(days=offset)).isoformat()


def _tx(fin: FinancialScenario, kind: str, amount: str, offset: int, category: str) -> None:
    fin.ok(
        "POST",
        "/transactions",
        {
            "kind": kind,
            "amount": amount,
            "occurred_on": _day(offset),
            "cash_account_id": fin.account_id,
            "category_id": category,
            "description": "Lançamento fictício",
        },
        201,
    )


def _projection(fin: FinancialScenario, horizon: int = 30) -> dict[str, Any]:
    body: dict[str, Any] = fin.ok("GET", f"/analytics/projection?horizon_days={horizon}")
    return body


def test_projection_matches_hand_calculation(fin: FinancialScenario) -> None:
    _tx(fin, "expense", "900.00", -10, fin.expense_category_id)
    fin.title("receivables", "300.00", _day(2))
    fin.title("payables", "500.00", _day(5))

    body = _projection(fin)
    balances = {p["date"]: p["balance"] for p in body["points"]}

    assert body["status"] == "ok"
    assert body["starting_balance"] == "100.00"
    assert body["baseline_daily_income"] == "0.00"
    assert body["baseline_daily_expense"] == "10.00"
    assert balances[_day(1)] == "90.00"
    assert balances[_day(2)] == "380.00"
    assert balances[_day(5)] == "-150.00"
    assert body["ending_balance"] == balances[_day(30)] == "-400.00"
    assert body["first_negative_on"] == _day(5)
    assert (body["lowest_on"], body["lowest_balance"]) == (_day(30), "-400.00")
    assert (body["scheduled_inflows"], body["scheduled_outflows"]) == ("300.00", "500.00")
    assert len(body["points"]) == 30
    assert body["assumptions"]
    assert "no_receivables_history" in {q["code"] for q in body["quality"]}


def test_error_band_measured_on_company_history(fin: FinancialScenario) -> None:
    _tx(fin, "expense", "900.00", -10, fin.expense_category_id)
    accuracy = _projection(fin)["accuracy"]

    # Só o corte mais recente (há 30 dias) erra: previu 0 e aconteceram -900.
    n = accuracy["backtests"]
    assert n >= 3
    expected = (Decimal("900") / n).quantize(Decimal("0.01"))
    assert Decimal(accuracy["mean_absolute_error"]) == expected
    assert Decimal(accuracy["mean_error"]) == -expected  # a média foi otimista


def test_title_settlements_and_non_operating_flows_are_not_daily_baseline(
    fin: FinancialScenario,
) -> None:
    owner = fin.ok(
        "POST", "/categories", {"name": "Retiradas", "kind": "expense", "activity": "owner"}, 201
    )["id"]
    _tx(fin, "expense", "400.00", -12, owner)
    # Com categoria operacional: só o vínculo com o título a tira do "dia a dia".
    received = fin.title("receivables", "2000.00", _day(-20), category_id=fin.income_category_id)
    fin.ok(
        "POST",
        f"/receivables/{received['id']}/settle",
        {"cash_account_id": fin.account_id, "occurred_on": _day(-18)},
    )
    fin.title("receivables", "100.00", _day(3))

    body = _projection(fin)
    # A liquidação já tem seu futuro nas contas a receber; a retirada é decisão do sócio.
    assert body["baseline_daily_income"] == body["baseline_daily_expense"] == "0.00"
    # Recebida 2 dias depois do vencimento: o próximo recebível é projetado com +2 dias.
    assert body["receivables_delay_days"] == 2
    arrival = next(p for p in body["points"] if p["scheduled_inflows"] != "0.00")
    assert arrival["date"] == _day(5)


def test_overdue_receivables_are_left_out(fin: FinancialScenario) -> None:
    fin.title("receivables", "750.00", _day(-3))
    _tx(fin, "income", "10.00", -1, fin.income_category_id)
    body = _projection(fin)
    assert body["scheduled_inflows"] == "0.00"
    excluded = next(q for q in body["quality"] if q["code"] == "overdue_receivables_excluded")
    assert excluded["details"] == {"count": "1", "amount": "750.00"}


def test_short_history_is_unavailable(fin: FinancialScenario) -> None:
    company = factories.make_company(fin.db, "Empresa Nova Fictícia")
    factories.add_member(fin.db, company, fin.owner.user, MembershipRole.OWNER)
    url = f"/api/v1/companies/{company.id}/cash-accounts"
    account = {
        "name": "Caixa",
        "kind": "cash",
        "opening_balance": "50.00",
        "opening_balance_on": _day(-5),
    }
    assert fin.client.post(url, json=account, headers=fin.owner.headers).status_code == 201

    response = fin.client.get(
        f"/api/v1/companies/{company.id}/analytics/projection", headers=fin.owner.headers
    )
    body = response.json()
    assert response.status_code == 200
    assert body["status"] == "unavailable"
    assert body["points"] == []
    assert "30 dias" in body["reason"]


def test_horizon_must_be_30_60_or_90(fin: FinancialScenario) -> None:
    assert fin.call("GET", "/analytics/projection?horizon_days=45").status_code == 422
    assert len(_projection(fin, 60)["points"]) == 60
    assert len(_projection(fin, 90)["points"]) == 90


def test_viewer_reads_projection(fin: FinancialScenario) -> None:
    viewer = fin.member(MembershipRole.VIEWER)
    assert fin.call("GET", "/analytics/projection", as_user=viewer).status_code == 200


def test_alerts_include_projection(fin: FinancialScenario) -> None:
    _tx(fin, "expense", "900.00", -10, fin.expense_category_id)
    fin.title("payables", "500.00", _day(5))

    alerts = {a["code"]: a for a in fin.ok("GET", "/analytics/alerts")["alerts"]}
    projected = alerts["projected_negative_balance"]
    assert projected["severity"] == "critical"
    # 100 - 5 x 10 - 500 = -450 no dia 5.
    assert projected["evidence"]["first_negative_on"] == _day(5)
