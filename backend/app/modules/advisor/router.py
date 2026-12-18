"""Rotas de diagnóstico, sob /companies/{company_id}/diagnoses.

Ler: qualquer participante (viewer+). Gerar um diagnóstico e registrar a decisão sobre
uma sugestão: member+, como os lançamentos.
"""

import uuid
from typing import Annotated

from fastapi import APIRouter, Query, status

from app.modules.advisor import service
from app.modules.advisor.models import FinancialDiagnosis, Recommendation
from app.modules.advisor.rules import ASSUMPTIONS, Suggestion
from app.modules.advisor.schemas import (
    CurrentAdviceRead,
    DiagnosisRead,
    DiagnosisSummaryRead,
    RecommendationRead,
    RecommendationUpdate,
    SuggestionRead,
)
from app.modules.analytics.router import issue_read, period_read
from app.modules.analytics.schemas import NotEvaluatedRead, PeriodRead
from app.modules.authentication.dependencies import DbSession
from app.modules.companies.dependencies import CompanyAccess, CompanyMember

router = APIRouter(prefix="/companies/{company_id}/diagnoses", tags=["diagnóstico"])


def _suggestion(s: Suggestion) -> SuggestionRead:
    return SuggestionRead(
        code=s.code,
        alert_code=s.alert_code,
        priority=s.priority.value,
        title=s.title,
        message=s.message,
        actions=list(s.actions),
        figures=s.figures,
    )


def _recommendation(r: Recommendation) -> RecommendationRead:
    return RecommendationRead(
        id=r.id,
        position=r.position,
        code=r.code,
        alert_code=r.alert_code,
        priority=r.priority.value,
        title=r.title,
        message=r.message,
        actions=r.actions,
        figures=r.figures,
        status=r.status.value,
        status_note=r.status_note,
        status_changed_at=r.status_changed_at,
    )


def _diagnosis(d: FinancialDiagnosis) -> DiagnosisRead:
    period = None
    if d.period_start is not None and d.period_end is not None:
        days = (d.period_end - d.period_start).days + 1
        period = PeriodRead(start=d.period_start, end=d.period_end, days=days)
    return DiagnosisRead(
        id=d.id,
        as_of=d.as_of,
        analyzed_period=period,
        created_at=d.created_at,
        created_by_user_id=d.created_by_user_id,
        recommendations=[_recommendation(r) for r in d.recommendations],
        snapshot=d.snapshot,
        assumptions=list(ASSUMPTIONS),
    )


@router.get("/current", response_model=CurrentAdviceRead)
def read_current(ctx: CompanyAccess, db: DbSession) -> CurrentAdviceRead:
    """Sugestões calculadas agora, sem gravar. Para guardar o registro, use POST."""
    advice = service.current(db, ctx)
    report = advice.report
    return CurrentAdviceRead(
        as_of=report.summary.as_of,
        analyzed_period=period_read(report.summary.effective),
        suggestions=[_suggestion(s) for s in advice.suggestions],
        missing_parameters=report.missing_parameters,
        not_evaluated=[
            NotEvaluatedRead(code=n.code, reason=n.reason) for n in report.not_evaluated
        ],
        quality=[issue_read(i) for i in report.summary.quality],
        assumptions=list(ASSUMPTIONS),
    )


@router.post("", response_model=DiagnosisRead, status_code=status.HTTP_201_CREATED)
def create_diagnosis(ctx: CompanyMember, db: DbSession) -> DiagnosisRead:
    """Grava o diagnóstico de agora, com a evidência usada, para acompanhar as decisões."""
    return _diagnosis(service.create(db, ctx))


@router.get("", response_model=list[DiagnosisSummaryRead])
def list_diagnoses(
    ctx: CompanyAccess, db: DbSession, limit: Annotated[int, Query(ge=1, le=100)] = 20
) -> list[DiagnosisSummaryRead]:
    """Diagnósticos gravados, do mais recente para o mais antigo."""
    return [
        DiagnosisSummaryRead(
            id=item.diagnosis.id,
            as_of=item.diagnosis.as_of,
            created_at=item.diagnosis.created_at,
            recommendations=item.total,
            high_priority=item.high,
            open=item.open,
        )
        for item in service.list_recent(db, ctx, limit)
    ]


@router.get("/{diagnosis_id}", response_model=DiagnosisRead)
def read_diagnosis(diagnosis_id: uuid.UUID, ctx: CompanyAccess, db: DbSession) -> DiagnosisRead:
    return _diagnosis(service.get(db, ctx, diagnosis_id))


@router.patch(
    "/{diagnosis_id}/recommendations/{recommendation_id}", response_model=RecommendationRead
)
def update_recommendation(
    diagnosis_id: uuid.UUID,
    recommendation_id: uuid.UUID,
    payload: RecommendationUpdate,
    ctx: CompanyMember,
    db: DbSession,
) -> RecommendationRead:
    """Registra a decisão da empresa sobre a sugestão (aceita, descartada, feita)."""
    return _recommendation(
        service.update_recommendation(db, ctx, diagnosis_id, recommendation_id, payload)
    )
