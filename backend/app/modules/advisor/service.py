"""Diagnóstico: alertas de hoje + sugestões calculadas, e a gravação de ambos."""

import uuid
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.orm import Session, selectinload

from app.core.exceptions import NotFoundError
from app.modules.advisor.models import FinancialDiagnosis, Recommendation, RecommendationStatus
from app.modules.advisor.rules import AdviceFacts, Suggestion, advise
from app.modules.advisor.schemas import RecommendationUpdate
from app.modules.analytics import data
from app.modules.analytics import service as analytics
from app.modules.analytics.alerts import AlertReport, ParameterValues
from app.modules.audit import service as audit
from app.modules.audit.models import AuditAction
from app.modules.companies.dependencies import CompanyContext
from app.modules.financial.common import snapshot

DIAGNOSIS_NOT_FOUND = "Diagnóstico não encontrado."
RECOMMENDATION_NOT_FOUND = "Sugestão não encontrada."
_STATUS_FIELDS = ("status", "status_note")


@dataclass(frozen=True)
class Advice:
    report: AlertReport
    params: ParameterValues
    suggestions: list[Suggestion]


def current(session: Session, ctx: CompanyContext) -> Advice:
    """Alertas e sugestões de agora, sem gravar nada."""
    params = analytics.parameter_values(session, ctx)
    report = analytics.alert_report(session, ctx)
    projection = report.projection
    horizon_end = (
        projection.as_of + timedelta(days=projection.horizon_days)
        if projection is not None
        else report.summary.as_of
    )
    payables = data.open_payables(session, ctx.company_id, horizon_end)
    return Advice(report, params, advise(AdviceFacts(report, payables)))


def _text(value: object) -> str | None:
    return None if value is None else str(value)


def _snapshot(advice: Advice) -> dict[str, Any]:
    """A evidência daquele momento, em JSON (dinheiro e razões como texto)."""
    summary, params, projection = advice.report.summary, advice.params, advice.report.projection
    lowest = projection.lowest if projection is not None else None
    return {
        "parameters": {
            "min_cash_reserve_days": params.min_cash_reserve_days,
            "target_operating_margin": _text(params.target_operating_margin),
            "max_debt_service_ratio": _text(params.max_debt_service_ratio),
        },
        "indicators": {
            i.code.value: {"value": _text(i.value), "status": i.status.value}
            for i in (*summary.period, *summary.position)
        },
        "quality": [
            {"code": q.code, "severity": q.severity.value, "message": q.message}
            for q in summary.quality
        ],
        "alerts": [
            {
                "code": a.code,
                "severity": a.severity.value,
                "title": a.title,
                "message": a.message,
                "evidence": a.evidence,
            }
            for a in advice.report.alerts
        ],
        "not_evaluated": [
            {"code": n.code, "reason": n.reason} for n in advice.report.not_evaluated
        ],
        "missing_parameters": advice.report.missing_parameters,
        "projection": None
        if projection is None
        else {
            "horizon_days": projection.horizon_days,
            "status": projection.status.value,
            "reason": projection.reason,
            "starting_balance": _text(projection.starting_balance),
            "ending_balance": _text(projection.ending_balance),
            "lowest_balance": _text(lowest.balance if lowest else None),
            "lowest_on": _text(lowest.day.isoformat() if lowest else None),
            "first_negative_on": _text(
                projection.first_negative_on.isoformat() if projection.first_negative_on else None
            ),
            "backtests": projection.accuracy.backtests,
            "mean_absolute_error": _text(projection.accuracy.mean_absolute_error),
        },
    }


def create(session: Session, ctx: CompanyContext) -> FinancialDiagnosis:
    advice = current(session, ctx)
    effective = advice.report.summary.effective
    diagnosis = FinancialDiagnosis(
        company_id=ctx.company_id,
        as_of=advice.report.summary.as_of,
        period_start=effective.start if effective else None,
        period_end=effective.end if effective else None,
        snapshot=_snapshot(advice),
        created_by_user_id=ctx.user.id,
    )
    session.add(diagnosis)
    session.flush()
    for position, s in enumerate(advice.suggestions):
        session.add(
            Recommendation(
                company_id=ctx.company_id,
                diagnosis_id=diagnosis.id,
                position=position,
                code=s.code,
                alert_code=s.alert_code,
                priority=s.priority,
                title=s.title,
                message=s.message,
                actions=list(s.actions),
                figures=s.figures,
            )
        )
    audit.record(
        session,
        action=AuditAction.CREATE,
        entity_type="financial_diagnosis",
        entity_id=diagnosis.id,
        company_id=ctx.company_id,
        actor_user_id=ctx.user.id,
        changes={"recommendations": len(advice.suggestions)},
    )
    session.commit()
    return get(session, ctx, diagnosis.id)


@dataclass(frozen=True)
class DiagnosisListItem:
    diagnosis: FinancialDiagnosis
    total: int
    high: int
    open: int


def list_recent(session: Session, ctx: CompanyContext, limit: int) -> list[DiagnosisListItem]:
    rec = Recommendation
    counts = (
        select(
            rec.diagnosis_id,
            func.count().label("total"),
            func.count().filter(rec.priority == "high").label("high"),
            func.count().filter(rec.status == RecommendationStatus.OPEN).label("open"),
        )
        .where(rec.company_id == ctx.company_id)
        .group_by(rec.diagnosis_id)
        .subquery()
    )
    rows = session.execute(
        select(
            FinancialDiagnosis,
            func.coalesce(counts.c.total, 0),
            func.coalesce(counts.c.high, 0),
            func.coalesce(counts.c.open, 0),
        )
        .outerjoin(counts, counts.c.diagnosis_id == FinancialDiagnosis.id)
        .where(FinancialDiagnosis.company_id == ctx.company_id)
        .order_by(FinancialDiagnosis.created_at.desc(), FinancialDiagnosis.id)
        .limit(limit)
    ).all()
    return [DiagnosisListItem(d, total, high, open_) for d, total, high, open_ in rows]


def get(session: Session, ctx: CompanyContext, diagnosis_id: uuid.UUID) -> FinancialDiagnosis:
    diagnosis = session.scalar(
        select(FinancialDiagnosis)
        .options(selectinload(FinancialDiagnosis.recommendations))
        .where(
            FinancialDiagnosis.company_id == ctx.company_id,
            FinancialDiagnosis.id == diagnosis_id,
        )
        .execution_options(populate_existing=True)
    )
    if diagnosis is None:
        raise NotFoundError(DIAGNOSIS_NOT_FOUND)
    return diagnosis


def update_recommendation(
    session: Session,
    ctx: CompanyContext,
    diagnosis_id: uuid.UUID,
    recommendation_id: uuid.UUID,
    payload: RecommendationUpdate,
) -> Recommendation:
    recommendation = session.scalar(
        select(Recommendation).where(
            Recommendation.company_id == ctx.company_id,
            Recommendation.diagnosis_id == diagnosis_id,
            Recommendation.id == recommendation_id,
        )
    )
    if recommendation is None:
        raise NotFoundError(RECOMMENDATION_NOT_FOUND)
    before = snapshot(recommendation, _STATUS_FIELDS)
    recommendation.status = RecommendationStatus(payload.status)
    recommendation.status_note = payload.note
    session.flush()
    changes = audit.diff(before, snapshot(recommendation, _STATUS_FIELDS))
    if changes:
        recommendation.status_changed_at = datetime.now(UTC)
        recommendation.status_changed_by_user_id = ctx.user.id
        audit.record(
            session,
            action=AuditAction.UPDATE,
            entity_type="recommendation",
            entity_id=recommendation.id,
            company_id=ctx.company_id,
            actor_user_id=ctx.user.id,
            changes=changes,
        )
    session.commit()
    session.refresh(recommendation)
    return recommendation
