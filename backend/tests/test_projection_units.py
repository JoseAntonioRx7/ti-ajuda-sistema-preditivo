"""Projeção de caixa: cálculo puro, com números fictícios conferidos à mão."""

import uuid
from dataclasses import replace
from datetime import date, timedelta
from decimal import Decimal

import pytest

from app.modules.analytics.alerts import ParameterValues, evaluate
from app.modules.analytics.facts import (
    DebtPosition,
    FlowTotals,
    PeriodFacts,
    PositionFacts,
    ReceivablesDue,
    TitleDelay,
    TitlePosition,
)
from app.modules.analytics.indicators import Status, Summary, summarize
from app.modules.analytics.periods import Period
from app.modules.analytics.projection import (
    DailyFlow,
    ProjectionFacts,
    ScheduledItem,
    backtest,
    project,
)
from app.modules.analytics.quality import Severity
from app.modules.financial.models import EntryKind

D = Decimal
TODAY = date(2026, 6, 30)
INCOME, EXPENSE = EntryKind.INCOME, EntryKind.EXPENSE


def _day(offset: int) -> date:
    return TODAY + timedelta(days=offset)


def _steady(start: date, income: str = "100.00", expense: str = "50.00") -> tuple[DailyFlow, ...]:
    """Todo dia a mesma entrada e a mesma saída: média exata em qualquer janela."""
    days = (TODAY - start).days + 1
    flows = []
    for i in range(days):
        day = start + timedelta(days=i)
        flows += [DailyFlow(day, INCOME, D(income)), DailyFlow(day, EXPENSE, D(expense))]
    return tuple(flows)


def _facts(**extra: object) -> ProjectionFacts:
    base = ProjectionFacts(
        today=TODAY,
        has_accounts=True,
        tracking_start=date(2026, 1, 1),
        starting_balance=D("1000.00"),
        last_entry_on=TODAY,
        scheduled=(),
        unscheduled=_steady(date(2026, 1, 1)),
        receivables_delay_days=None,
    )
    return replace(base, **extra)  # type: ignore[arg-type]


def test_projection_matches_hand_calculation() -> None:
    facts = _facts(
        scheduled=(
            ScheduledItem(EXPENSE, date(2026, 6, 25), D("300.00")),  # vencida: sai amanhã
            ScheduledItem(INCOME, date(2026, 7, 5), D("600.00")),  # + 3 dias de atraso
            ScheduledItem(EXPENSE, date(2026, 7, 10), D("2000.00")),
            ScheduledItem(INCOME, date(2026, 6, 20), D("400.00")),  # vencida: não entra
            ScheduledItem(EXPENSE, date(2026, 9, 1), D("999.00")),  # fora do horizonte
        ),
        receivables_delay_days=D("2.6"),  # arredonda para 3 dias
    )
    projection = project(facts, 30)
    balances = {p.day: p.balance for p in projection.points}

    # Dia a dia: +100 - 50 = +50 por dia.
    assert projection.baseline_daily_income == D("100.00")
    assert projection.baseline_daily_expense == D("50.00")
    assert balances[_day(1)] == D("750.00")  # 1.000 + 50 - 300
    assert balances[_day(7)] == D("1050.00")
    assert balances[_day(8)] == D("1700.00")  # recebível de 05/07 chega em 08/07
    assert balances[_day(10)] == D("-200.00")  # 1.750 + 50 - 2.000
    assert balances[_day(30)] == D("800.00")
    assert projection.first_negative_on == date(2026, 7, 10)
    assert projection.lowest is not None
    assert (projection.lowest.day, projection.lowest.balance) == (date(2026, 7, 10), D("-200.00"))
    assert projection.scheduled_inflows == D("600.00")
    assert projection.scheduled_outflows == D("2300.00")
    assert projection.receivables_delay_days == 3
    excluded = next(i for i in projection.issues if i.code == "overdue_receivables_excluded")
    assert excluded.details == {"count": "1", "amount": "400.00"}


def test_steady_history_has_zero_error() -> None:
    # Cortes a cada 30 dias, de 31/05 para trás, enquanto a janela tiver 30+ dias:
    # 31/05, 01/05, 01/04, 02/03 e 31/01 (janela de 01/01 a 31/01).
    accuracy = backtest(_facts(), 30)
    assert accuracy.backtests == 5
    assert accuracy.mean_absolute_error == D("0.00")
    projection = project(_facts(), 30)
    assert all(p.low == p.balance == p.high for p in projection.points)


def test_error_band_comes_from_backtesting() -> None:
    # Registros desde 140 dias atrás; uma única saída de 900 há 15 dias.
    # Corte 1 (há 30 dias): média 0, realizado -900 -> erro -900.
    # Cortes 2 e 3 (há 60 e 90 dias): média 0, realizado 0 -> erro 0.
    facts = _facts(
        tracking_start=_day(-140),
        unscheduled=(DailyFlow(_day(-15), EXPENSE, D("900.00")),),
    )
    accuracy = backtest(facts, 30)
    assert (accuracy.backtests, accuracy.mean_absolute_error, accuracy.mean_error) == (
        3,
        D("300.00"),
        D("-300.00"),
    )
    # Hoje: -900 em 90 dias = -10 por dia. Margem cresce até 300 no dia 30.
    points = project(facts, 30).points
    middle, last = points[14], points[-1]
    assert (middle.balance, middle.low, middle.high) == (D("850.00"), D("700.00"), D("1000.00"))
    assert (last.balance, last.low, last.high) == (D("700.00"), D("400.00"), D("1000.00"))


def test_without_three_backtests_there_is_no_band() -> None:
    projection = project(_facts(tracking_start=_day(-80), unscheduled=_steady(_day(-80))), 30)
    assert projection.accuracy.backtests < 3
    assert projection.points[0].low is None
    assert any(i.code == "accuracy_unknown" for i in projection.issues)
    assert projection.status is Status.OK  # falta de margem é informada, não bloqueia


def test_short_history_blocks_projection() -> None:
    projection = project(_facts(tracking_start=_day(-10), unscheduled=_steady(_day(-10))), 30)
    assert projection.status is Status.UNAVAILABLE
    assert projection.points == []
    assert "30 dias" in (projection.reason or "")


def test_no_accounts() -> None:
    projection = project(_facts(has_accounts=False, tracking_start=None), 30)
    assert projection.status is Status.UNAVAILABLE


def test_double_counting_is_flagged() -> None:
    rent = uuid.uuid4()
    facts = _facts(
        unscheduled=(*_steady(date(2026, 1, 1)), DailyFlow(_day(-20), EXPENSE, D("1500"), rent)),
        scheduled=(ScheduledItem(EXPENSE, _day(10), D("1500.00"), rent),),
        category_names={rent: "Aluguel"},
    )
    projection = project(facts, 30)
    issue = next(i for i in projection.issues if i.code == "possible_double_counting")
    assert issue.details == {"categories": "Aluguel"}
    assert issue.message.startswith("A categoria Aluguel tem")
    # Informação, não ressalva: vender à vista e a prazo na mesma categoria é comum.
    assert issue.severity is Severity.INFO
    assert projection.status is Status.OK


def test_early_payers_do_not_move_receivables_earlier() -> None:
    facts = _facts(
        scheduled=(ScheduledItem(INCOME, _day(10), D("100.00")),),
        receivables_delay_days=D("-4.0"),
    )
    projection = project(facts, 30)
    assert projection.receivables_delay_days == 0
    assert next(p for p in projection.points if p.scheduled_inflows).day == _day(10)


def test_reserve_amount_uses_parameter_and_outflow_pace() -> None:
    projection = project(_facts(reserve_days=20, daily_outflow=D("45.50")), 30)
    assert projection.reserve_amount == D("910.00")
    # Começa em 1.000 e sobe 50 por dia: nunca fica abaixo de 910.
    assert projection.first_below_reserve_on is None


@pytest.mark.parametrize("horizon", [0, 45, 120])
def test_only_supported_horizons(horizon: int) -> None:
    with pytest.raises(ValueError, match="Horizonte"):
        project(_facts(), horizon)


# --- Alertas da projeção --------------------------------------------------------------


def _summary(balance: str) -> Summary:
    period = Period(date(2026, 4, 2), TODAY)
    return summarize(
        PeriodFacts(
            requested=period,
            effective=period,
            tracking_start=date(2026, 1, 1),
            flows=FlowTotals(operating_income=D("9000"), fixed_expenses=D("4500")),
            months_with_entries=frozenset({date(2026, m, 1) for m in (4, 5, 6)}),
            closing_balance=D(balance),
            receivable_delay=TitleDelay(),
            payable_delay=TitleDelay(),
            receivables_due=ReceivablesDue(),
        ),
        PositionFacts(
            today=TODAY,
            has_accounts=True,
            cash_balance=D(balance),
            last_entry_on=TODAY,
            negative_cash_accounts=(),
            receivables=TitlePosition(),
            payables=TitlePosition(),
            debts=DebtPosition(),
        ),
    )


def _alerts(balance: str, due_in: int, params: ParameterValues | None = None) -> dict[str, str]:
    params = params or ParameterValues()
    facts = _facts(
        starting_balance=D(balance),
        scheduled=(ScheduledItem(EXPENSE, _day(due_in), D("5000.00")),),
        reserve_days=params.min_cash_reserve_days,
        daily_outflow=D("50.00"),  # 4.500 em 90 dias, como no resumo
    )
    report = evaluate(_summary(balance), params, project(facts, 90))
    return {a.code: a.severity.value for a in report.alerts}


def test_projected_negative_soon_is_critical() -> None:
    # 1.000 + 50/dia; conta de 5.000 no dia 20 -> negativo no dia 20.
    assert _alerts("1000.00", 20)["projected_negative_balance"] == "critical"


def test_projected_negative_later_is_warning() -> None:
    assert _alerts("1000.00", 60)["projected_negative_balance"] == "warning"


def test_no_projected_alert_when_already_negative() -> None:
    alerts = _alerts("-100.00", 20)
    assert alerts["negative_cash_balance"] == "critical"
    assert "projected_negative_balance" not in alerts


def test_projected_below_reserve() -> None:
    # Reserva de 30 dias x 50/dia = 1.500. Saldo de hoje com folga (108+ dias de caixa),
    # mas a conta de 5.000 no dia 20 derruba o saldo projetado.
    params = ParameterValues(min_cash_reserve_days=30)
    # 6.000 + 20 x 50 - 5.000 = 2.000: continua acima da reserva.
    assert "projected_below_reserve" not in _alerts("6000.00", 20, params)
    # 5.400 + 20 x 50 - 5.000 = 1.400: abaixo da reserva, sem ficar negativo.
    alerts = _alerts("5400.00", 20, params)
    assert alerts["projected_below_reserve"] == "warning"
    assert "projected_negative_balance" not in alerts
    assert "cash_reserve_below_target" not in alerts
