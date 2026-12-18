"""Sugestões calculadas, sem banco nem API. Números fictícios, conferidos à mão.

Cenário base (trimestre jan-mar/2026, 3 meses exatos, 90 dias):
entradas 12.000, fixas 4.500, variáveis 3.600 -> por mês: 4.000 / 1.500 / 1.200.
Margem de contribuição = (12.000 - 3.600) / 12.000 = 70%. Resultado = 3.900 (1.300/mês).
"""

import inspect
import uuid
from dataclasses import replace
from datetime import timedelta
from decimal import Decimal

from app.modules.advisor.rules import RULES, AdviceFacts, Priority, Suggestion, advise
from app.modules.analytics import alerts
from app.modules.analytics.alerts import ParameterValues, evaluate
from app.modules.analytics.data import OpenPayable
from app.modules.analytics.facts import FlowTotals, TitlePosition
from app.modules.analytics.indicators import Status, summarize
from app.modules.analytics.projection import Point, Projection
from tests.test_analytics_units import FLOWS, TODAY, _period, _position

D = Decimal


def _advise(
    flows: FlowTotals = FLOWS,
    params: ParameterValues | None = None,
    projection: Projection | None = None,
    payables: tuple[OpenPayable, ...] = (),
    **position: object,
) -> dict[str, Suggestion]:
    summary = summarize(_period(flows), _position(**position))  # type: ignore[arg-type]
    report = evaluate(summary, params or ParameterValues(), projection)
    return {s.alert_code: s for s in advise(AdviceFacts(report, payables))}


def test_reserve_gap_split_in_three_months_or_extra_sales() -> None:
    # Saídas 8.100 em 90 dias = 90/dia. Meta de 90 dias = 8.100; saldo 5.000; faltam 3.100.
    s = _advise(params=ParameterValues(min_cash_reserve_days=90))["cash_reserve_below_target"]
    assert s.code == "build_cash_reserve"
    assert s.figures["gap"] == "3100.00"
    assert s.figures["per_month"] == "1033.33"  # 3.100 / 3
    assert s.figures["extra_sales_per_month"] == "1476.19"  # 1.033,33 / 0,70
    assert "R$ 1.033,33 por mês durante 3 meses" in s.actions[0]
    assert "R$ 70,00 no caixa" in s.actions[1]
    assert len(s.actions) == 2  # sem retiradas, sem a opção de reduzi-las


def test_reserve_option_to_cut_withdrawals() -> None:
    flows = replace(FLOWS, owner_outflows=D("900.00"))  # 300/mês
    s = _advise(flows, ParameterValues(min_cash_reserve_days=90))["cash_reserve_below_target"]
    # Saídas para a reserva não mudam (retirada não é saída operacional): faltam 3.100.
    # 300/mês não chega aos 1.033,33/mês: suspender cobre 300 / 1.033,33 = 29,0%.
    assert "suspender as retiradas dos sócios por 3 meses" in s.actions[2]
    assert "cobre 29,0% do necessário" in s.actions[2]

    flows = replace(FLOWS, owner_outflows=D("6000.00"))  # 2.000/mês
    s = _advise(flows, ParameterValues(min_cash_reserve_days=90))["cash_reserve_below_target"]
    assert "reduzir as retiradas dos sócios em R$ 1.033,33 por mês" in s.actions[2]


def test_operating_loss_break_even_sales_or_cut() -> None:
    # Entradas 6.000, fixas 4.500, variáveis 3.600: resultado -2.100 = -700/mês.
    # Margem de contribuição (6.000 - 3.600) / 6.000 = 40% -> vender 700 / 0,4 = 1.750 a mais.
    flows = replace(FLOWS, operating_income=D("6000.00"))
    s = _advise(flows)["operating_loss"]
    assert s.figures["monthly_deficit"] == "700.00"
    assert s.figures["extra_sales_per_month"] == "1750.00"
    # Conferência: 3.750 x 40% = 1.500 = custos fixos do mês.
    assert "chegando a R$ 3.750,00 (hoje: R$ 2.000,00)" in s.actions[0]
    assert "cortar R$ 700,00 por mês" in s.actions[1]


def test_negative_contribution_does_not_suggest_selling_more() -> None:
    flows = replace(FLOWS, operating_income=D("3000.00"))  # vende abaixo do custo variável
    s = _advise(flows)["operating_loss"]
    assert "vender mais aumenta o prejuízo" in s.actions[0]
    assert "extra_sales_per_month" not in s.figures


def test_margin_target_by_cost_cut_or_volume() -> None:
    # Margem 32,5%, meta 40%: cortar 7,5% x 4.000 = 300/mês.
    # Volume: 1.500 / (0,70 - 0,40) = 5.000/mês -> 5.000 x 0,7 - 1.500 = 2.000 = 40%.
    params = ParameterValues(target_operating_margin=D("0.40"))
    s = _advise(params=params)["margin_below_target"]
    assert s.figures["cost_cut_per_month"] == "300.00"
    assert s.figures["required_sales_per_month"] == "5000.00"
    assert "Reduzir custos em R$ 300,00 por mês" in s.actions[0]


def test_margin_target_above_contribution_cannot_come_from_volume() -> None:
    s = _advise(params=ParameterValues(target_operating_margin=D("0.75")))["margin_below_target"]
    assert "required_sales_per_month" not in s.figures
    assert "Só aumentar as vendas não alcança a meta" in s.actions[1]


def test_debt_service_excess_per_month() -> None:
    # Parcelas 1.800 no trimestre = 600/mês = 15% das entradas; limite 10% -> excesso 200/mês.
    flows = replace(FLOWS, financing_outflows=D("1800.00"))
    s = _advise(flows, ParameterValues(max_debt_service_ratio=D("0.10")))[
        "debt_service_above_limit"
    ]
    assert s.figures["monthly_installments"] == "600.00"
    assert s.figures["monthly_excess"] == "200.00"
    assert "R$ 6.000,00 por mês" in s.actions[1]  # 600 / 10%


def test_withdrawals_limited_to_monthly_result() -> None:
    flows = replace(FLOWS, owner_outflows=D("6000.00"))  # 2.000/mês; resultado 1.300/mês
    s = _advise(flows)["withdrawals_exceed_result"]
    assert s.figures["sustainable_per_month"] == "1300.00"
    assert s.figures["monthly_excess"] == "700.00"


def _projection_going_negative() -> Projection:
    """Fica negativo no dia 5 (-400) e chega a -900 no dia 10."""
    balances = {1: "300", 5: "-400", 10: "-900", 30: "-200"}
    points = [
        Point(TODAY + timedelta(days=d), D(0), D(0), D(0), D(b), None, None)
        for d, b in balances.items()
    ]
    return Projection(
        as_of=TODAY,
        horizon_days=30,
        status=Status.OK,
        reason=None,
        issues=[],
        starting_balance=D("500"),
        points=points,
    )


def _payable(description: str, amount: str, offset: int, installment: bool = False) -> OpenPayable:
    return OpenPayable(
        uuid.uuid4(), description, None, TODAY + timedelta(days=offset), D(amount), installment
    )


def test_projected_shortfall_lists_payables_to_renegotiate() -> None:
    payables = (
        _payable("Fornecedor A", "500.00", 3),
        _payable("Parcela do empréstimo", "700.00", 8, installment=True),
        _payable("Fornecedor C", "300.00", 9),
        _payable("Fornecedor D", "1000.00", 20),  # vence depois do pior dia: não ajuda
    )
    by_alert = _advise(
        projection=_projection_going_negative(),
        payables=payables,
        receivables=TitlePosition(overdue_amount=D("450.00"), overdue_count=2),
    )
    s = by_alert["projected_negative_balance"]
    assert s.priority is Priority.HIGH
    assert s.figures["shortfall"] == "900.00"
    assert s.figures["deadline"] == (TODAY + timedelta(days=5)).isoformat()
    assert "cobre 50,0% da falta" in s.actions[0]  # 450 de 900 vencidos para cobrar
    # Fornecedores primeiro, maiores primeiro, até cobrir 900: 500 + 300 + 700.
    renegotiate = s.actions[1]
    assert renegotiate.index("Fornecedor A") < renegotiate.index("Fornecedor C")
    assert renegotiate.index("Fornecedor C") < renegotiate.index("Parcela do empréstimo")
    assert "Fornecedor D" not in renegotiate
    assert "falar com o credor" in renegotiate
    assert s.figures["renegotiable_payables"] == "1500.00"
    assert "cobre toda a falta" in renegotiate
    assert by_alert["overdue_receivables"].code == "collect_receivables"


def test_negative_balance_today_is_first() -> None:
    suggestions = advise(
        AdviceFacts(
            evaluate(
                summarize(
                    _period(FLOWS),
                    _position(
                        "-250.00",
                        payables=TitlePosition(overdue_amount=D("80.00"), overdue_count=1),
                    ),
                ),
                ParameterValues(),
            ),
            (),
        )
    )
    assert [s.code for s in suggestions] == ["cover_cash_shortfall", "settle_overdue_payables"]
    assert suggestions[0].figures["shortfall"] == "250.00"
    assert suggestions[1].priority is Priority.LOW


def test_every_rule_returns_its_alert_code() -> None:
    # Os códigos de RULES são os mesmos dos alertas: um nome errado deixaria um alerta
    # sem sugestão, em silêncio.
    expected = {
        "negative_cash_balance",
        "projected_negative_balance",
        "cash_reserve_below_target",
        "projected_below_reserve",
        "operating_loss",
        "margin_below_target",
        "debt_service_above_limit",
        "withdrawals_exceed_result",
        "overdue_receivables",
        "overdue_payables",
    }
    source = inspect.getsource(alerts)
    assert set(RULES) == expected
    assert all(f'"{code}"' in source for code in expected)
