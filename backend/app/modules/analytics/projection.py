"""Projeção de caixa de curto prazo. Funções puras, sem banco.

Saldo do dia D = saldo do dia anterior
                 + contas a receber previstas para D (vencimento + atraso médio da empresa)
                 - contas a pagar que vencem em D
                 + média diária das entradas operacionais NÃO agendadas
                 - média diária das saídas operacionais NÃO agendadas

Por que não um modelo estatístico (ainda): com poucos meses de histórico, o que a empresa
já cadastrou (contas a pagar e a receber) é a melhor informação sobre o futuro próximo.
Modelos de série temporal com sazonalidade precisam de pelo menos dois anos de dados.

Margem de erro: em vez de supor uma distribuição, o sistema mede o erro da própria média
no histórico da empresa (backtesting). Para várias datas passadas, projeta o fluxo não
agendado dos H dias seguintes e compara com o que aconteceu. Sem pelo menos três
comparações, a projeção sai sem margem de erro (e diz isso).

Fica de fora, de propósito (dito na resposta): retiradas dos sócios, investimentos e
dívidas sem parcelas cadastradas. São decisões ou eventos que a média não prevê.
"""

import uuid
from collections.abc import Mapping
from dataclasses import dataclass, field
from datetime import date, timedelta
from decimal import ROUND_HALF_UP, Decimal

from app.modules.analytics.facts import ZERO
from app.modules.analytics.indicators import Status
from app.modules.analytics.periods import Period
from app.modules.analytics.quality import MIN_HISTORY_DAYS, STALE_AFTER_DAYS, Issue, Severity
from app.modules.analytics.text import brl, plural
from app.modules.financial.models import EntryKind

BASELINE_WINDOW_DAYS = 90
MIN_BACKTESTS = 3
MAX_BACKTESTS = 12
BACKTEST_STEP_DAYS = 30
HORIZONS = (30, 60, 90)
# O alerta é crítico se o saldo projetado ficar negativo dentro deste prazo.
URGENT_DAYS = 30

_CENTS = Decimal("0.01")

ASSUMPTIONS = (
    "Parte do saldo de hoje, somado em todas as contas.",
    "Contas a pagar saem no vencimento; as vencidas e as que vencem hoje saem amanhã.",
    "Contas a receber entram no vencimento mais o atraso médio de recebimento da empresa "
    "nos últimos 90 dias. Contas a receber já vencidas não entram.",
    "O dia a dia (lançamentos operacionais diretos) segue a média diária dos últimos 90 dias.",
    "Não entram: retiradas e aportes dos sócios, compra e venda de equipamentos, "
    "empréstimos novos e dívidas sem parcelas cadastradas.",
    "A margem de erro é o erro médio que essa média teve no passado da própria empresa, "
    "crescendo de forma linear ao longo do horizonte. Não cobre atrasos nem calotes "
    "diferentes do histórico.",
)


@dataclass(frozen=True)
class ScheduledItem:
    kind: EntryKind  # income = conta a receber; expense = conta a pagar
    due_on: date
    amount: Decimal  # o que falta liquidar
    category_id: uuid.UUID | None = None


@dataclass(frozen=True)
class DailyFlow:
    """Lançamentos operacionais não agendados de um dia, por categoria."""

    day: date
    kind: EntryKind
    amount: Decimal
    category_id: uuid.UUID | None = None


@dataclass(frozen=True)
class ProjectionFacts:
    today: date
    has_accounts: bool
    tracking_start: date | None
    starting_balance: Decimal
    last_entry_on: date | None
    scheduled: tuple[ScheduledItem, ...]
    unscheduled: tuple[DailyFlow, ...]  # do início dos registros até hoje
    receivables_delay_days: Decimal | None  # atraso médio de recebimento (últimos 90 dias)
    reserve_days: int | None = None
    daily_outflow: Decimal | None = None  # o mesmo ritmo usado em "dias de caixa"
    category_names: Mapping[uuid.UUID, str] = field(default_factory=dict)


@dataclass(frozen=True)
class Accuracy:
    backtests: int
    mean_absolute_error: Decimal | None  # para o horizonte inteiro
    mean_error: Decimal | None  # > 0: a média subestimou o que entrou (projeção pessimista)


@dataclass(frozen=True)
class Point:
    day: date
    scheduled_inflows: Decimal
    scheduled_outflows: Decimal
    baseline_net: Decimal
    balance: Decimal
    low: Decimal | None
    high: Decimal | None


@dataclass(frozen=True)
class Projection:
    as_of: date
    horizon_days: int
    status: Status
    reason: str | None
    issues: list[Issue]
    starting_balance: Decimal
    baseline_window: Period | None = None
    baseline_daily_income: Decimal | None = None
    baseline_daily_expense: Decimal | None = None
    receivables_delay_days: int = 0
    scheduled_inflows: Decimal = ZERO
    scheduled_outflows: Decimal = ZERO
    accuracy: Accuracy = Accuracy(0, None, None)
    points: list[Point] = field(default_factory=list)
    reserve_amount: Decimal | None = None

    @property
    def ending_balance(self) -> Decimal | None:
        return self.points[-1].balance if self.points else None

    @property
    def lowest(self) -> Point | None:
        return min(self.points, key=lambda p: (p.balance, p.day)) if self.points else None

    @property
    def first_negative_on(self) -> date | None:
        return next((p.day for p in self.points if p.balance < 0), None)

    @property
    def first_below_reserve_on(self) -> date | None:
        if self.reserve_amount is None:
            return None
        return next((p.day for p in self.points if p.balance < self.reserve_amount), None)


def _cents(value: Decimal) -> Decimal:
    return value.quantize(_CENTS, ROUND_HALF_UP)


# --- Média dos fluxos não agendados e backtesting -------------------------------------


def _window(end: date, tracking_start: date) -> Period | None:
    """Até 90 dias terminando em `end`, sem passar do início dos registros."""
    start = max(end - timedelta(days=BASELINE_WINDOW_DAYS - 1), tracking_start)
    period = Period(start, end) if start <= end else None
    return period if period is not None and period.days >= MIN_HISTORY_DAYS else None


def _net_by_day(flows: tuple[DailyFlow, ...]) -> dict[date, Decimal]:
    net: dict[date, Decimal] = {}
    for flow in flows:
        signed = flow.amount if flow.kind is EntryKind.INCOME else -flow.amount
        net[flow.day] = net.get(flow.day, ZERO) + signed
    return net


def _sum(net: Mapping[date, Decimal], start: date, end: date) -> Decimal:
    return sum((v for d, v in net.items() if start <= d <= end), ZERO)


def backtest(facts: ProjectionFacts, horizon: int) -> Accuracy:
    """Erro da média diária como previsão dos `horizon` dias seguintes, no passado."""
    if facts.tracking_start is None:
        return Accuracy(0, None, None)
    net = _net_by_day(facts.unscheduled)
    errors: list[Decimal] = []
    cutoff = facts.today - timedelta(days=horizon)
    while len(errors) < MAX_BACKTESTS:
        window = _window(cutoff, facts.tracking_start)
        if window is None:
            break
        predicted = _sum(net, window.start, window.end) / window.days * horizon
        actual = _sum(net, cutoff + timedelta(days=1), cutoff + timedelta(days=horizon))
        errors.append(actual - predicted)
        cutoff -= timedelta(days=BACKTEST_STEP_DAYS)
    if len(errors) < MIN_BACKTESTS:
        return Accuracy(len(errors), None, None)
    n = Decimal(len(errors))
    return Accuracy(
        backtests=len(errors),
        mean_absolute_error=_cents(sum((abs(e) for e in errors), ZERO) / n),
        mean_error=_cents(sum(errors, ZERO) / n),
    )


# --- Projeção -------------------------------------------------------------------------


def _placement(item: ScheduledItem, today: date, delay: int) -> date | None:
    """Em que dia o título deve mexer no caixa. None = fora da projeção."""
    tomorrow = today + timedelta(days=1)
    if item.kind is EntryKind.EXPENSE:
        # Conservador: conta a pagar vencida ou que vence hoje sai já amanhã.
        return max(item.due_on, tomorrow)
    if item.due_on < today:
        return None  # recebível vencido: o sistema não conta com dinheiro atrasado
    return max(item.due_on + timedelta(days=delay), tomorrow)


def _quality(facts: ProjectionFacts, window: Period | None, horizon_end: date) -> list[Issue]:
    issues: list[Issue] = []
    if window is None:
        issues.append(
            Issue(
                "short_history",
                f"A projeção precisa de pelo menos {MIN_HISTORY_DAYS} dias de registros para "
                "estimar as entradas e saídas do dia a dia. Sem isso, o saldo projetado "
                "ignoraria os gastos não agendados e pareceria melhor do que é.",
                level=Severity.BLOCKING,
            )
        )
    last = facts.last_entry_on
    if last is None or (facts.today - last).days > STALE_AFTER_DAYS:
        issues.append(
            Issue(
                "stale_entries",
                "Os lançamentos parecem atrasados: o saldo de partida pode estar "
                "desatualizado, e a média do dia a dia, subestimada.",
                level=Severity.WARNING,
            )
        )

    overdue = [i for i in facts.scheduled if i.kind is EntryKind.INCOME and i.due_on < facts.today]
    if overdue:
        total = sum((i.amount for i in overdue), ZERO)
        issues.append(
            Issue(
                "overdue_receivables_excluded",
                plural(len(overdue), "Uma conta a receber vencida", f"{len(overdue)} contas")
                + f"{plural(len(overdue), '', ' a receber vencidas')}, somando {brl(total)}, "
                + f"{plural(len(overdue), 'não entra', 'não entram')} "
                "na projeção: o sistema não conta com dinheiro atrasado.",
                details={"count": str(len(overdue)), "amount": str(_cents(total))},
            )
        )

    if window is not None:
        manual = {
            (f.kind, f.category_id)
            for f in facts.unscheduled
            if window.start <= f.day <= window.end and f.category_id is not None
        }
        doubled = sorted(
            {
                facts.category_names.get(i.category_id, "?")
                for i in facts.scheduled
                if i.category_id is not None
                and (i.kind, i.category_id) in manual
                and i.due_on <= horizon_end
            }
        )
        if doubled:
            issues.append(
                Issue(
                    "possible_double_counting",
                    f"{plural(len(doubled), 'A categoria', 'As categorias')} "
                    f"{', '.join(doubled)} {plural(len(doubled), 'tem', 'têm')} lançamentos "
                    "diretos recentes e também contas agendadas. Se a conta agendada "
                    "substitui o lançamento direto, o valor está sendo contado duas vezes.",
                    details={"categories": ", ".join(doubled)},
                    # Informação, não ressalva: vender à vista e também a prazo na mesma
                    # categoria é comum, e o sistema não distingue os dois casos.
                    level=Severity.INFO,
                )
            )
    return issues


def project(facts: ProjectionFacts, horizon: int) -> Projection:
    if horizon not in HORIZONS:
        raise ValueError(f"Horizonte deve ser um de {HORIZONS}.")
    if not facts.has_accounts or facts.tracking_start is None:
        return Projection(
            as_of=facts.today,
            horizon_days=horizon,
            status=Status.UNAVAILABLE,
            reason="Nenhuma conta de caixa cadastrada.",
            issues=[],
            starting_balance=ZERO,
        )

    horizon_end = facts.today + timedelta(days=horizon)
    window = _window(facts.today, facts.tracking_start)
    issues = _quality(facts, window, horizon_end)
    if window is None:
        return Projection(
            as_of=facts.today,
            horizon_days=horizon,
            status=Status.UNAVAILABLE,
            reason=issues[0].message,
            issues=issues,
            starting_balance=facts.starting_balance,
        )

    # Média diária do dia a dia na janela.
    recent = [f for f in facts.unscheduled if window.start <= f.day <= window.end]
    income = sum((f.amount for f in recent if f.kind is EntryKind.INCOME), ZERO)
    expense = sum((f.amount for f in recent if f.kind is EntryKind.EXPENSE), ZERO)
    daily_income, daily_expense = income / window.days, expense / window.days

    delay = facts.receivables_delay_days
    delay_days = max(0, int(delay.to_integral_value(ROUND_HALF_UP))) if delay is not None else 0
    if delay is None:
        issues.append(
            Issue(
                "no_receivables_history",
                "Ainda não há recebimentos de contas a receber nos últimos 90 dias para medir "
                "atrasos: as contas a receber foram projetadas no vencimento.",
            )
        )

    by_day: dict[date, list[Decimal]] = {}  # dia -> [entradas, saídas]
    for item in facts.scheduled:
        day = _placement(item, facts.today, delay_days)
        if day is None or day > horizon_end:
            continue
        slot = by_day.setdefault(day, [ZERO, ZERO])
        slot[0 if item.kind is EntryKind.INCOME else 1] += item.amount

    accuracy = backtest(facts, horizon)
    if accuracy.mean_absolute_error is None:
        issues.append(
            Issue(
                "accuracy_unknown",
                f"Ainda não há histórico para medir o erro da projeção (são necessárias "
                f"{MIN_BACKTESTS} comparações com o passado; há {accuracy.backtests}). A "
                "projeção sai sem margem de erro.",
            )
        )

    points: list[Point] = []
    balance = facts.starting_balance
    for offset in range(1, horizon + 1):
        day = facts.today + timedelta(days=offset)
        inflow, outflow = by_day.get(day, [ZERO, ZERO])
        balance += inflow - outflow + daily_income - daily_expense
        spread = (
            accuracy.mean_absolute_error * offset / horizon
            if accuracy.mean_absolute_error is not None
            else None
        )
        points.append(
            Point(
                day=day,
                scheduled_inflows=inflow,
                scheduled_outflows=outflow,
                baseline_net=_cents(daily_income - daily_expense),
                balance=_cents(balance),
                low=_cents(balance - spread) if spread is not None else None,
                high=_cents(balance + spread) if spread is not None else None,
            )
        )

    reserve = (
        _cents(facts.daily_outflow * facts.reserve_days)
        if facts.reserve_days is not None and facts.daily_outflow is not None
        else None
    )
    warn = any(i.severity is Severity.WARNING for i in issues)
    return Projection(
        as_of=facts.today,
        horizon_days=horizon,
        status=Status.WARNING if warn else Status.OK,
        reason=None,
        issues=issues,
        starting_balance=facts.starting_balance,
        baseline_window=window,
        baseline_daily_income=_cents(daily_income),
        baseline_daily_expense=_cents(daily_expense),
        receivables_delay_days=delay_days,
        scheduled_inflows=sum((v[0] for v in by_day.values()), ZERO),
        scheduled_outflows=sum((v[1] for v in by_day.values()), ZERO),
        accuracy=accuracy,
        points=points,
        reserve_amount=reserve,
    )
