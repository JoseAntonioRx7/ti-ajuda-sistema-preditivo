"""Modelos do módulo financeiro.

Princípio central: separar o que JÁ ACONTECEU do que PODERÁ ACONTECER.

- `FinancialTransaction`: somente dinheiro que efetivamente entrou ou saiu (regime de caixa).
- `AccountPayable` / `AccountReceivable`: obrigações futuras. Não são saldo.
- A liquidação de um título gera uma `FinancialTransaction` vinculada a ele.
  O valor liquidado é a soma desses lançamentos (fonte única de verdade).
- "Vencido" não é armazenado: é derivado de `due_on` e `status`.
- Transferência entre contas da própria empresa = dois lançamentos (saída na origem,
  entrada no destino) com o mesmo `transfer_id`. Não é receita nem despesa: os
  indicadores devem ignorar lançamentos com `transfer_id`.
- A natureza do fluxo (`CashFlowActivity`) fica na categoria. Pagamento de parcela de
  dívida (conta a pagar com `debt_id`) é sempre financiamento, qualquer que seja a
  categoria.

Isolamento: toda tabela possui `company_id` e UNIQUE (company_id, id). Referências
entre tabelas usam FKs compostas, impedindo vínculos entre empresas diferentes.
"""

import uuid
from datetime import date
from decimal import Decimal
from enum import StrEnum

from sqlalchemy import (
    CheckConstraint,
    ForeignKey,
    ForeignKeyConstraint,
    Index,
    Numeric,
    String,
    UniqueConstraint,
)
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import (
    Base,
    Money,
    TimestampMixin,
    UUIDPrimaryKeyMixin,
    company_scoped_unique,
    str_enum,
)


class EntryKind(StrEnum):
    INCOME = "income"
    EXPENSE = "expense"


class CashAccountKind(StrEnum):
    CASH = "cash"  # dinheiro físico
    BANK = "bank"  # conta bancária
    DIGITAL_WALLET = "digital_wallet"  # carteiras digitais, maquininhas


class CostBehavior(StrEnum):
    """Como a despesa reage ao volume de vendas. Base do ponto de equilíbrio (Etapa 4)."""

    FIXED = "fixed"  # não muda com as vendas (aluguel, internet)
    VARIABLE = "variable"  # acompanha as vendas (mercadoria, taxa de maquininha)


class CashFlowActivity(StrEnum):
    """Natureza do fluxo, como na DFC (demonstração dos fluxos de caixa).

    Só o fluxo OPERACIONAL entra em faturamento, margem e ponto de equilíbrio. Sem esta
    separação, um empréstimo recebido vira "receita" e a compra de um forno vira
    "despesa do mês", distorcendo exatamente os números que orientam as sugestões.
    """

    OPERATING = "operating"  # vendas, aluguel, insumos, salários, pró-labore
    INVESTING = "investing"  # compra/venda de equipamentos, veículos, reformas
    FINANCING = "financing"  # empréstimos recebidos e pagamento de dívidas
    # Aportes e retiradas dos sócios. Na DFC entrariam em "financiamento"; ficam à parte
    # porque misturar dinheiro pessoal com o da empresa é um problema central do
    # microempreendedor, e porque retirada não é dívida (não entra no comprometimento).
    OWNER = "owner"


class SettlementStatus(StrEnum):
    OPEN = "open"
    PARTIALLY_SETTLED = "partially_settled"
    SETTLED = "settled"
    CANCELLED = "cancelled"


class DebtKind(StrEnum):
    LOAN = "loan"
    FINANCING = "financing"
    OVERDRAFT = "overdraft"  # cheque especial
    CREDIT_CARD = "credit_card"
    SUPPLIER = "supplier"
    TAX = "tax"  # parcelamentos de tributos
    OTHER = "other"


class DebtStatus(StrEnum):
    ACTIVE = "active"
    SETTLED = "settled"
    RENEGOTIATED = "renegotiated"
    CANCELLED = "cancelled"


def _company_fk() -> Mapped[uuid.UUID]:
    return mapped_column(ForeignKey("companies.id"), nullable=False)


class CashAccount(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    """Onde o dinheiro está: caixa, banco ou carteira digital.

    O saldo inicial é indispensável para calcular o saldo disponível; sem ele,
    receitas - despesas representam apenas a variação do período.
    """

    __tablename__ = "cash_accounts"
    __table_args__ = (
        company_scoped_unique(),
        UniqueConstraint("company_id", "name"),
    )

    company_id: Mapped[uuid.UUID] = _company_fk()
    name: Mapped[str] = mapped_column(String(100))
    kind: Mapped[CashAccountKind] = mapped_column(str_enum(CashAccountKind, "kind"))
    # Pode ser negativo (ex.: conta já iniciada no cheque especial).
    opening_balance: Mapped[Money] = mapped_column(default=Decimal("0.00"), server_default="0")
    opening_balance_on: Mapped[date]
    is_active: Mapped[bool] = mapped_column(default=True, server_default="true")


class FinancialCategory(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    __tablename__ = "financial_categories"
    __table_args__ = (
        company_scoped_unique(),
        # Alvo das FKs que exigem categoria do MESMO tipo (receita/despesa).
        UniqueConstraint("company_id", "id", "kind"),
        UniqueConstraint("company_id", "kind", "name"),
        # Subcategoria: mesma empresa e mesmo tipo da categoria-mãe.
        ForeignKeyConstraint(
            ["company_id", "parent_id", "kind"],
            [
                "financial_categories.company_id",
                "financial_categories.id",
                "financial_categories.kind",
            ],
        ),
        CheckConstraint("parent_id IS NULL OR parent_id <> id", name="not_self_parent"),
        CheckConstraint(
            "cost_behavior IS NULL OR kind = 'expense'", name="cost_behavior_expense_only"
        ),
        # Fixo/variável descreve custos da operação; não se aplica a investimento ou dívida.
        CheckConstraint(
            "cost_behavior IS NULL OR activity = 'operating'", name="cost_behavior_operating_only"
        ),
    )

    company_id: Mapped[uuid.UUID] = _company_fk()
    parent_id: Mapped[uuid.UUID | None]
    name: Mapped[str] = mapped_column(String(100))
    kind: Mapped[EntryKind] = mapped_column(str_enum(EntryKind, "kind"))
    cost_behavior: Mapped[CostBehavior | None] = mapped_column(
        str_enum(CostBehavior, "cost_behavior")
    )
    activity: Mapped[CashFlowActivity] = mapped_column(
        str_enum(CashFlowActivity, "activity"),
        default=CashFlowActivity.OPERATING,
        server_default=CashFlowActivity.OPERATING.value,
    )
    # Categoria em uso não é excluída: é arquivada, preservando o histórico.
    is_active: Mapped[bool] = mapped_column(default=True, server_default="true")


class _ScheduledEntryColumns:
    """Colunas comuns a contas a pagar e a receber.

    Mantidas como mixin (e não uma tabela única com "direção") para que consultas,
    permissões e telas permaneçam explícitas e simples.
    """

    company_id: Mapped[uuid.UUID] = _company_fk()
    category_id: Mapped[uuid.UUID | None]
    description: Mapped[str] = mapped_column(String(255))
    counterparty: Mapped[str | None] = mapped_column(String(150))
    amount: Mapped[Money]
    issued_on: Mapped[date | None]
    due_on: Mapped[date]
    status: Mapped[SettlementStatus] = mapped_column(
        str_enum(SettlementStatus, "status"),
        default=SettlementStatus.OPEN,
        server_default=SettlementStatus.OPEN.value,
    )
    notes: Mapped[str | None] = mapped_column(String(1000))


def _scheduled_entry_table_args(table: str) -> tuple[object, ...]:
    return (
        company_scoped_unique(),
        ForeignKeyConstraint(
            ["company_id", "category_id"],
            ["financial_categories.company_id", "financial_categories.id"],
        ),
        CheckConstraint("amount > 0", name="amount_positive"),
        CheckConstraint("issued_on IS NULL OR due_on >= issued_on", name="due_after_issue"),
        Index(f"ix_{table}_company_id_status_due_on", "company_id", "status", "due_on"),
    )


class Debt(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    """Dívida contraída pela empresa.

    - Com cronograma: as parcelas são `AccountPayable` com `debt_id`; o saldo
      devedor é a soma das parcelas em aberto.
    - Sem cronograma (rotativo, cheque especial): `reported_balance` registra o
      saldo informado pelo usuário, sempre com a data da informação.
    """

    __tablename__ = "debts"
    __table_args__ = (
        company_scoped_unique(),
        CheckConstraint("principal_amount > 0", name="principal_positive"),
        CheckConstraint(
            "monthly_interest_rate IS NULL OR monthly_interest_rate >= 0",
            name="interest_non_negative",
        ),
        CheckConstraint(
            "installments_count IS NULL OR installments_count > 0",
            name="installments_positive",
        ),
        CheckConstraint(
            "reported_balance IS NULL OR reported_balance >= 0",
            name="reported_balance_non_negative",
        ),
        CheckConstraint(
            "(reported_balance IS NULL) = (reported_balance_on IS NULL)",
            name="reported_balance_dated",
        ),
    )

    company_id: Mapped[uuid.UUID] = _company_fk()
    creditor: Mapped[str] = mapped_column(String(150))
    description: Mapped[str | None] = mapped_column(String(255))
    kind: Mapped[DebtKind] = mapped_column(str_enum(DebtKind, "kind"))
    principal_amount: Mapped[Money]
    # Taxa mensal em fração decimal: 0.0299 = 2,99% a.m.
    monthly_interest_rate: Mapped[Decimal | None] = mapped_column(Numeric(7, 6))
    contracted_on: Mapped[date]
    installments_count: Mapped[int | None]
    reported_balance: Mapped[Money | None]
    reported_balance_on: Mapped[date | None]
    status: Mapped[DebtStatus] = mapped_column(
        str_enum(DebtStatus, "status"),
        default=DebtStatus.ACTIVE,
        server_default=DebtStatus.ACTIVE.value,
    )


class AccountPayable(_ScheduledEntryColumns, UUIDPrimaryKeyMixin, TimestampMixin, Base):
    __tablename__ = "accounts_payable"
    __table_args__ = (
        *_scheduled_entry_table_args("accounts_payable"),
        ForeignKeyConstraint(["company_id", "debt_id"], ["debts.company_id", "debts.id"]),
        UniqueConstraint("debt_id", "installment_number"),
        CheckConstraint(
            "installment_number IS NULL OR (debt_id IS NOT NULL AND installment_number > 0)",
            name="installment_requires_debt",
        ),
    )

    debt_id: Mapped[uuid.UUID | None] = mapped_column(index=True)
    installment_number: Mapped[int | None]


class AccountReceivable(_ScheduledEntryColumns, UUIDPrimaryKeyMixin, TimestampMixin, Base):
    __tablename__ = "accounts_receivable"
    __table_args__ = _scheduled_entry_table_args("accounts_receivable")


class FinancialTransaction(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    """Movimentação efetivamente realizada (entrada ou saída de dinheiro)."""

    __tablename__ = "financial_transactions"
    __table_args__ = (
        company_scoped_unique(),
        ForeignKeyConstraint(
            ["company_id", "cash_account_id"],
            ["cash_accounts.company_id", "cash_accounts.id"],
        ),
        # Inclui `kind`: o banco recusa receita em categoria de despesa e vice-versa.
        ForeignKeyConstraint(
            ["company_id", "category_id", "kind"],
            [
                "financial_categories.company_id",
                "financial_categories.id",
                "financial_categories.kind",
            ],
        ),
        ForeignKeyConstraint(
            ["company_id", "payable_id"],
            ["accounts_payable.company_id", "accounts_payable.id"],
        ),
        ForeignKeyConstraint(
            ["company_id", "receivable_id"],
            ["accounts_receivable.company_id", "accounts_receivable.id"],
        ),
        CheckConstraint("amount > 0", name="amount_positive"),
        # Pagamento de conta a pagar é saída; recebimento de conta a receber é entrada.
        # Como consequência, um lançamento nunca liquida os dois tipos de título.
        CheckConstraint(
            "(payable_id IS NULL OR kind = 'expense') "
            "AND (receivable_id IS NULL OR kind = 'income')",
            name="settlement_kind_matches",
        ),
        CheckConstraint(
            "transfer_id IS NULL "
            "OR (category_id IS NULL AND payable_id IS NULL AND receivable_id IS NULL)",
            name="transfer_is_not_income_or_expense",
        ),
        Index("ix_financial_transactions_company_id_occurred_on", "company_id", "occurred_on"),
        Index("ix_financial_transactions_transfer_id", "transfer_id"),
        Index("ix_financial_transactions_payable_id", "payable_id"),
        Index("ix_financial_transactions_receivable_id", "receivable_id"),
    )

    company_id: Mapped[uuid.UUID] = _company_fk()
    cash_account_id: Mapped[uuid.UUID]
    category_id: Mapped[uuid.UUID | None]
    payable_id: Mapped[uuid.UUID | None]
    receivable_id: Mapped[uuid.UUID | None]
    transfer_id: Mapped[uuid.UUID | None]
    kind: Mapped[EntryKind] = mapped_column(str_enum(EntryKind, "kind"))
    # Sempre positivo; o sentido é dado por `kind`. Evita ambiguidade de sinal.
    amount: Mapped[Money]
    occurred_on: Mapped[date]
    description: Mapped[str] = mapped_column(String(255))
    created_by_user_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("users.id", ondelete="SET NULL")
    )
