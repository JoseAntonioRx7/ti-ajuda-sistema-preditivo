"""Núcleo financeiro — Etapa 3.

- Categorias: `cost_behavior` (fixo/variável, só para despesas) e `is_active` (arquivar
  em vez de excluir). Subcategoria passa a exigir o MESMO tipo da categoria-mãe.
- Lançamentos: a categoria precisa ter o mesmo tipo do lançamento (FK inclui `kind`);
  `transfer_id` marca as duas pernas de uma transferência entre contas.
- Contas a pagar: `installment_number` para parcelas geradas a partir de uma dívida.

Gerado com autogenerate e revisado. As CHECK constraints foram escritas À MÃO: o
autogenerate não as detecta (ver `test_check_constraints_match_models`).

Revision ID: 0003
Revises: 0002
Create Date: 2026-12-15
"""

from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

revision: str = "0003"
down_revision: str | None = "0002"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    # --- Categorias -------------------------------------------------------------------
    op.add_column(
        "financial_categories",
        sa.Column(
            "cost_behavior",
            sa.Enum(
                "fixed",
                "variable",
                name="cost_behavior",
                native_enum=False,
                create_constraint=False,  # CHECK criada explicitamente abaixo
                length=8,
            ),
            nullable=True,
        ),
    )
    op.create_check_constraint(
        op.f("ck_financial_categories_cost_behavior"),
        "financial_categories",
        "cost_behavior IN ('fixed', 'variable')",
    )
    op.create_check_constraint(
        op.f("ck_financial_categories_cost_behavior_expense_only"),
        "financial_categories",
        "cost_behavior IS NULL OR kind = 'expense'",
    )
    op.add_column(
        "financial_categories",
        sa.Column("is_active", sa.Boolean(), server_default="true", nullable=False),
    )
    op.create_unique_constraint(
        op.f("uq_financial_categories_company_id_id_kind"),
        "financial_categories",
        ["company_id", "id", "kind"],
    )
    op.drop_constraint(
        op.f("fk_financial_categories_company_id_parent_id"),
        "financial_categories",
        type_="foreignkey",
    )
    op.create_foreign_key(
        op.f("fk_financial_categories_company_id_parent_id_kind"),
        "financial_categories",
        "financial_categories",
        ["company_id", "parent_id", "kind"],
        ["company_id", "id", "kind"],
    )

    # --- Lançamentos ------------------------------------------------------------------
    op.add_column("financial_transactions", sa.Column("transfer_id", sa.Uuid(), nullable=True))
    op.create_index(
        "ix_financial_transactions_transfer_id", "financial_transactions", ["transfer_id"]
    )
    op.create_check_constraint(
        op.f("ck_financial_transactions_transfer_is_not_income_or_expense"),
        "financial_transactions",
        "transfer_id IS NULL "
        "OR (category_id IS NULL AND payable_id IS NULL AND receivable_id IS NULL)",
    )
    op.drop_constraint(
        op.f("fk_financial_transactions_company_id_category_id"),
        "financial_transactions",
        type_="foreignkey",
    )
    op.create_foreign_key(
        op.f("fk_financial_transactions_company_id_category_id_kind"),
        "financial_transactions",
        "financial_categories",
        ["company_id", "category_id", "kind"],
        ["company_id", "id", "kind"],
    )

    # --- Parcelas de dívida -----------------------------------------------------------
    op.add_column("accounts_payable", sa.Column("installment_number", sa.Integer(), nullable=True))
    op.create_unique_constraint(
        op.f("uq_accounts_payable_debt_id_installment_number"),
        "accounts_payable",
        ["debt_id", "installment_number"],
    )
    op.create_check_constraint(
        op.f("ck_accounts_payable_installment_requires_debt"),
        "accounts_payable",
        "installment_number IS NULL OR (debt_id IS NOT NULL AND installment_number > 0)",
    )


def downgrade() -> None:
    op.drop_constraint(
        op.f("ck_accounts_payable_installment_requires_debt"), "accounts_payable", type_="check"
    )
    op.drop_constraint(
        op.f("uq_accounts_payable_debt_id_installment_number"), "accounts_payable", type_="unique"
    )
    op.drop_column("accounts_payable", "installment_number")

    op.drop_constraint(
        op.f("fk_financial_transactions_company_id_category_id_kind"),
        "financial_transactions",
        type_="foreignkey",
    )
    op.create_foreign_key(
        op.f("fk_financial_transactions_company_id_category_id"),
        "financial_transactions",
        "financial_categories",
        ["company_id", "category_id"],
        ["company_id", "id"],
    )
    op.drop_constraint(
        op.f("ck_financial_transactions_transfer_is_not_income_or_expense"),
        "financial_transactions",
        type_="check",
    )
    op.drop_index("ix_financial_transactions_transfer_id", table_name="financial_transactions")
    # Transferências viram lançamentos comuns sem vínculo entre si: informação perdida.
    op.drop_column("financial_transactions", "transfer_id")

    op.drop_constraint(
        op.f("fk_financial_categories_company_id_parent_id_kind"),
        "financial_categories",
        type_="foreignkey",
    )
    op.create_foreign_key(
        op.f("fk_financial_categories_company_id_parent_id"),
        "financial_categories",
        "financial_categories",
        ["company_id", "parent_id"],
        ["company_id", "id"],
    )
    op.drop_constraint(
        op.f("uq_financial_categories_company_id_id_kind"), "financial_categories", type_="unique"
    )
    op.drop_column("financial_categories", "is_active")
    op.drop_constraint(
        op.f("ck_financial_categories_cost_behavior_expense_only"),
        "financial_categories",
        type_="check",
    )
    op.drop_constraint(
        op.f("ck_financial_categories_cost_behavior"), "financial_categories", type_="check"
    )
    op.drop_column("financial_categories", "cost_behavior")
