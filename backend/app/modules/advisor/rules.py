"""Sugestões calculadas a partir dos alertas. Funções puras.

Um alerta diz O QUE está acontecendo; a sugestão diz O QUE FAZER e QUANTO. Cada valor de
uma sugestão sai de números que o sistema já calculou (indicadores, evidência dos
alertas, projeção de caixa, contas em aberto) e vai junto em `figures`, para que a
pessoa possa conferir a conta. Nada é inventado: se falta um número, a opção que
dependeria dele não aparece.

As sugestões apresentam OPÇÕES, não ordens. Quem conhece o negócio decide qual cabe
(cortar custo, vender mais, renegociar prazo); o sistema mostra o tamanho de cada uma.

Premissas declaradas:
- valores mensais = total do período / duração do período em meses;
- "vender mais" supõe a margem de contribuição do período constante e os custos fixos
  inalterados (é o que uma venda a mais faz no caixa, no curto prazo);
- a reserva é formada em `RESERVE_BUILD_MONTHS` meses (prazo padrão, não uma regra).
"""

from collections.abc import Callable, Sequence
from dataclasses import dataclass
from datetime import date, timedelta
from decimal import ROUND_HALF_UP, Decimal
from enum import StrEnum

from app.modules.analytics.alerts import Alert, AlertReport, AlertSeverity
from app.modules.analytics.catalog import Code
from app.modules.analytics.data import OpenPayable
from app.modules.analytics.indicators import Status, Summary
from app.modules.analytics.projection import URGENT_DAYS
from app.modules.analytics.text import brl, day, pct, plural

RESERVE_BUILD_MONTHS = 3
MAX_CANDIDATES = 3  # contas sugeridas para renegociar o prazo
_CENTS = Decimal("0.01")
_ZERO = Decimal(0)

ASSUMPTIONS = (
    "Valores mensais são o total do período dividido pela duração em meses.",
    '"Vender mais" supõe a margem de contribuição do período e os custos fixos inalterados.',
    f"A reserva de caixa é formada em {RESERVE_BUILD_MONTHS} meses (prazo padrão).",
    "As sugestões são opções com o tamanho de cada uma; a decisão é da empresa.",
)


class Priority(StrEnum):
    HIGH = "high"  # alerta crítico: dinheiro faltando agora ou em até 30 dias
    MEDIUM = "medium"
    LOW = "low"  # organização dos registros


PRIORITY_ORDER = {Priority.HIGH: 0, Priority.MEDIUM: 1, Priority.LOW: 2}


@dataclass(frozen=True)
class Suggestion:
    code: str
    alert_code: str
    priority: Priority
    title: str
    message: str  # o diagnóstico: o que acontece e o tamanho do problema
    actions: tuple[str, ...]  # opções concretas, cada uma com o valor calculado
    figures: dict[str, str]  # os números usados, para conferência


@dataclass(frozen=True)
class AdviceFacts:
    report: AlertReport
    payables: Sequence[OpenPayable]  # em aberto, até o fim do horizonte da projeção


def _cents(value: Decimal) -> Decimal:
    return value.quantize(_CENTS, ROUND_HALF_UP)


def _figures(**values: object) -> dict[str, str]:
    """Os números da sugestão como texto (dinheiro com 2 casas); ausentes ficam de fora."""
    return {
        k: str(_cents(v) if isinstance(v, Decimal) else v)
        for k, v in values.items()
        if v is not None
    }


class _Numbers:
    """Leitura dos indicadores do resumo, já em valores mensais quando faz sentido."""

    def __init__(self, summary: Summary) -> None:
        self.summary = summary
        effective = summary.effective
        self.months = effective.months if effective is not None else None

    def value(self, code: Code) -> Decimal | None:
        indicator = self.summary.get(code)
        if indicator.status is Status.UNAVAILABLE:
            return None
        return indicator.value

    def detail(self, code: Code, key: str) -> Decimal | None:
        indicator = self.summary.get(code)
        if indicator.status is Status.UNAVAILABLE or key not in indicator.details:
            return None
        return Decimal(indicator.details[key])

    def monthly(self, value: Decimal | None) -> Decimal | None:
        if value is None or not self.months:
            return None
        return value / self.months

    @property
    def contribution(self) -> Decimal | None:
        """Margem de contribuição, só quando positiva (senão vender mais não ajuda)."""
        value = self.value(Code.CONTRIBUTION_MARGIN)
        return value if value is not None and value > 0 else None


def _priority(alert: Alert) -> Priority:
    if alert.severity is AlertSeverity.CRITICAL:
        return Priority.HIGH
    if alert.code == "overdue_payables":
        return Priority.LOW
    return Priority.MEDIUM


def _pick(payables: Sequence[OpenPayable], until: date, need: Decimal) -> list[OpenPayable]:
    """As maiores contas que vencem até `until`, até cobrir `need` (no máximo 3).

    Parcelas de dívida vão para o fim: renegociar com fornecedor costuma ser mais
    simples do que com banco.
    """
    eligible = sorted(
        (p for p in payables if p.due_on <= until),
        key=lambda p: (p.installment, -p.remaining, p.due_on),
    )
    chosen: list[OpenPayable] = []
    total = _ZERO
    for payable in eligible:
        if total >= need or len(chosen) == MAX_CANDIDATES:
            break
        chosen.append(payable)
        total += payable.remaining
    return chosen


def _payable_text(payable: OpenPayable) -> str:
    who = f" ({payable.counterparty})" if payable.counterparty else ""
    note = ", parcela de dívida: falar com o credor" if payable.installment else ""
    return (
        f"{payable.description}{who}: {brl(payable.remaining)}, vence {day(payable.due_on)}{note}"
    )


def _coverage(amount: Decimal, need: Decimal) -> str:
    if amount >= need:
        return "cobre toda a falta"
    return f"cobre {pct(amount / need)} da falta"


# --- Regras ------------------------------------------------------------------------------


def _shortfall(alert: Alert, facts: AdviceFacts, n: _Numbers) -> Suggestion | None:
    """Saldo negativo hoje ou na projeção: quanto falta e de onde pode vir."""
    report = facts.report
    today = report.summary.as_of
    if alert.code == "negative_cash_balance":
        balance = n.value(Code.CASH_BALANCE)
        if balance is None:
            return None
        need, deadline, window_end = -balance, today, today + timedelta(days=URGENT_DAYS)
        message = f"O saldo de hoje está negativo: faltam {brl(need)} para zerá-lo."
    else:
        projection = report.projection
        lowest = projection.lowest if projection is not None else None
        negative_on = projection.first_negative_on if projection is not None else None
        if lowest is None or negative_on is None:
            return None
        need, deadline, window_end = -lowest.balance, negative_on, lowest.day
        message = (
            f"Mantido o ritmo atual, o saldo fica negativo em {day(negative_on)} e chega a "
            f"{brl(lowest.balance)} em {day(lowest.day)}. Faltam {brl(need)} até lá."
        )

    actions: list[str] = []
    overdue = n.value(Code.RECEIVABLES_OVERDUE) or _ZERO
    if overdue > 0:
        actions.append(
            f"Cobrar as contas a receber vencidas: {brl(overdue)} ({_coverage(overdue, need)})."
        )
    chosen = _pick(facts.payables, window_end, need)
    chosen_total = sum((p.remaining for p in chosen), _ZERO)
    if chosen:
        listed = "; ".join(_payable_text(p) for p in chosen)
        actions.append(
            f"Negociar um prazo maior para {listed}. Somam {brl(chosen_total)} "
            f"({_coverage(chosen_total, need)})."
        )
    actions.append(
        f"Conseguir {brl(need)} em entradas extras até {day(deadline)}: vendas à vista, "
        "aporte dos sócios ou antecipação de recebíveis (que tem custo)."
    )
    return Suggestion(
        code="cover_cash_shortfall",
        alert_code=alert.code,
        priority=_priority(alert),
        title="Cobrir a falta de caixa",
        message=message,
        actions=tuple(actions),
        figures=_figures(
            shortfall=need,
            deadline=deadline.isoformat(),
            overdue_receivables=overdue,
            renegotiable_payables=chosen_total,
        ),
    )


def _reserve(alert: Alert, facts: AdviceFacts, n: _Numbers) -> Suggestion | None:
    """Reserva abaixo da meta (hoje ou na projeção): quanto guardar por mês."""
    if alert.code == "cash_reserve_below_target":
        gap = Decimal(alert.evidence["gap"])
        target_days = alert.evidence["min_cash_reserve_days"]
        message = f"Faltam {brl(gap)} para a reserva de {target_days} dias de saídas."
    else:
        projection = facts.report.projection
        lowest = projection.lowest if projection is not None else None
        if projection is None or lowest is None or projection.reserve_amount is None:
            return None
        gap = projection.reserve_amount - lowest.balance
        message = (
            f"Pela projeção, o saldo desce a {brl(lowest.balance)} em {day(lowest.day)}, "
            f"{brl(gap)} abaixo da reserva de {brl(projection.reserve_amount)}."
        )
    if gap <= 0:
        return None
    per_month = gap / RESERVE_BUILD_MONTHS
    actions = [f"Separar {brl(per_month)} por mês durante {RESERVE_BUILD_MONTHS} meses."]
    contribution = n.contribution
    extra_sales = per_month / contribution if contribution is not None else None
    if contribution is not None and extra_sales is not None:
        actions.append(
            f"Ou vender {brl(extra_sales)} a mais por mês: com margem de contribuição de "
            f"{pct(contribution)}, cada R$ 100,00 a mais em vendas deixa "
            f"{brl(contribution * 100)} no caixa."
        )
    withdrawals = n.monthly(n.detail(Code.OWNER_NET, "outflows"))
    if withdrawals is not None and withdrawals > 0:
        if withdrawals > per_month:
            actions.append(
                f"Ou reduzir as retiradas dos sócios em {brl(per_month)} por mês "
                f"(hoje: {brl(withdrawals)} por mês)."
            )
        else:
            actions.append(
                f"Ou suspender as retiradas dos sócios por {RESERVE_BUILD_MONTHS} meses "
                f"(hoje: {brl(withdrawals)} por mês), o que cobre "
                f"{pct(withdrawals / per_month)} do necessário."
            )
    return Suggestion(
        code="build_cash_reserve",
        alert_code=alert.code,
        priority=_priority(alert),
        title="Recompor a reserva de caixa",
        message=message,
        actions=tuple(actions),
        figures=_figures(
            gap=gap,
            months=RESERVE_BUILD_MONTHS,
            per_month=per_month,
            contribution_margin=contribution,
            extra_sales_per_month=extra_sales,
        ),
    )


def _operating_loss(alert: Alert, facts: AdviceFacts, n: _Numbers) -> Suggestion | None:
    """Operação no prejuízo: quanto vender a mais ou cortar por mês para empatar."""
    deficit = n.monthly(-(n.value(Code.OPERATING_RESULT) or _ZERO))
    income = n.monthly(n.value(Code.OPERATING_INCOME))
    if deficit is None or income is None or deficit <= 0:
        return None
    fixed = n.monthly(n.value(Code.FIXED_EXPENSES)) or _ZERO
    unclassified = n.monthly(n.value(Code.UNCLASSIFIED_EXPENSES)) or _ZERO
    actions: list[str] = []
    contribution = n.contribution
    extra_sales = deficit / contribution if contribution is not None else None
    if contribution is not None and extra_sales is not None:
        actions.append(
            f"Vender {brl(extra_sales)} a mais por mês, chegando a {brl(income + extra_sales)} "
            f"(hoje: {brl(income)}), com a margem de contribuição de {pct(contribution)}."
        )
    elif income == 0:
        actions.append(
            "Não houve entradas operacionais no período: sem vendas, o caixa só se sustenta "
            "cortando gastos ou com aporte dos sócios."
        )
    else:
        actions.append(
            "As vendas não cobrem nem os custos variáveis: vender mais aumenta o prejuízo. "
            "Revise preços e custos variáveis primeiro."
        )
    cut = f"Ou cortar {brl(deficit)} por mês em despesas (fixas hoje: {brl(fixed)} por mês"
    cut += f"; sem classificação: {brl(unclassified)})." if unclassified > 0 else ")."
    actions.append(cut)
    return Suggestion(
        code="reach_break_even",
        alert_code=alert.code,
        priority=_priority(alert),
        title="Voltar a empatar as contas",
        message=(
            f"Em média, a operação gastou {brl(deficit)} por mês a mais do que recebeu no período."
        ),
        actions=tuple(actions),
        figures=_figures(
            monthly_deficit=deficit,
            monthly_income=income,
            monthly_fixed_expenses=fixed,
            contribution_margin=contribution,
            extra_sales_per_month=extra_sales,
        ),
    )


def _margin(alert: Alert, facts: AdviceFacts, n: _Numbers) -> Suggestion | None:
    """Margem abaixo da meta: corte de custo ou volume de vendas que a alcança."""
    margin = n.value(Code.OPERATING_MARGIN)
    income = n.monthly(n.value(Code.OPERATING_INCOME))
    result = n.monthly(n.value(Code.OPERATING_RESULT))
    target = Decimal(alert.evidence["target_operating_margin"])
    if margin is None or income is None or result is None:
        return None
    cut = (target - margin) * income
    actions = [f"Reduzir custos em {brl(cut)} por mês, mantidas as vendas."]
    contribution = n.contribution
    required: Decimal | None = None
    if contribution is not None and contribution > target:
        # resultado = vendas x margem de contribuição - custos que não variam com a venda
        other_costs = income * contribution - result
        required = other_costs / (contribution - target)
        actions.append(
            f"Ou vender {brl(required)} por mês (hoje: {brl(income)}), mantidos os custos "
            f"fixos e a margem de contribuição de {pct(contribution)}."
        )
    else:
        actions.append(
            "Só aumentar as vendas não alcança a meta: a margem de contribuição"
            f"{f' ({pct(contribution)})' if contribution is not None else ''} não é maior que "
            "a meta. É preciso rever preço ou custo variável."
        )
    return Suggestion(
        code="reach_target_margin",
        alert_code=alert.code,
        priority=_priority(alert),
        title="Alcançar a margem desejada",
        message=f"A margem do período foi {pct(margin)}; a meta da empresa é {pct(target)}.",
        actions=tuple(actions),
        figures=_figures(
            operating_margin=margin.quantize(Decimal("0.0001")),
            target_operating_margin=target,
            monthly_income=income,
            cost_cut_per_month=cut,
            required_sales_per_month=required,
        ),
    )


def _debt(alert: Alert, facts: AdviceFacts, n: _Numbers) -> Suggestion | None:
    """Parcelas acima do limite: quanto reduzir por mês ou quanto precisaria entrar."""
    ratio = Decimal(alert.evidence["debt_service_ratio"])
    limit = Decimal(alert.evidence["max_debt_service_ratio"])
    income = n.monthly(n.value(Code.OPERATING_INCOME))
    if income is None:
        return None
    installments = ratio * income
    excess = installments - limit * income
    actions = [
        f"Renegociar as dívidas para reduzir as parcelas em {brl(excess)} por mês "
        "(alongando o prazo; confira o custo total antes de aceitar)."
    ]
    if limit > 0:
        actions.append(
            f"Ou aumentar as entradas para {brl(installments / limit)} por mês, mantidas as "
            "parcelas."
        )
    outstanding = n.value(Code.DEBT_OUTSTANDING)
    figures = _figures(
        monthly_installments=installments,
        monthly_excess=excess,
        monthly_income=income,
        debt_outstanding=outstanding,
    )
    return Suggestion(
        code="reduce_debt_service",
        alert_code=alert.code,
        priority=_priority(alert),
        title="Aliviar o peso das parcelas",
        message=(
            f"As parcelas somam cerca de {brl(installments)} por mês, {brl(excess)} acima do "
            f"limite de {pct(limit)} das entradas."
        ),
        actions=tuple(actions),
        figures=figures,
    )


def _withdrawals(alert: Alert, facts: AdviceFacts, n: _Numbers) -> Suggestion | None:
    """Retiradas maiores que o resultado: o limite que não consome o caixa."""
    withdrawals = n.monthly(Decimal(alert.evidence["owner_withdrawals"]))
    result = n.monthly(Decimal(alert.evidence["operating_result"]))
    if withdrawals is None or result is None:
        return None
    sustainable = max(result, _ZERO)
    if sustainable > 0:
        action = (
            f"Limitar as retiradas a {brl(sustainable)} por mês, o resultado médio da "
            f"operação (hoje: {brl(withdrawals)} por mês)."
        )
    else:
        action = (
            "Enquanto a operação não gerar resultado, cada retirada sai do caixa: suspender "
            f"ou reduzir as retiradas (hoje: {brl(withdrawals)} por mês)."
        )
    return Suggestion(
        code="limit_withdrawals",
        alert_code=alert.code,
        priority=_priority(alert),
        title="Ajustar as retiradas ao resultado",
        message=(
            f"As retiradas consumiram {brl(withdrawals - sustainable)} por mês do caixa, "
            "além do que a operação gerou."
        ),
        actions=(action,),
        figures=_figures(
            monthly_withdrawals=withdrawals,
            sustainable_per_month=sustainable,
            monthly_excess=withdrawals - sustainable,
        ),
    )


def _overdue(alert: Alert, facts: AdviceFacts, n: _Numbers) -> Suggestion | None:
    amount, count = Decimal(alert.evidence["amount"]), int(alert.evidence["count"])
    if alert.code == "overdue_receivables":
        return Suggestion(
            code="collect_receivables",
            alert_code=alert.code,
            priority=_priority(alert),
            title="Cobrar os atrasados",
            message=(
                plural(count, "Uma conta a receber vencida", f"{count} contas a receber vencidas")
                + f", somando {brl(amount)}."
            ),
            actions=(
                f"Cobrar {plural(count, 'o cliente', f'os {count} clientes')} em atraso; o "
                f"valor ({brl(amount)}) não entra na projeção de caixa enquanto estiver vencido.",
                "Se algum já pagou, registrar o recebimento para o saldo ficar correto.",
            ),
            figures=_figures(amount=amount, count=count),
        )
    return Suggestion(
        code="settle_overdue_payables",
        alert_code=alert.code,
        priority=_priority(alert),
        title="Regularizar as contas vencidas",
        message=(
            plural(count, "Uma conta a pagar vencida", f"{count} contas a pagar vencidas")
            + f", somando {brl(amount)}."
        ),
        actions=(
            "Se já foram pagas, registrar o pagamento: a projeção as trata como saída amanhã.",
            "Se não, negociar com o fornecedor antes de juros e multa crescerem.",
        ),
        figures=_figures(amount=amount, count=count),
    )


Rule = Callable[[Alert, AdviceFacts, _Numbers], Suggestion | None]

RULES: dict[str, Rule] = {
    "negative_cash_balance": _shortfall,
    "projected_negative_balance": _shortfall,
    "cash_reserve_below_target": _reserve,
    "projected_below_reserve": _reserve,
    "operating_loss": _operating_loss,
    "margin_below_target": _margin,
    "debt_service_above_limit": _debt,
    "withdrawals_exceed_result": _withdrawals,
    "overdue_receivables": _overdue,
    "overdue_payables": _overdue,
}


def advise(facts: AdviceFacts) -> list[Suggestion]:
    """Uma sugestão por alerta que tem regra, das mais urgentes às de organização."""
    numbers = _Numbers(facts.report.summary)
    suggestions = [
        suggestion
        for alert in facts.report.alerts
        if alert.code in RULES
        and (suggestion := RULES[alert.code](alert, facts, numbers)) is not None
    ]
    return sorted(suggestions, key=lambda s: PRIORITY_ORDER[s.priority])
