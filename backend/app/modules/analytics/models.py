"""Parâmetros financeiros da empresa.

São eles que tornam a análise PESSOAL: 20 dias de caixa é alerta para quem definiu
reserva de 30 dias e é normal para quem definiu 15. Todos são opcionais; sem o
parâmetro, o alerta correspondente não é avaliado e a API informa o que falta
definir. O sistema não presume metas pelo usuário.
"""

import uuid
from decimal import Decimal

from sqlalchemy import CheckConstraint, ForeignKey, Numeric
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base, TimestampMixin

# Razões em fração decimal com 4 casas: 0.1500 = 15%.
Ratio = Numeric(5, 4)


class FinancialParameters(TimestampMixin, Base):
    """Uma linha por empresa (a chave primária é a própria empresa)."""

    __tablename__ = "financial_parameters"
    __table_args__ = (
        CheckConstraint(
            "min_cash_reserve_days IS NULL OR min_cash_reserve_days BETWEEN 0 AND 365",
            name="reserve_days_range",
        ),
        CheckConstraint(
            "target_operating_margin IS NULL OR target_operating_margin BETWEEN 0 AND 1",
            name="target_margin_range",
        ),
        CheckConstraint(
            "max_debt_service_ratio IS NULL OR max_debt_service_ratio BETWEEN 0 AND 1",
            name="debt_service_range",
        ),
    )

    company_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("companies.id"), primary_key=True)
    # Reserva mínima de caixa, em dias de saídas. Dias (e não reais) porque acompanham o
    # tamanho do negócio: R$ 5.000 é muito para um MEI e pouco para uma EPP.
    min_cash_reserve_days: Mapped[int | None]
    # Meta para (resultado operacional de caixa / entradas operacionais).
    target_operating_margin: Mapped[Decimal | None] = mapped_column(Ratio)
    # Limite para (parcelas de dívida pagas / entradas operacionais) no período.
    max_debt_service_ratio: Mapped[Decimal | None] = mapped_column(Ratio)
    updated_by_user_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("users.id", ondelete="SET NULL")
    )
