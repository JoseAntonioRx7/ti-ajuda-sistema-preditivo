"""Fatos agregados lidos do banco: a única entrada dos cálculos.

Separar "ler" de "calcular" permite testar indicadores, qualidade e alertas com números
escritos à mão, sem banco, e garante que o cálculo não faz consultas escondidas.
"""

import uuid
from collections.abc import Iterable
from dataclasses import dataclass
from datetime import date
from decimal import Decimal

from app.modules.analytics.periods import Period
from app.modules.financial.models import CashFlowActivity, CostBehavior, EntryKind

ZERO = Decimal("0.00")


@dataclass(frozen=True)
class FlowRow:
    """Soma de lançamentos realizados (sem transferências) de um mesmo grupo."""

    kind: EntryKind
    activity: CashFlowActivity
    cost_behavior: CostBehavior | None
    total: Decimal
    month: date | None = None
    category_id: uuid.UUID | None = None


@dataclass(frozen=True)
class FlowTotals:
    operating_income: Decimal = ZERO
    fixed_expenses: Decimal = ZERO
    variable_expenses: Decimal = ZERO
    unclassified_expenses: Decimal = ZERO  # sem categoria ou sem fixo/variável
    investing_inflows: Decimal = ZERO
    investing_outflows: Decimal = ZERO
    financing_inflows: Decimal = ZERO
    financing_outflows: Decimal = ZERO  # parcelas e pagamentos de dívidas
    owner_inflows: Decimal = ZERO
    owner_outflows: Decimal = ZERO

    @property
    def operating_expenses(self) -> Decimal:
        return self.fixed_expenses + self.variable_expenses + self.unclassified_expenses

    @property
    def operating_result(self) -> Decimal:
        return self.operating_income - self.operating_expenses

    @property
    def net_cash_flow(self) -> Decimal:
        return (
            self.operating_result
            + self.investing_inflows
            - self.investing_outflows
            + self.financing_inflows
            - self.financing_outflows
            + self.owner_inflows
            - self.owner_outflows
        )

    @classmethod
    def of(cls, rows: Iterable[FlowRow]) -> "FlowTotals":
        sums: dict[str, Decimal] = {}

        def add(field: str, value: Decimal) -> None:
            sums[field] = sums.get(field, ZERO) + value

        for row in rows:
            income = row.kind is EntryKind.INCOME
            if row.activity is CashFlowActivity.OPERATING:
                if income:
                    add("operating_income", row.total)
                elif row.cost_behavior is CostBehavior.FIXED:
                    add("fixed_expenses", row.total)
                elif row.cost_behavior is CostBehavior.VARIABLE:
                    add("variable_expenses", row.total)
                else:
                    add("unclassified_expenses", row.total)
            else:
                direction = "inflows" if income else "outflows"
                add(f"{row.activity.value}_{direction}", row.total)
        return cls(**sums)


@dataclass(frozen=True)
class TitleDelay:
    """Liquidações no período, ponderadas pelo valor: soma de (valor x dias após o vencimento)."""

    weighted_days: Decimal = ZERO
    amount: Decimal = ZERO


@dataclass(frozen=True)
class ReceivablesDue:
    """Contas a receber que venceram no período e quanto delas não entrou até o fim dele."""

    due_amount: Decimal = ZERO
    unpaid_amount: Decimal = ZERO


@dataclass(frozen=True)
class TitlePosition:
    open_amount: Decimal = ZERO
    open_count: int = 0
    overdue_amount: Decimal = ZERO
    overdue_count: int = 0


@dataclass(frozen=True)
class DebtPosition:
    known_outstanding: Decimal = ZERO
    active_count: int = 0
    unknown_count: int = 0  # dívidas ativas sem parcelas nem saldo informado


@dataclass(frozen=True)
class PeriodFacts:
    requested: Period
    effective: Period | None  # o pedido, recortado ao início dos registros
    tracking_start: date | None
    flows: FlowTotals
    months_with_entries: frozenset[date]  # primeiro dia de cada mês com lançamentos
    closing_balance: Decimal | None
    receivable_delay: TitleDelay
    payable_delay: TitleDelay
    receivables_due: ReceivablesDue


@dataclass(frozen=True)
class PositionFacts:
    today: date
    has_accounts: bool
    cash_balance: Decimal
    last_entry_on: date | None
    negative_cash_accounts: tuple[str, ...]  # contas "dinheiro" que ficaram negativas
    receivables: TitlePosition
    payables: TitlePosition
    debts: DebtPosition
