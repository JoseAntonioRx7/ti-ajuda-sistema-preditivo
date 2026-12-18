"""Orquestração: lê os fatos do banco e entrega para os cálculos puros."""

import uuid
from collections import defaultdict
from dataclasses import dataclass
from datetime import date, timedelta
from decimal import Decimal

from sqlalchemy.orm import Session

from app.core.exceptions import BusinessRuleError
from app.modules.analytics import data
from app.modules.analytics.alerts import AlertReport, ParameterValues, evaluate
from app.modules.analytics.catalog import Code
from app.modules.analytics.facts import (
    ZERO,
    DebtPosition,
    FlowRow,
    FlowTotals,
    PeriodFacts,
    PositionFacts,
    ReceivablesDue,
    TitleDelay,
)
from app.modules.analytics.indicators import Status, Summary, summarize
from app.modules.analytics.models import FinancialParameters
from app.modules.analytics.periods import Period, month_start, months_between, resolve
from app.modules.analytics.projection import HORIZONS, Projection, ProjectionFacts, project
from app.modules.analytics.schemas import ParametersUpdate
from app.modules.audit import service as audit
from app.modules.audit.models import AuditAction
from app.modules.companies.dependencies import CompanyContext
from app.modules.financial import repository as financial_repository
from app.modules.financial.common import add_months, company_today, snapshot
from app.modules.financial.models import (
    AccountPayable,
    AccountReceivable,
    CashFlowActivity,
    CostBehavior,
    DebtStatus,
    EntryKind,
)
from app.modules.financial.services import debts as debt_service

_RATIO = Decimal("0.0001")
_PARAMETER_FIELDS = ("min_cash_reserve_days", "target_operating_margin", "max_debt_service_ratio")


def _effective(requested: Period, accounts: list[data.AccountInfo]) -> Period | None:
    """O período pedido, a partir do primeiro saldo inicial: antes dele não há registro."""
    if not accounts:
        return None
    return requested.clip(min(a.opening_balance_on for a in accounts))


def _period_facts(
    session: Session, company_id: uuid.UUID, requested: Period, accounts: list[data.AccountInfo]
) -> PeriodFacts:
    tracking_start = min((a.opening_balance_on for a in accounts), default=None)
    effective = _effective(requested, accounts)
    if effective is None:
        return PeriodFacts(
            requested=requested,
            effective=None,
            tracking_start=tracking_start,
            flows=FlowTotals(),
            months_with_entries=frozenset(),
            closing_balance=None,
            receivable_delay=TitleDelay(),
            payable_delay=TitleDelay(),
            receivables_due=ReceivablesDue(),
        )
    start, end = effective.start, effective.end
    rows = data.flows(session, company_id, start, end, by_month=True)
    return PeriodFacts(
        requested=requested,
        effective=effective,
        tracking_start=tracking_start,
        flows=FlowTotals.of(rows),
        months_with_entries=frozenset(r.month for r in rows if r.month is not None),
        closing_balance=data.balance_at(session, company_id, accounts, end),
        receivable_delay=data.settlement_delay(session, AccountReceivable, company_id, start, end),
        payable_delay=data.settlement_delay(session, AccountPayable, company_id, start, end),
        receivables_due=data.receivables_due(session, company_id, start, end),
    )


def _position_facts(
    session: Session, ctx: CompanyContext, accounts: list[data.AccountInfo], today: date
) -> PositionFacts:
    company_id = ctx.company_id
    active = [
        s for s in debt_service.list_summaries(session, ctx) if s.debt.status is DebtStatus.ACTIVE
    ]
    return PositionFacts(
        today=today,
        has_accounts=bool(accounts),
        cash_balance=data.balance_at(session, company_id, accounts, today),
        last_entry_on=data.last_entry_on(session, company_id),
        negative_cash_accounts=data.negative_cash_accounts(session, company_id),
        receivables=data.title_position(session, AccountReceivable, company_id, today),
        payables=data.title_position(session, AccountPayable, company_id, today),
        debts=DebtPosition(
            known_outstanding=sum(
                (s.outstanding_amount for s in active if s.outstanding_amount is not None), ZERO
            ),
            active_count=len(active),
            unknown_count=sum(1 for s in active if s.outstanding_source == "unknown"),
        ),
    )


def summary(session: Session, ctx: CompanyContext, start: date | None, end: date | None) -> Summary:
    today = company_today(ctx.company)
    requested = resolve(start, end, today)
    accounts = data.accounts(session, ctx.company_id)
    return summarize(
        _period_facts(session, ctx.company_id, requested, accounts),
        _position_facts(session, ctx, accounts, today),
    )


def _parameter_values(session: Session, ctx: CompanyContext) -> ParameterValues:
    params = get_parameters(session, ctx)
    if params is None:
        return ParameterValues()
    return ParameterValues(
        min_cash_reserve_days=params.min_cash_reserve_days,
        target_operating_margin=params.target_operating_margin,
        max_debt_service_ratio=params.max_debt_service_ratio,
    )


def alert_report(session: Session, ctx: CompanyContext) -> AlertReport:
    """Alertas de hoje (últimos 90 dias) e da projeção dos próximos 90 dias."""
    params = _parameter_values(session, ctx)
    current = summary(session, ctx, None, None)
    ahead = _project(session, ctx, current, params, horizon=90)
    return evaluate(current, params, ahead)


# --- Projeção de caixa ----------------------------------------------------------------


def projection(session: Session, ctx: CompanyContext, horizon: int) -> Projection:
    if horizon not in HORIZONS:
        allowed = ", ".join(str(h) for h in HORIZONS)
        raise BusinessRuleError(f"O horizonte da projeção deve ser de {allowed} dias.")
    current = summary(session, ctx, None, None)
    return _project(session, ctx, current, _parameter_values(session, ctx), horizon)


def _project(
    session: Session,
    ctx: CompanyContext,
    current: Summary,
    params: ParameterValues,
    horizon: int,
) -> Projection:
    """Usa o resumo dos últimos 90 dias para o atraso médio e o ritmo de saídas."""
    company_id = ctx.company_id
    today = current.as_of
    accounts = data.accounts(session, company_id)
    tracking_start = min((a.opening_balance_on for a in accounts), default=None)
    delay = current.get(Code.RECEIVABLES_DELAY)
    days_of_cash = current.get(Code.DAYS_OF_CASH)
    facts = ProjectionFacts(
        today=today,
        has_accounts=bool(accounts),
        tracking_start=tracking_start,
        starting_balance=data.balance_at(session, company_id, accounts, today),
        last_entry_on=data.last_entry_on(session, company_id),
        scheduled=tuple(
            data.open_titles(session, AccountPayable, company_id)
            + data.open_titles(session, AccountReceivable, company_id)
        ),
        unscheduled=tuple(
            data.unscheduled_flows(session, company_id, tracking_start, today)
            if tracking_start is not None
            else []
        ),
        receivables_delay_days=delay.value if delay.status is not Status.UNAVAILABLE else None,
        reserve_days=params.min_cash_reserve_days,
        daily_outflow=(
            Decimal(days_of_cash.details["daily_outflow"])
            if "daily_outflow" in days_of_cash.details
            else None
        ),
        category_names={
            c.id: c.name
            for c in financial_repository.list_categories(
                session, company_id, kind=None, include_inactive=True
            )
        },
    )
    return project(facts, horizon)


# --- Série mensal ---------------------------------------------------------------------


@dataclass(frozen=True)
class MonthRow:
    month: date
    period: Period
    partial: bool
    has_entries: bool
    flows: FlowTotals
    closing_balance: Decimal


@dataclass(frozen=True)
class MonthlyReport:
    requested: Period
    effective: Period | None
    months: list[MonthRow]


def monthly(
    session: Session, ctx: CompanyContext, start: date | None, end: date | None
) -> MonthlyReport:
    """Mês a mês. Padrão: do mês de 11 meses atrás até hoje (12 meses, o atual parcial)."""
    today = company_today(ctx.company)
    if start is None:
        start = month_start(add_months(end or today, -11))
    requested = resolve(start, end, today)
    accounts = data.accounts(session, ctx.company_id)
    effective = _effective(requested, accounts)
    if effective is None:
        return MonthlyReport(requested, None, [])

    by_month: dict[date, list[FlowRow]] = defaultdict(list)
    for row in data.flows(session, ctx.company_id, effective.start, effective.end, by_month=True):
        assert row.month is not None
        by_month[row.month].append(row)

    # Saldo no fim de cada mês = saldo anterior + saldos iniciais de contas abertas no
    # mês + variação do caixa (transferências se anulam no total da empresa).
    balance = data.balance_at(
        session, ctx.company_id, accounts, effective.start - timedelta(days=1)
    )
    months = []
    for piece in months_between(effective):
        key = month_start(piece.start)
        totals = FlowTotals.of(by_month.get(key, []))
        balance += sum(
            (
                a.opening_balance
                for a in accounts
                if piece.start <= a.opening_balance_on <= piece.end
            ),
            ZERO,
        )
        balance += totals.net_cash_flow
        months.append(
            MonthRow(
                month=key,
                period=piece,
                partial=not piece.is_whole_months,
                has_entries=key in by_month,
                flows=totals,
                closing_balance=balance,
            )
        )
    return MonthlyReport(requested, effective, months)


# --- Por categoria --------------------------------------------------------------------


@dataclass(frozen=True)
class CategoryRow:
    category_id: uuid.UUID | None
    name: str
    parent_id: uuid.UUID | None
    kind: EntryKind
    activity: CashFlowActivity
    cost_behavior: CostBehavior | None
    total: Decimal
    share: Decimal  # fatia dentro do mesmo tipo e natureza (ex.: despesas operacionais)


@dataclass(frozen=True)
class CategoryReport:
    requested: Period
    effective: Period | None
    rows: list[CategoryRow]


UNCATEGORIZED = "Sem categoria"


def categories(
    session: Session, ctx: CompanyContext, start: date | None, end: date | None
) -> CategoryReport:
    requested = resolve(start, end, company_today(ctx.company))
    effective = _effective(requested, data.accounts(session, ctx.company_id))
    if effective is None:
        return CategoryReport(requested, None, [])

    flows = data.flows(session, ctx.company_id, effective.start, effective.end, by_category=True)
    known = {
        c.id: c
        for c in financial_repository.list_categories(
            session, ctx.company_id, kind=None, include_inactive=True
        )
    }
    group_totals: dict[tuple[EntryKind, CashFlowActivity], Decimal] = defaultdict(lambda: ZERO)
    for row in flows:
        group_totals[(row.kind, row.activity)] += row.total

    rows = []
    for row in flows:
        category = known.get(row.category_id) if row.category_id is not None else None
        rows.append(
            CategoryRow(
                category_id=row.category_id,
                name=category.name if category is not None else UNCATEGORIZED,
                parent_id=category.parent_id if category is not None else None,
                kind=row.kind,
                activity=row.activity,
                cost_behavior=row.cost_behavior,
                total=row.total,
                share=(row.total / group_totals[(row.kind, row.activity)]).quantize(
                    Decimal("0.0001")
                ),
            )
        )
    rows.sort(key=lambda r: (r.kind.value, r.activity.value, -r.total, r.name))
    return CategoryReport(requested, effective, rows)


# --- Parâmetros -----------------------------------------------------------------------


def get_parameters(session: Session, ctx: CompanyContext) -> FinancialParameters | None:
    return session.get(FinancialParameters, ctx.company_id)


def update_parameters(
    session: Session, ctx: CompanyContext, payload: ParametersUpdate
) -> FinancialParameters:
    params = get_parameters(session, ctx)
    action = AuditAction.UPDATE
    if params is None:
        params = FinancialParameters(company_id=ctx.company_id)
        session.add(params)
        action = AuditAction.CREATE
    before = snapshot(params, _PARAMETER_FIELDS)
    for name, value in payload.model_dump().items():
        if isinstance(value, Decimal):
            value = value.quantize(_RATIO)  # "0.15" e "0.1500" são o mesmo parâmetro
        setattr(params, name, value)
    params.updated_by_user_id = ctx.user.id
    session.flush()
    changes = audit.diff(before, snapshot(params, _PARAMETER_FIELDS))
    if changes or action is AuditAction.CREATE:
        audit.record(
            session,
            action=action,
            entity_type="financial_parameters",
            entity_id=ctx.company_id,
            company_id=ctx.company_id,
            actor_user_id=ctx.user.id,
            changes=changes,
        )
    session.commit()
    session.refresh(params)
    return params
