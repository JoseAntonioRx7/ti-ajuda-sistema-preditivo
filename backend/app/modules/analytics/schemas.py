"""Contratos da API de indicadores.

Valores em reais e razões trafegam como TEXTO ("1500.00", "0.1500"), como no módulo
financeiro. Razões são frações: "0.1500" = 15%.
"""

import uuid
from datetime import date, datetime
from decimal import Decimal
from typing import Annotated, Literal

from pydantic import BaseModel, Field

from app.modules.financial.models import CashFlowActivity, CostBehavior, EntryKind

Ratio = Annotated[Decimal, Field(ge=0, le=1, max_digits=5, decimal_places=4)]


class PeriodRead(BaseModel):
    start: date
    end: date
    days: int


class IssueRead(BaseModel):
    code: str
    severity: Literal["blocking", "warning", "info"]
    message: str
    blocks: list[str]
    warns: list[str]
    details: dict[str, str]


class IndicatorRead(BaseModel):
    code: str
    label: str
    unit: Literal["brl", "ratio", "days"]
    value: Decimal | None
    status: Literal["ok", "warning", "unavailable"]
    formula: str
    limitation: str | None
    reason: str | None = Field(description="Por que não foi calculado (status unavailable).")
    issues: list[str] = Field(description="Problemas de qualidade que afetam o indicador.")
    details: dict[str, str]


class SummaryRead(BaseModel):
    as_of: date
    requested_period: PeriodRead
    analyzed_period: PeriodRead | None = Field(
        description="O período pedido, a partir do início dos registros da empresa."
    )
    quality: list[IssueRead]
    period: list[IndicatorRead]
    position: list[IndicatorRead] = Field(description="Situação na data de hoje.")


class AlertRead(BaseModel):
    code: str
    severity: Literal["critical", "warning"]
    title: str
    message: str
    evidence: dict[str, str]


class NotEvaluatedRead(BaseModel):
    code: str
    reason: str


class AlertReportRead(BaseModel):
    as_of: date
    analyzed_period: PeriodRead | None
    alerts: list[AlertRead]
    not_evaluated: list[NotEvaluatedRead]
    missing_parameters: list[str]
    quality: list[IssueRead]


class MonthRead(BaseModel):
    month: date
    start: date
    end: date
    partial: bool
    has_entries: bool
    operating_income: Decimal
    operating_expenses: Decimal
    operating_result: Decimal
    investing_net: Decimal
    financing_net: Decimal
    owner_net: Decimal
    net_cash_flow: Decimal
    closing_balance: Decimal


class MonthlyRead(BaseModel):
    requested_period: PeriodRead
    analyzed_period: PeriodRead | None
    months: list[MonthRead]


class CategoryTotalRead(BaseModel):
    category_id: uuid.UUID | None
    name: str
    parent_id: uuid.UUID | None
    kind: EntryKind
    activity: CashFlowActivity
    cost_behavior: CostBehavior | None
    total: Decimal
    share: Decimal = Field(description="Fatia dentro do mesmo tipo e natureza.")


class CategoryBreakdownRead(BaseModel):
    requested_period: PeriodRead
    analyzed_period: PeriodRead | None
    categories: list[CategoryTotalRead]


class ParametersRead(BaseModel):
    min_cash_reserve_days: int | None
    target_operating_margin: Decimal | None
    max_debt_service_ratio: Decimal | None
    updated_at: datetime | None = Field(description="Nulo enquanto nada foi definido.")


class ParametersUpdate(BaseModel):
    """Substitui os três parâmetros. `null` = parâmetro não definido (alerta desligado).

    Todos os campos são obrigatórios no corpo, mesmo quando nulos: assim, esquecer um
    campo nunca apaga um parâmetro sem querer.
    """

    min_cash_reserve_days: int | None = Field(
        ge=0, le=365, description="Reserva mínima de caixa, em dias de saídas."
    )
    target_operating_margin: Ratio | None = Field(
        description="Meta de margem operacional de caixa (0.15 = 15%)."
    )
    max_debt_service_ratio: Ratio | None = Field(
        description="Fatia máxima das entradas que pode ir para dívidas (0.30 = 30%)."
    )


class ProjectionPointRead(BaseModel):
    date: date
    scheduled_inflows: Decimal
    scheduled_outflows: Decimal
    baseline_net: Decimal
    balance: Decimal
    low: Decimal | None
    high: Decimal | None


class AccuracyRead(BaseModel):
    backtests: int = Field(description="Quantas vezes o método foi testado contra o passado.")
    mean_absolute_error: Decimal | None = Field(
        description="Erro médio, em reais, no horizonte inteiro. Nulo com menos de 3 testes."
    )
    mean_error: Decimal | None = Field(
        description="Viés: positivo = o realizado foi melhor que o projetado (projeção "
        "pessimista); negativo = otimista."
    )


class ProjectionRead(BaseModel):
    as_of: date
    horizon_days: int
    status: Literal["ok", "warning", "unavailable"]
    reason: str | None
    quality: list[IssueRead]
    assumptions: list[str]
    starting_balance: Decimal
    baseline_period: PeriodRead | None
    baseline_daily_income: Decimal | None
    baseline_daily_expense: Decimal | None
    receivables_delay_days: int
    scheduled_inflows: Decimal
    scheduled_outflows: Decimal
    ending_balance: Decimal | None
    lowest_balance: Decimal | None
    lowest_on: date | None
    first_negative_on: date | None
    reserve_amount: Decimal | None = Field(
        description="Reserva mínima em reais (parâmetro em dias x ritmo de saídas)."
    )
    first_below_reserve_on: date | None
    accuracy: AccuracyRead
    points: list[ProjectionPointRead]
