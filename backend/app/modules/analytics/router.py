"""Rotas de indicadores, todas sob /companies/{company_id}/analytics.

Leitura: qualquer participante (viewer+). Parâmetros: admin+, porque mudam os alertas de
todos os participantes, como a estrutura das contas de caixa.
"""

from datetime import date

from fastapi import APIRouter

from app.modules.analytics import service
from app.modules.analytics.alerts import AlertReport
from app.modules.analytics.indicators import Indicator, Summary
from app.modules.analytics.periods import Period
from app.modules.analytics.projection import ASSUMPTIONS, Projection
from app.modules.analytics.quality import Issue
from app.modules.analytics.schemas import (
    AccuracyRead,
    AlertRead,
    AlertReportRead,
    CategoryBreakdownRead,
    CategoryTotalRead,
    IndicatorRead,
    IssueRead,
    MonthlyRead,
    MonthRead,
    NotEvaluatedRead,
    ParametersRead,
    ParametersUpdate,
    PeriodRead,
    ProjectionPointRead,
    ProjectionRead,
    SummaryRead,
)
from app.modules.authentication.dependencies import DbSession
from app.modules.companies.dependencies import CompanyAccess, CompanyAdmin

router = APIRouter(prefix="/companies/{company_id}/analytics", tags=["indicadores"])

_START = "Início do período (padrão: 90 dias antes do fim)."
_END = "Fim do período, no máximo hoje (padrão: hoje)."


def period_read(period: Period | None) -> PeriodRead | None:
    if period is None:
        return None
    return PeriodRead(start=period.start, end=period.end, days=period.days)


def issue_read(issue: Issue) -> IssueRead:
    return IssueRead(
        code=issue.code,
        severity=issue.severity.value,
        message=issue.message,
        blocks=sorted(issue.blocks),
        warns=sorted(issue.warns),
        details=issue.details,
    )


def _indicator(indicator: Indicator) -> IndicatorRead:
    return IndicatorRead(
        code=indicator.code.value,
        label=indicator.label,
        unit=indicator.unit.value,
        value=indicator.value,
        status=indicator.status.value,
        formula=indicator.formula,
        limitation=indicator.limitation,
        reason=indicator.reason,
        issues=list(indicator.issues),
        details=indicator.details,
    )


def _summary(summary: Summary) -> SummaryRead:
    requested = period_read(summary.requested)
    assert requested is not None
    return SummaryRead(
        as_of=summary.as_of,
        requested_period=requested,
        analyzed_period=period_read(summary.effective),
        quality=[issue_read(i) for i in summary.quality],
        period=[_indicator(i) for i in summary.period],
        position=[_indicator(i) for i in summary.position],
    )


def _alerts(report: AlertReport) -> AlertReportRead:
    return AlertReportRead(
        as_of=report.summary.as_of,
        analyzed_period=period_read(report.summary.effective),
        alerts=[
            AlertRead(
                code=a.code,
                severity=a.severity.value,
                title=a.title,
                message=a.message,
                evidence=a.evidence,
            )
            for a in report.alerts
        ],
        not_evaluated=[
            NotEvaluatedRead(code=n.code, reason=n.reason) for n in report.not_evaluated
        ],
        missing_parameters=report.missing_parameters,
        quality=[issue_read(i) for i in report.summary.quality],
    )


@router.get("/summary", response_model=SummaryRead)
def read_summary(
    ctx: CompanyAccess, db: DbSession, start: date | None = None, end: date | None = None
) -> SummaryRead:
    """Indicadores do período e posição de hoje, com fórmula, limitações e qualidade."""
    return _summary(service.summary(db, ctx, start, end))


@router.get("/alerts", response_model=AlertReportRead)
def read_alerts(ctx: CompanyAccess, db: DbSession) -> AlertReportRead:
    """Alertas de hoje (últimos 90 dias) e da projeção dos próximos 90 dias."""
    return _alerts(service.alert_report(db, ctx))


@router.get("/monthly", response_model=MonthlyRead)
def read_monthly(
    ctx: CompanyAccess, db: DbSession, start: date | None = None, end: date | None = None
) -> MonthlyRead:
    """Fluxo de caixa mês a mês (padrão: últimos 12 meses, o atual parcial)."""
    report = service.monthly(db, ctx, start, end)
    requested = period_read(report.requested)
    assert requested is not None
    return MonthlyRead(
        requested_period=requested,
        analyzed_period=period_read(report.effective),
        months=[
            MonthRead(
                month=m.month,
                start=m.period.start,
                end=m.period.end,
                partial=m.partial,
                has_entries=m.has_entries,
                operating_income=m.flows.operating_income,
                operating_expenses=m.flows.operating_expenses,
                operating_result=m.flows.operating_result,
                investing_net=m.flows.investing_inflows - m.flows.investing_outflows,
                financing_net=m.flows.financing_inflows - m.flows.financing_outflows,
                owner_net=m.flows.owner_inflows - m.flows.owner_outflows,
                net_cash_flow=m.flows.net_cash_flow,
                closing_balance=m.closing_balance,
            )
            for m in report.months
        ],
    )


@router.get("/categories", response_model=CategoryBreakdownRead)
def read_categories(
    ctx: CompanyAccess, db: DbSession, start: date | None = None, end: date | None = None
) -> CategoryBreakdownRead:
    """Total por categoria no período (padrão: últimos 90 dias)."""
    report = service.categories(db, ctx, start, end)
    requested = period_read(report.requested)
    assert requested is not None
    return CategoryBreakdownRead(
        requested_period=requested,
        analyzed_period=period_read(report.effective),
        categories=[
            CategoryTotalRead(
                category_id=r.category_id,
                name=r.name,
                parent_id=r.parent_id,
                kind=r.kind,
                activity=r.activity,
                cost_behavior=r.cost_behavior,
                total=r.total,
                share=r.share,
            )
            for r in report.rows
        ],
    )


def _projection(projection: Projection) -> ProjectionRead:
    lowest = projection.lowest
    return ProjectionRead(
        as_of=projection.as_of,
        horizon_days=projection.horizon_days,
        status=projection.status.value,
        reason=projection.reason,
        quality=[issue_read(i) for i in projection.issues],
        assumptions=list(ASSUMPTIONS),
        starting_balance=projection.starting_balance,
        baseline_period=period_read(projection.baseline_window),
        baseline_daily_income=projection.baseline_daily_income,
        baseline_daily_expense=projection.baseline_daily_expense,
        receivables_delay_days=projection.receivables_delay_days,
        scheduled_inflows=projection.scheduled_inflows,
        scheduled_outflows=projection.scheduled_outflows,
        ending_balance=projection.ending_balance,
        lowest_balance=lowest.balance if lowest is not None else None,
        lowest_on=lowest.day if lowest is not None else None,
        first_negative_on=projection.first_negative_on,
        reserve_amount=projection.reserve_amount,
        first_below_reserve_on=projection.first_below_reserve_on,
        accuracy=AccuracyRead(
            backtests=projection.accuracy.backtests,
            mean_absolute_error=projection.accuracy.mean_absolute_error,
            mean_error=projection.accuracy.mean_error,
        ),
        points=[
            ProjectionPointRead(
                date=p.day,
                scheduled_inflows=p.scheduled_inflows,
                scheduled_outflows=p.scheduled_outflows,
                baseline_net=p.baseline_net,
                balance=p.balance,
                low=p.low,
                high=p.high,
            )
            for p in projection.points
        ],
    )


@router.get("/projection", response_model=ProjectionRead)
def read_projection(ctx: CompanyAccess, db: DbSession, horizon_days: int = 90) -> ProjectionRead:
    """Saldo projetado dia a dia: contas agendadas + média do dia a dia, com margem de erro
    medida no histórico da própria empresa."""
    return _projection(service.projection(db, ctx, horizon_days))


def _parameters(db: DbSession, ctx: CompanyAccess) -> ParametersRead:
    params = service.get_parameters(db, ctx)
    if params is None:
        return ParametersRead(
            min_cash_reserve_days=None,
            target_operating_margin=None,
            max_debt_service_ratio=None,
            updated_at=None,
        )
    return ParametersRead(
        min_cash_reserve_days=params.min_cash_reserve_days,
        target_operating_margin=params.target_operating_margin,
        max_debt_service_ratio=params.max_debt_service_ratio,
        updated_at=params.updated_at,
    )


@router.get("/parameters", response_model=ParametersRead)
def read_parameters(ctx: CompanyAccess, db: DbSession) -> ParametersRead:
    return _parameters(db, ctx)


@router.put("/parameters", response_model=ParametersRead)
def update_parameters(
    payload: ParametersUpdate, ctx: CompanyAdmin, db: DbSession
) -> ParametersRead:
    """Define os parâmetros da empresa. Envie os três campos; `null` desliga o alerta."""
    service.update_parameters(db, ctx, payload)
    return _parameters(db, ctx)
