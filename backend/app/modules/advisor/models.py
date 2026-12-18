"""Diagnósticos gravados e o que a empresa decidiu sobre cada sugestão.

Indicadores e alertas são recalculados a cada consulta (Etapa 4). O diagnóstico é
diferente: ele registra O QUE FOI SUGERIDO E COM BASE EM QUÊ naquele momento. Os dados
mudam (um lançamento corrigido, uma conta paga), então a evidência é copiada para
`snapshot` em vez de referenciada. Isso permite, depois, comparar o que foi sugerido com
o que aconteceu, e medir se as sugestões ajudam: é a pergunta que o piloto interno
precisa responder.
"""

import uuid
from datetime import date, datetime
from enum import StrEnum
from typing import Any

from sqlalchemy import (
    CheckConstraint,
    DateTime,
    ForeignKey,
    ForeignKeyConstraint,
    Index,
    String,
    UniqueConstraint,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.base import Base, TimestampMixin, UUIDPrimaryKeyMixin, company_scoped_unique, str_enum
from app.modules.advisor.rules import Priority


class RecommendationStatus(StrEnum):
    OPEN = "open"  # ainda sem decisão
    ACCEPTED = "accepted"  # a empresa vai seguir
    DISMISSED = "dismissed"  # não cabe (o motivo em `status_note` é o retorno mais útil)
    DONE = "done"  # feito


class FinancialDiagnosis(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    __tablename__ = "financial_diagnoses"
    __table_args__ = (
        company_scoped_unique(),
        Index("ix_financial_diagnoses_company_id_created_at", "company_id", "created_at"),
    )

    company_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("companies.id"), nullable=False)
    as_of: Mapped[date]
    period_start: Mapped[date | None]  # período efetivo dos indicadores (None: sem dados)
    period_end: Mapped[date | None]
    # Indicadores, parâmetros, alertas, qualidade e projeção daquele momento.
    snapshot: Mapped[dict[str, Any]] = mapped_column(JSONB)
    created_by_user_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("users.id", ondelete="SET NULL")
    )

    recommendations: Mapped[list["Recommendation"]] = relationship(
        order_by="Recommendation.position",
        viewonly=True,
    )


class Recommendation(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    __tablename__ = "recommendations"
    __table_args__ = (
        company_scoped_unique(),
        ForeignKeyConstraint(
            ["company_id", "diagnosis_id"],
            ["financial_diagnoses.company_id", "financial_diagnoses.id"],
            ondelete="CASCADE",
        ),
        UniqueConstraint("diagnosis_id", "position"),
        CheckConstraint("position >= 0", name="position_non_negative"),
    )

    company_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("companies.id"), nullable=False)
    diagnosis_id: Mapped[uuid.UUID] = mapped_column(index=True)
    position: Mapped[int]  # ordem de exibição (prioridade)
    code: Mapped[str] = mapped_column(String(50))
    alert_code: Mapped[str] = mapped_column(String(50))
    priority: Mapped[Priority] = mapped_column(str_enum(Priority, "priority"))
    title: Mapped[str] = mapped_column(String(150))
    message: Mapped[str] = mapped_column(String(1000))
    actions: Mapped[list[str]] = mapped_column(JSONB)
    figures: Mapped[dict[str, str]] = mapped_column(JSONB)
    status: Mapped[RecommendationStatus] = mapped_column(
        str_enum(RecommendationStatus, "status"),
        default=RecommendationStatus.OPEN,
        server_default=RecommendationStatus.OPEN.value,
    )
    status_note: Mapped[str | None] = mapped_column(String(500))
    status_changed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    status_changed_by_user_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("users.id", ondelete="SET NULL")
    )
