"""Contratos de entrada e saída do módulo financeiro.

Dinheiro: `Decimal` com no máximo 2 casas, serializado como TEXTO no JSON ("1500.00")
para não perder precisão no frontend. Nunca float.
"""

import uuid
from datetime import date, datetime
from decimal import Decimal
from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field, StringConstraints, model_validator

from app.modules.financial.models import (
    CashAccountKind,
    CashFlowActivity,
    CostBehavior,
    DebtKind,
    DebtStatus,
    EntryKind,
    SettlementStatus,
)

Money = Annotated[Decimal, Field(max_digits=14, decimal_places=2)]
PositiveMoney = Annotated[Decimal, Field(gt=0, max_digits=14, decimal_places=2)]
NonNegativeMoney = Annotated[Decimal, Field(ge=0, max_digits=14, decimal_places=2)]
# Taxa mensal em fração: 0.0299 = 2,99% a.m. Teto de 100% a.m. só barra erro de digitação.
MonthlyRate = Annotated[Decimal, Field(ge=0, le=1, max_digits=7, decimal_places=6)]

Name = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=100)]
Description = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=255)]
Counterparty = Annotated[
    str, StringConstraints(strip_whitespace=True, min_length=1, max_length=150)
]
Notes = Annotated[str, StringConstraints(strip_whitespace=True, max_length=1000)]

MAX_PAGE_SIZE = 200


class _Read(BaseModel):
    model_config = ConfigDict(from_attributes=True)


class Page[T](BaseModel):
    items: list[T]
    total: int
    limit: int
    offset: int


class _NoNullFields(BaseModel):
    """Atualização parcial: campo ausente = não muda. `null` só onde for permitido."""

    _nullable: frozenset[str] = frozenset()

    @model_validator(mode="after")
    def _reject_nulls(self) -> "_NoNullFields":
        for field in self.model_fields_set - self._nullable:
            if getattr(self, field) is None:
                raise ValueError(f"O campo '{field}' não pode ser nulo.")
        return self


# --- Contas de caixa ------------------------------------------------------------------


class CashAccountCreate(BaseModel):
    name: Name
    kind: CashAccountKind
    opening_balance: Money = Decimal("0.00")
    opening_balance_on: date | None = Field(
        default=None, description="Data do saldo inicial. Padrão: hoje."
    )


class CashAccountUpdate(_NoNullFields):
    name: Name | None = None
    kind: CashAccountKind | None = None
    opening_balance: Money | None = None
    opening_balance_on: date | None = None
    is_active: bool | None = None


class CashAccountRead(_Read):
    id: uuid.UUID
    name: str
    kind: CashAccountKind
    opening_balance: Decimal
    opening_balance_on: date
    is_active: bool
    balance: Decimal = Field(description="Saldo inicial + entradas - saídas registradas.")
    created_at: datetime
    updated_at: datetime


# --- Categorias -----------------------------------------------------------------------


class CategoryCreate(BaseModel):
    name: Name
    kind: EntryKind
    parent_id: uuid.UUID | None = None
    cost_behavior: CostBehavior | None = None
    activity: CashFlowActivity = Field(
        default=CashFlowActivity.OPERATING,
        description="operating (dia a dia), investing (equipamentos), financing "
        "(empréstimos e dívidas) ou owner (aportes e retiradas dos sócios).",
    )

    @model_validator(mode="after")
    def _behavior_only_for_operating_expenses(self) -> "CategoryCreate":
        if self.cost_behavior is not None:
            if self.kind is not EntryKind.EXPENSE:
                raise ValueError("Custo fixo/variável só se aplica a despesas.")
            if self.activity is not CashFlowActivity.OPERATING:
                raise ValueError("Custo fixo/variável só se aplica a despesas operacionais.")
        return self


class CategoryUpdate(_NoNullFields):
    _nullable = frozenset({"parent_id", "cost_behavior"})

    name: Name | None = None
    parent_id: uuid.UUID | None = None
    cost_behavior: CostBehavior | None = None
    activity: CashFlowActivity | None = None
    is_active: bool | None = None


class CategoryRead(_Read):
    id: uuid.UUID
    name: str
    kind: EntryKind
    parent_id: uuid.UUID | None
    cost_behavior: CostBehavior | None
    activity: CashFlowActivity
    is_active: bool


# --- Lançamentos e transferências -----------------------------------------------------


class TransactionCreate(BaseModel):
    kind: EntryKind
    amount: PositiveMoney
    occurred_on: date
    cash_account_id: uuid.UUID
    # Obrigatória em lançamentos manuais: dado sem categoria não serve para análise.
    category_id: uuid.UUID
    description: Description


class TransactionUpdate(_NoNullFields):
    amount: PositiveMoney | None = None
    occurred_on: date | None = None
    cash_account_id: uuid.UUID | None = None
    category_id: uuid.UUID | None = None
    description: Description | None = None


TransactionOrigin = Literal["manual", "payable", "receivable", "transfer"]


class TransactionRead(_Read):
    id: uuid.UUID
    kind: EntryKind
    amount: Decimal
    occurred_on: date
    cash_account_id: uuid.UUID
    category_id: uuid.UUID | None
    description: str
    origin: TransactionOrigin
    payable_id: uuid.UUID | None
    receivable_id: uuid.UUID | None
    transfer_id: uuid.UUID | None
    created_by_user_id: uuid.UUID | None
    created_at: datetime


class TransferCreate(BaseModel):
    from_cash_account_id: uuid.UUID
    to_cash_account_id: uuid.UUID
    amount: PositiveMoney
    occurred_on: date
    description: Description = "Transferência entre contas"

    @model_validator(mode="after")
    def _different_accounts(self) -> "TransferCreate":
        if self.from_cash_account_id == self.to_cash_account_id:
            raise ValueError("A conta de origem e a de destino devem ser diferentes.")
        return self


class TransferRead(BaseModel):
    transfer_id: uuid.UUID
    outgoing: TransactionRead
    incoming: TransactionRead


# --- Contas a pagar / a receber -------------------------------------------------------


class TitleCreate(BaseModel):
    description: Description
    counterparty: Counterparty | None = None
    amount: PositiveMoney
    issued_on: date | None = None
    due_on: date
    category_id: uuid.UUID | None = None
    notes: Notes | None = None

    @model_validator(mode="after")
    def _due_after_issue(self) -> "TitleCreate":
        if self.issued_on is not None and self.due_on < self.issued_on:
            raise ValueError("O vencimento não pode ser anterior à emissão.")
        return self


class TitleUpdate(_NoNullFields):
    _nullable = frozenset({"counterparty", "issued_on", "category_id", "notes"})

    description: Description | None = None
    counterparty: Counterparty | None = None
    amount: PositiveMoney | None = None
    issued_on: date | None = None
    due_on: date | None = None
    category_id: uuid.UUID | None = None
    notes: Notes | None = None


class SettlementCreate(BaseModel):
    cash_account_id: uuid.UUID
    amount: PositiveMoney | None = Field(
        default=None, description="Padrão: o valor que falta. Menor que isso = parcial."
    )
    occurred_on: date | None = Field(default=None, description="Padrão: hoje.")
    description: Description | None = None


class TitleRead(_Read):
    id: uuid.UUID
    description: str
    counterparty: str | None
    amount: Decimal
    settled_amount: Decimal
    outstanding_amount: Decimal
    issued_on: date | None
    due_on: date
    status: SettlementStatus
    is_overdue: bool
    category_id: uuid.UUID | None
    notes: str | None
    debt_id: uuid.UUID | None = None
    installment_number: int | None = None
    created_at: datetime
    updated_at: datetime


class TitleDetail(TitleRead):
    settlements: list[TransactionRead]


TitleStatusFilter = Literal["open", "partially_settled", "settled", "cancelled", "overdue"]


# --- Dívidas --------------------------------------------------------------------------


class InstallmentSchedule(BaseModel):
    """Gera as parcelas como contas a pagar mensais de mesmo valor."""

    installment_amount: PositiveMoney
    first_due_on: date
    category_id: uuid.UUID | None = None


class DebtCreate(BaseModel):
    creditor: Counterparty
    description: Description | None = None
    kind: DebtKind
    principal_amount: PositiveMoney
    monthly_interest_rate: MonthlyRate | None = None
    contracted_on: date
    installments_count: int | None = Field(default=None, gt=0, le=600)
    reported_balance: NonNegativeMoney | None = None
    reported_balance_on: date | None = None
    schedule: InstallmentSchedule | None = None

    @model_validator(mode="after")
    def _consistency(self) -> "DebtCreate":
        if self.schedule is not None and self.installments_count is None:
            raise ValueError("Informe installments_count para gerar as parcelas.")
        if self.reported_balance_on is not None and self.reported_balance is None:
            raise ValueError("reported_balance_on exige reported_balance.")
        return self


class DebtUpdate(_NoNullFields):
    _nullable = frozenset(
        {"description", "monthly_interest_rate", "reported_balance", "reported_balance_on"}
    )

    creditor: Counterparty | None = None
    description: Description | None = None
    kind: DebtKind | None = None
    monthly_interest_rate: MonthlyRate | None = None
    status: DebtStatus | None = None
    reported_balance: NonNegativeMoney | None = None
    reported_balance_on: date | None = None


OutstandingSource = Literal["installments", "reported", "unknown"]


class DebtRead(_Read):
    id: uuid.UUID
    creditor: str
    description: str | None
    kind: DebtKind
    principal_amount: Decimal
    monthly_interest_rate: Decimal | None
    contracted_on: date
    installments_count: int | None
    reported_balance: Decimal | None
    reported_balance_on: date | None
    status: DebtStatus
    outstanding_amount: Decimal | None = Field(
        description="Saldo devedor: soma das parcelas em aberto ou o saldo informado."
    )
    outstanding_source: OutstandingSource
    installments_open: int
    installments_settled: int
    created_at: datetime
    updated_at: datetime
