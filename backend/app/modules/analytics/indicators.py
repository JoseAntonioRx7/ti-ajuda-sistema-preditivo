"""Cálculo dos indicadores. Funções puras: fatos → números → portão de qualidade.

Todo cálculo é em `Decimal`. Valores em reais saem com 2 casas, razões com 4 e dias
com 1, arredondando "meio para cima" (como numa calculadora).
"""

from dataclasses import dataclass, field, replace
from datetime import date
from decimal import ROUND_HALF_UP, Decimal
from enum import StrEnum

from app.modules.analytics.catalog import CATALOG, PERIOD_CODES, POSITION_CODES, Code, Unit
from app.modules.analytics.facts import ZERO, PeriodFacts, PositionFacts
from app.modules.analytics.periods import Period
from app.modules.analytics.quality import Issue, check

_QUANTUM = {Unit.BRL: Decimal("0.01"), Unit.RATIO: Decimal("0.0001"), Unit.DAYS: Decimal("0.1")}


class Status(StrEnum):
    OK = "ok"
    WARNING = "warning"  # calculado, com ressalva de qualidade
    UNAVAILABLE = "unavailable"  # não calculado; `reason` explica


@dataclass(frozen=True)
class Indicator:
    code: Code
    label: str
    unit: Unit
    value: Decimal | None
    status: Status
    formula: str
    limitation: str | None
    reason: str | None = None
    issues: tuple[str, ...] = ()
    details: dict[str, str] = field(default_factory=dict)


@dataclass(frozen=True)
class Summary:
    as_of: date
    requested: Period
    effective: Period | None
    quality: list[Issue]
    period: list[Indicator]
    position: list[Indicator]

    def get(self, code: Code) -> Indicator:
        for indicator in (*self.period, *self.position):
            if indicator.code is code:
                return indicator
        raise KeyError(code)


@dataclass(frozen=True)
class _Value:
    value: Decimal | None
    reason: str | None = None
    details: dict[str, str] = field(default_factory=dict)


def _ok(value: Decimal, **details: object) -> _Value:
    return _Value(value, details={k: str(v) for k, v in details.items()})


def _missing(reason: str) -> _Value:
    return _Value(None, reason)


def _ratio(numerator: Decimal, denominator: Decimal, reason: str) -> _Value:
    return _ok(numerator / denominator) if denominator > 0 else _missing(reason)


_NO_INCOME = "Sem entradas operacionais no período."


def _compute(period: PeriodFacts, position: PositionFacts) -> dict[Code, _Value]:
    f = period.flows
    effective = period.effective
    values: dict[Code, _Value] = {
        Code.OPERATING_INCOME: _ok(f.operating_income),
        Code.OPERATING_EXPENSES: _ok(f.operating_expenses),
        Code.FIXED_EXPENSES: _ok(f.fixed_expenses),
        Code.VARIABLE_EXPENSES: _ok(f.variable_expenses),
        Code.UNCLASSIFIED_EXPENSES: _ok(f.unclassified_expenses),
        Code.OPERATING_RESULT: _ok(f.operating_result),
        Code.OPERATING_MARGIN: _ratio(f.operating_result, f.operating_income, _NO_INCOME),
        Code.INVESTING_NET: _ok(
            f.investing_inflows - f.investing_outflows,
            inflows=f.investing_inflows,
            outflows=f.investing_outflows,
        ),
        Code.FINANCING_NET: _ok(
            f.financing_inflows - f.financing_outflows,
            inflows=f.financing_inflows,
            outflows=f.financing_outflows,
        ),
        Code.OWNER_NET: _ok(
            f.owner_inflows - f.owner_outflows,
            inflows=f.owner_inflows,
            outflows=f.owner_outflows,
        ),
        Code.NET_CASH_FLOW: _ok(f.net_cash_flow),
        Code.DEBT_SERVICE: _ratio(f.financing_outflows, f.operating_income, _NO_INCOME),
    }

    # Margem de contribuição e ponto de equilíbrio.
    contribution = _ratio(f.operating_income - f.variable_expenses, f.operating_income, _NO_INCOME)
    values[Code.CONTRIBUTION_MARGIN] = contribution
    for code, monthly_costs in (
        (Code.BREAK_EVEN, f.fixed_expenses),
        (Code.BREAK_EVEN_WITH_DEBT, f.fixed_expenses + f.financing_outflows),
    ):
        if contribution.value is None or effective is None:
            values[code] = _missing(contribution.reason or "Período sem registros.")
        elif contribution.value <= 0:
            values[code] = _missing(
                "Margem de contribuição zero ou negativa: as vendas não cobrem nem os "
                "custos variáveis, então não há volume de vendas que equilibre as contas."
            )
        else:
            per_month = monthly_costs / effective.months
            values[code] = _ok(per_month / contribution.value, monthly_costs=per_month)

    # Pontualidade e inadimplência.
    for code, delay, what in (
        (Code.RECEIVABLES_DELAY, period.receivable_delay, "recebida"),
        (Code.PAYABLES_DELAY, period.payable_delay, "paga"),
    ):
        values[code] = (
            _ok(delay.weighted_days / delay.amount, settled_amount=delay.amount)
            if delay.amount > 0
            else _missing(f"Nenhuma conta {what} no período.")
        )
    due = period.receivables_due
    values[Code.DEFAULT_RATE] = (
        _ok(due.unpaid_amount / due.due_amount, due=due.due_amount, unpaid=due.unpaid_amount)
        if due.due_amount > 0
        else _missing("Nenhuma conta a receber venceu no período.")
    )
    values[Code.CLOSING_BALANCE] = (
        _ok(period.closing_balance)
        if period.closing_balance is not None
        else _missing("Período sem registros.")
    )

    # Posição de hoje.
    values[Code.CASH_BALANCE] = _ok(position.cash_balance)
    outflows = f.operating_expenses + f.financing_outflows
    if effective is None:
        values[Code.DAYS_OF_CASH] = _missing("Período sem registros.")
    elif outflows <= 0:
        values[Code.DAYS_OF_CASH] = _missing("Sem saídas no período para medir o ritmo de gastos.")
    else:
        daily = outflows / effective.days
        values[Code.DAYS_OF_CASH] = _ok(
            max(position.cash_balance, ZERO) / daily,
            daily_outflow=daily.quantize(Decimal("0.01"), ROUND_HALF_UP),
        )
    for code, amount, count in (
        (Code.RECEIVABLES_OPEN, position.receivables.open_amount, position.receivables.open_count),
        (
            Code.RECEIVABLES_OVERDUE,
            position.receivables.overdue_amount,
            position.receivables.overdue_count,
        ),
        (Code.PAYABLES_OPEN, position.payables.open_amount, position.payables.open_count),
        (Code.PAYABLES_OVERDUE, position.payables.overdue_amount, position.payables.overdue_count),
    ):
        values[code] = _ok(amount, count=count)
    debts = position.debts
    values[Code.DEBT_OUTSTANDING] = _ok(
        debts.known_outstanding, active=debts.active_count, unknown=debts.unknown_count
    )
    return values


def _gate(code: Code, computed: _Value, issues: list[Issue]) -> Indicator:
    spec = CATALOG[code]
    blocking = [i for i in issues if code in i.blocks]
    warning = [i for i in issues if code in i.warns]
    base = Indicator(
        code=code,
        label=spec.label,
        unit=spec.unit,
        value=None,
        status=Status.UNAVAILABLE,
        formula=spec.formula,
        limitation=spec.limitation,
        issues=tuple(i.code for i in (*blocking, *warning)),
    )
    if blocking:
        return replace(base, reason=blocking[0].message)
    if computed.value is None:
        return replace(base, reason=computed.reason)
    return replace(
        base,
        value=computed.value.quantize(_QUANTUM[spec.unit], ROUND_HALF_UP),
        status=Status.WARNING if warning else Status.OK,
        details=computed.details,
    )


def summarize(period: PeriodFacts, position: PositionFacts) -> Summary:
    issues = check(period, position)
    values = _compute(period, position)
    return Summary(
        as_of=position.today,
        requested=period.requested,
        effective=period.effective,
        quality=issues,
        period=[_gate(code, values[code], issues) for code in PERIOD_CODES],
        position=[_gate(code, values[code], issues) for code in POSITION_CODES],
    )
