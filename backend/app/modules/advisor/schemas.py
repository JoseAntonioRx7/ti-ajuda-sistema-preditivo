"""Contratos da API de diagnóstico. Valores em reais e razões trafegam como texto."""

import uuid
from datetime import date, datetime
from typing import Any, Literal

from pydantic import BaseModel, Field

from app.modules.analytics.schemas import IssueRead, NotEvaluatedRead, PeriodRead

PriorityName = Literal["high", "medium", "low"]
StatusName = Literal["open", "accepted", "dismissed", "done"]


class SuggestionRead(BaseModel):
    code: str
    alert_code: str = Field(description="O alerta que originou a sugestão.")
    priority: PriorityName
    title: str
    message: str = Field(description="O que está acontecendo e o tamanho do problema.")
    actions: list[str] = Field(description="Opções concretas, cada uma com o valor calculado.")
    figures: dict[str, str] = Field(description="Os números usados, para conferência.")


class CurrentAdviceRead(BaseModel):
    """Sugestões de agora, sem gravar nada."""

    as_of: date
    analyzed_period: PeriodRead | None
    suggestions: list[SuggestionRead]
    missing_parameters: list[str]
    not_evaluated: list[NotEvaluatedRead]
    quality: list[IssueRead]
    assumptions: list[str]


class RecommendationRead(SuggestionRead):
    id: uuid.UUID
    position: int
    status: StatusName
    status_note: str | None
    status_changed_at: datetime | None


class DiagnosisRead(BaseModel):
    id: uuid.UUID
    as_of: date
    analyzed_period: PeriodRead | None
    created_at: datetime
    created_by_user_id: uuid.UUID | None
    recommendations: list[RecommendationRead]
    snapshot: dict[str, Any] = Field(
        description="Indicadores, parâmetros, alertas, qualidade e projeção daquele momento."
    )
    assumptions: list[str]


class DiagnosisSummaryRead(BaseModel):
    id: uuid.UUID
    as_of: date
    created_at: datetime
    recommendations: int
    high_priority: int
    open: int


class RecommendationUpdate(BaseModel):
    status: StatusName
    note: str | None = Field(
        default=None,
        max_length=500,
        description="Por que foi aceita ou descartada. O motivo do descarte ajuda a "
        "melhorar as regras.",
    )
