"""Alertas: indicadores comparados com os parâmetros da empresa. Funções puras.

Um alerta diz O QUE está acontecendo e mostra a evidência (os números e o parâmetro).
Sugerir o que fazer é a Etapa 6; aqui a evidência fica pronta para ela.

Regras sem parâmetro são fatos (saldo negativo, conta vencida). Regras com parâmetro
só rodam se a empresa definiu o parâmetro: o sistema não presume a meta de ninguém.
Se o indicador necessário não pôde ser calculado, a regra aparece em `not_evaluated`
com o motivo, em vez de sumir em silêncio.
"""

from collections.abc import Callable
from dataclasses import dataclass, field
from decimal import Decimal
from enum import StrEnum

from app.modules.analytics.catalog import Code
from app.modules.analytics.indicators import Indicator, Status, Summary

_CENTS = Decimal("0.01")


class AlertSeverity(StrEnum):
    CRITICAL = "critical"
    WARNING = "warning"


@dataclass(frozen=True)
class ParameterValues:
    min_cash_reserve_days: int | None = None
    target_operating_margin: Decimal | None = None
    max_debt_service_ratio: Decimal | None = None


@dataclass(frozen=True)
class Alert:
    code: str
    severity: AlertSeverity
    title: str
    message: str
    evidence: dict[str, str] = field(default_factory=dict)


@dataclass(frozen=True)
class NotEvaluated:
    code: str
    reason: str


@dataclass(frozen=True)
class AlertReport:
    summary: Summary
    alerts: list[Alert]
    not_evaluated: list[NotEvaluated]
    missing_parameters: list[str]


def _brl(value: Decimal) -> str:
    text = f"{value.quantize(_CENTS):,.2f}"
    return "R$ " + text.replace(",", "_").replace(".", ",").replace("_", ".")


def _pct(ratio: Decimal) -> str:
    return f"{(ratio * 100).quantize(Decimal('0.1'))}%".replace(".", ",")


class _Evaluator:
    def __init__(self, summary: Summary, params: ParameterValues) -> None:
        self.summary = summary
        self.params = params
        self.alerts: list[Alert] = []
        self.not_evaluated: list[NotEvaluated] = []
        self.missing: list[str] = []

    def usable(self, rule: str, *codes: Code) -> list[Indicator] | None:
        """Os indicadores pedidos, ou None (com o motivo registrado) se algum faltar."""
        indicators = [self.summary.get(code) for code in codes]
        for indicator in indicators:
            if indicator.status is Status.UNAVAILABLE or indicator.value is None:
                self.not_evaluated.append(
                    NotEvaluated(rule, f"{indicator.label}: {indicator.reason}")
                )
                return None
        return indicators

    def parameter[T](self, rule: str, name: str, value: T | None) -> T | None:
        if value is None:
            self.missing.append(name)
            self.not_evaluated.append(NotEvaluated(rule, f"Parâmetro não definido: {name}."))
        return value

    def add(
        self, code: str, severity: AlertSeverity, title: str, message: str, **evidence: object
    ) -> None:
        self.alerts.append(
            Alert(code, severity, title, message, {k: str(v) for k, v in evidence.items()})
        )


def _value(indicator: Indicator) -> Decimal:
    assert indicator.value is not None
    return indicator.value


def _cash(ev: _Evaluator) -> bool:
    """Retorna True se o saldo estiver negativo (o alerta de reserva fica redundante)."""
    found = ev.usable("negative_cash_balance", Code.CASH_BALANCE)
    if found is None:
        return False
    balance = _value(found[0])
    if balance < 0:
        ev.add(
            "negative_cash_balance",
            AlertSeverity.CRITICAL,
            "Saldo negativo",
            f"O saldo somado das contas está negativo em {_brl(-balance)}.",
            cash_balance=balance,
        )
        return True
    return False


def _reserve(ev: _Evaluator, balance_negative: bool) -> None:
    rule = "cash_reserve_below_target"
    target = ev.parameter(rule, "min_cash_reserve_days", ev.params.min_cash_reserve_days)
    if balance_negative:
        return  # o alerta crítico de saldo negativo já cobre a situação
    found = ev.usable(rule, Code.DAYS_OF_CASH, Code.CASH_BALANCE)
    if target is None or found is None:
        return
    days, balance = (_value(i) for i in found)
    if days < target:
        daily = Decimal(found[0].details["daily_outflow"])
        gap = (daily * target - max(balance, Decimal(0))).quantize(_CENTS)
        ev.add(
            rule,
            AlertSeverity.WARNING,
            "Reserva de caixa abaixo da meta",
            f"O caixa de hoje cobre cerca de {days} dias de saídas; a meta da empresa é "
            f"{target} dias. Faltam {_brl(gap)} para atingi-la.",
            days_of_cash=days,
            min_cash_reserve_days=target,
            daily_outflow=daily,
            gap=gap,
        )


def _result(ev: _Evaluator) -> None:
    found = ev.usable("operating_loss", Code.OPERATING_RESULT)
    loss = found is not None and _value(found[0]) < 0
    if found is not None and loss:
        result = _value(found[0])
        ev.add(
            "operating_loss",
            AlertSeverity.WARNING,
            "Operação no prejuízo de caixa",
            f"No período, as saídas operacionais superaram as entradas em {_brl(-result)}.",
            operating_result=result,
        )

    rule = "margin_below_target"
    target = ev.parameter(rule, "target_operating_margin", ev.params.target_operating_margin)
    margin = ev.usable(rule, Code.OPERATING_MARGIN)
    if target is None or margin is None or loss:
        return
    value = _value(margin[0])
    if value < target:
        ev.add(
            rule,
            AlertSeverity.WARNING,
            "Margem abaixo da meta",
            f"A margem operacional de caixa do período foi {_pct(value)}; a meta da "
            f"empresa é {_pct(target)}.",
            operating_margin=value,
            target_operating_margin=target,
        )


def _debt(ev: _Evaluator) -> None:
    rule = "debt_service_above_limit"
    limit = ev.parameter(rule, "max_debt_service_ratio", ev.params.max_debt_service_ratio)
    found = ev.usable(rule, Code.DEBT_SERVICE)
    if limit is None or found is None:
        return
    value = _value(found[0])
    if value > limit:
        ev.add(
            rule,
            AlertSeverity.WARNING,
            "Dívidas acima do limite",
            f"{_pct(value)} das entradas operacionais foram para pagamento de dívidas; o "
            f"limite definido pela empresa é {_pct(limit)}.",
            debt_service_ratio=value,
            max_debt_service_ratio=limit,
        )


def _withdrawals(ev: _Evaluator) -> None:
    rule = "withdrawals_exceed_result"
    found = ev.usable(rule, Code.OWNER_NET, Code.OPERATING_RESULT)
    if found is None:
        return
    withdrawals = Decimal(found[0].details["outflows"])
    result = _value(found[1])
    if withdrawals > 0 and withdrawals > max(result, Decimal(0)):
        ev.add(
            rule,
            AlertSeverity.WARNING,
            "Retiradas maiores que o resultado",
            f"Os sócios retiraram {_brl(withdrawals)} no período, mais do que a operação "
            f"gerou de resultado de caixa ({_brl(result)}). A diferença saiu do caixa.",
            owner_withdrawals=withdrawals,
            operating_result=result,
        )


def _overdue(ev: _Evaluator) -> None:
    for rule, code, title, hint in (
        (
            "overdue_payables",
            Code.PAYABLES_OVERDUE,
            "Contas a pagar vencidas",
            "Se já foram pagas, registre o pagamento para o saldo ficar correto.",
        ),
        (
            "overdue_receivables",
            Code.RECEIVABLES_OVERDUE,
            "Contas a receber vencidas",
            "Se já foram recebidas, registre o recebimento.",
        ),
    ):
        found = ev.usable(rule, code)
        if found is None:
            continue
        amount, count = _value(found[0]), found[0].details["count"]
        if amount > 0:
            ev.add(
                rule,
                AlertSeverity.WARNING,
                title,
                f"{count} conta(s) vencida(s) somando {_brl(amount)}. {hint}",
                amount=amount,
                count=count,
            )


_RULES: tuple[Callable[[_Evaluator], None], ...] = (_result, _debt, _withdrawals, _overdue)


def evaluate(summary: Summary, params: ParameterValues) -> AlertReport:
    ev = _Evaluator(summary, params)
    _reserve(ev, balance_negative=_cash(ev))
    for rule in _RULES:
        rule(ev)
    ordered = sorted(ev.alerts, key=lambda a: a.severity is not AlertSeverity.CRITICAL)
    return AlertReport(summary, ordered, ev.not_evaluated, sorted(set(ev.missing)))
