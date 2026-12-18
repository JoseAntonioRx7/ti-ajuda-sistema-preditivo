"""Cálculos puros dos indicadores, sem banco nem API. Números fictícios, conferidos à mão."""

from dataclasses import replace
from datetime import date
from decimal import Decimal

import pytest

from app.core.exceptions import BusinessRuleError
from app.modules.analytics.alerts import ParameterValues, evaluate
from app.modules.analytics.catalog import Code
from app.modules.analytics.facts import (
    DebtPosition,
    FlowRow,
    FlowTotals,
    PeriodFacts,
    PositionFacts,
    ReceivablesDue,
    TitleDelay,
    TitlePosition,
)
from app.modules.analytics.indicators import Status, summarize
from app.modules.analytics.periods import Period, months_between, resolve
from app.modules.analytics.quality import MAX_UNCLASSIFIED_SHARE
from app.modules.financial.models import CashFlowActivity, CostBehavior, EntryKind

D = Decimal
TODAY = date(2026, 6, 15)
QUARTER = Period(date(2026, 1, 1), date(2026, 3, 31))


def _period(flows: FlowTotals, effective: Period | None = QUARTER) -> PeriodFacts:
    return PeriodFacts(
        requested=QUARTER,
        effective=effective,
        tracking_start=date(2026, 1, 1),
        flows=flows,
        months_with_entries=frozenset({date(2026, m, 1) for m in (1, 2, 3)}),
        closing_balance=D("5000.00"),
        receivable_delay=TitleDelay(),
        payable_delay=TitleDelay(),
        receivables_due=ReceivablesDue(),
    )


def _position(balance: str = "5000.00", **extra: object) -> PositionFacts:
    base = PositionFacts(
        today=TODAY,
        has_accounts=True,
        cash_balance=D(balance),
        last_entry_on=TODAY,
        negative_cash_accounts=(),
        receivables=TitlePosition(),
        payables=TitlePosition(),
        debts=DebtPosition(),
    )
    return replace(base, **extra)  # type: ignore[arg-type]


FLOWS = FlowTotals(
    operating_income=D("12000.00"),
    fixed_expenses=D("4500.00"),
    variable_expenses=D("3600.00"),
)


# --- Períodos -------------------------------------------------------------------------


def test_whole_months_are_counted_exactly() -> None:
    assert QUARTER.months == 3
    assert Period(date(2026, 2, 1), date(2026, 2, 28)).months == 1
    partial = Period(date(2026, 1, 10), date(2026, 2, 9))  # 31 dias
    assert partial.months == D(31) / D("30.4375")


def test_months_between_slices_partial_edges() -> None:
    slices = list(months_between(Period(date(2026, 1, 20), date(2026, 3, 5))))
    assert [(s.start, s.end) for s in slices] == [
        (date(2026, 1, 20), date(2026, 1, 31)),
        (date(2026, 2, 1), date(2026, 2, 28)),
        (date(2026, 3, 1), date(2026, 3, 5)),
    ]


def test_default_period_is_last_90_days() -> None:
    period = resolve(None, None, TODAY)
    assert period.end == TODAY
    assert period.days == 90


@pytest.mark.parametrize(
    ("start", "end"),
    [
        (date(2026, 5, 1), date(2026, 4, 1)),
        (None, date(2026, 6, 16)),
        (date(2023, 1, 1), date(2026, 6, 1)),
    ],
)
def test_invalid_periods(start: date | None, end: date) -> None:
    with pytest.raises(BusinessRuleError):
        resolve(start, end, TODAY)


# --- Classificação dos fluxos ---------------------------------------------------------


def test_flow_totals_classify_by_activity_and_behavior() -> None:
    rows = [
        FlowRow(EntryKind.INCOME, CashFlowActivity.OPERATING, None, D("100")),
        FlowRow(EntryKind.EXPENSE, CashFlowActivity.OPERATING, CostBehavior.FIXED, D("10")),
        FlowRow(EntryKind.EXPENSE, CashFlowActivity.OPERATING, CostBehavior.VARIABLE, D("20")),
        FlowRow(EntryKind.EXPENSE, CashFlowActivity.OPERATING, None, D("5")),
        FlowRow(EntryKind.INCOME, CashFlowActivity.FINANCING, None, D("1000")),
        FlowRow(EntryKind.EXPENSE, CashFlowActivity.FINANCING, None, D("50")),
        FlowRow(EntryKind.EXPENSE, CashFlowActivity.INVESTING, None, D("300")),
        FlowRow(EntryKind.INCOME, CashFlowActivity.OWNER, None, D("200")),
        FlowRow(EntryKind.EXPENSE, CashFlowActivity.OWNER, None, D("40")),
    ]
    totals = FlowTotals.of(rows)
    assert totals.operating_income == D("100")
    assert totals.operating_expenses == D("35")
    assert totals.operating_result == D("65")
    assert totals.financing_inflows == D("1000")
    assert totals.financing_outflows == D("50")
    # 65 - 300 + 1000 - 50 + 200 - 40
    assert totals.net_cash_flow == D("875")


# --- Indicadores ----------------------------------------------------------------------


def test_break_even_and_margins() -> None:
    summary = summarize(_period(FLOWS), _position())
    # Margem de contribuição: (12.000 - 3.600) / 12.000 = 0,70
    assert summary.get(Code.CONTRIBUTION_MARGIN).value == D("0.7000")
    # Ponto de equilíbrio: (4.500 / 3) / 0,70 = 2.142,857...
    assert summary.get(Code.BREAK_EVEN).value == D("2142.86")
    # Margem operacional: (12.000 - 8.100) / 12.000 = 0,325
    assert summary.get(Code.OPERATING_MARGIN).value == D("0.3250")


def test_days_of_cash() -> None:
    # Saídas 8.100 em 90 dias = 90 por dia; 4.500 / 90 = 50 dias.
    summary = summarize(_period(FLOWS), _position("4500.00"))
    days = summary.get(Code.DAYS_OF_CASH)
    assert days.value == D("50.0")
    assert days.details["daily_outflow"] == "90.00"
    # Saldo negativo não vira "dias negativos".
    assert summarize(_period(FLOWS), _position("-10.00")).get(Code.DAYS_OF_CASH).value == 0


def test_negative_contribution_margin_has_no_break_even() -> None:
    flows = replace(FLOWS, variable_expenses=D("13000.00"))
    indicator = summarize(_period(flows), _position()).get(Code.BREAK_EVEN)
    assert indicator.status is Status.UNAVAILABLE
    assert "não cobrem nem os custos variáveis" in (indicator.reason or "")


def test_no_income_makes_ratios_unavailable_not_zero() -> None:
    summary = summarize(_period(FlowTotals(fixed_expenses=D("100"))), _position())
    for code in (Code.OPERATING_MARGIN, Code.DEBT_SERVICE, Code.CONTRIBUTION_MARGIN):
        assert summary.get(code).status is Status.UNAVAILABLE
        assert summary.get(code).value is None


@pytest.mark.parametrize(
    ("unclassified", "status"),
    [
        ("0.00", Status.OK),
        ("2025.00", Status.WARNING),  # 2.025 / 10.125 = exatamente 20%: ainda calcula
        ("2026.00", Status.UNAVAILABLE),  # acima de 20%
    ],
)
def test_unclassified_share_threshold(unclassified: str, status: Status) -> None:
    assert D("0.20") == MAX_UNCLASSIFIED_SHARE
    flows = replace(FLOWS, unclassified_expenses=D(unclassified))
    assert summarize(_period(flows), _position()).get(Code.BREAK_EVEN).status is status


def test_values_are_rounded_half_up() -> None:
    flows = FlowTotals(operating_income=D("3.00"), fixed_expenses=D("2.00"))
    # Margem 1/3 = 0,33333... -> 0,3333; resultado 1,00
    summary = summarize(_period(flows), _position())
    assert summary.get(Code.OPERATING_MARGIN).value == D("0.3333")


# --- Alertas --------------------------------------------------------------------------


def test_alerts_compare_with_company_parameters() -> None:
    summary = summarize(_period(FLOWS), _position("900.00"))  # 10 dias de caixa
    strict = ParameterValues(min_cash_reserve_days=30, target_operating_margin=D("0.40"))
    relaxed = ParameterValues(min_cash_reserve_days=7, target_operating_margin=D("0.20"))

    strict_codes = {a.code for a in evaluate(summary, strict).alerts}
    relaxed_codes = {a.code for a in evaluate(summary, relaxed).alerts}
    # O mesmo número é alerta para uma empresa e normal para outra.
    assert strict_codes == {"cash_reserve_below_target", "margin_below_target"}
    assert relaxed_codes == set()


def test_blocked_indicator_is_reported_not_silently_skipped() -> None:
    short = Period(date(2026, 3, 20), date(2026, 3, 31))
    summary = summarize(_period(FLOWS, effective=short), _position())
    report = evaluate(summary, ParameterValues(min_cash_reserve_days=30))
    skipped = {n.code: n.reason for n in report.not_evaluated}
    assert "Dias de caixa" in skipped["cash_reserve_below_target"]


def test_missing_parameter_reason_uses_the_screen_name_not_the_field() -> None:
    report = evaluate(summarize(_period(FLOWS), _position()), ParameterValues())
    reasons = {n.reason for n in report.not_evaluated}
    assert "Meta não definida: reserva mínima de caixa." in reasons
    assert not any("_" in reason for reason in reasons)


def test_withdrawals_alert_ignores_pro_labore() -> None:
    # Pró-labore é custo operacional (fixo); só retirada conta como "sócios".
    flows = replace(FLOWS, owner_outflows=D("4000.00"))  # resultado operacional = 3.900
    codes = {
        a.code for a in evaluate(summarize(_period(flows), _position()), ParameterValues()).alerts
    }
    assert "withdrawals_exceed_result" in codes
    flows = replace(FLOWS, owner_outflows=D("3900.00"))
    codes = {
        a.code for a in evaluate(summarize(_period(flows), _position()), ParameterValues()).alerts
    }
    assert "withdrawals_exceed_result" not in codes
