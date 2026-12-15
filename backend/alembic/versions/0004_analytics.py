"""Indicadores — Etapa 4.

- Categorias: `activity` (natureza do fluxo: operacional, investimento, dívidas, sócios).
  As categorias existentes passam a ser operacionais, que era o tratamento implícito
  até aqui. Fixo/variável passa a valer só para despesas operacionais.
- `financial_parameters`: parâmetros da empresa usados nos alertas.

Gerado com autogenerate e revisado. As CHECK constraints da coluna nova foram escritas
À MÃO: o autogenerate não as detecta (ver `test_check_constraints_match_models`).

Revision ID: 0004
Revises: 0003
Create Date: 2026-12-15
"""

from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

revision: str = "0004"
down_revision: str | None = "0003"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    # --- Categorias -------------------------------------------------------------------
    op.add_column(
        "financial_categories",
        sa.Column(
            "activity",
            sa.Enum(
                "operating",
                "investing",
                "financing",
                "owner",
                name="activity",
                native_enum=False,
                create_constraint=False,  # CHECK criada explicitamente abaixo
                length=9,
            ),
            server_default="operating",
            nullable=False,
        ),
    )
    op.create_check_constraint(
        op.f("ck_financial_categories_activity"),
        "financial_categories",
        "activity IN ('operating', 'investing', 'financing', 'owner')",
    )
    op.create_check_constraint(
        op.f("ck_financial_categories_cost_behavior_operating_only"),
        "financial_categories",
        "cost_behavior IS NULL OR activity = 'operating'",
    )

    # --- Parâmetros da empresa --------------------------------------------------------
    op.create_table(
        "financial_parameters",
        sa.Column("company_id", sa.Uuid(), nullable=False),
        sa.Column("min_cash_reserve_days", sa.Integer(), nullable=True),
        sa.Column("target_operating_margin", sa.Numeric(precision=5, scale=4), nullable=True),
        sa.Column("max_debt_service_ratio", sa.Numeric(precision=5, scale=4), nullable=True),
        sa.Column("updated_by_user_id", sa.Uuid(), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.CheckConstraint(
            "max_debt_service_ratio IS NULL OR max_debt_service_ratio BETWEEN 0 AND 1",
            name=op.f("ck_financial_parameters_debt_service_range"),
        ),
        sa.CheckConstraint(
            "min_cash_reserve_days IS NULL OR min_cash_reserve_days BETWEEN 0 AND 365",
            name=op.f("ck_financial_parameters_reserve_days_range"),
        ),
        sa.CheckConstraint(
            "target_operating_margin IS NULL OR target_operating_margin BETWEEN 0 AND 1",
            name=op.f("ck_financial_parameters_target_margin_range"),
        ),
        sa.ForeignKeyConstraint(
            ["company_id"], ["companies.id"], name=op.f("fk_financial_parameters_company_id")
        ),
        sa.ForeignKeyConstraint(
            ["updated_by_user_id"],
            ["users.id"],
            name=op.f("fk_financial_parameters_updated_by_user_id"),
            ondelete="SET NULL",
        ),
        sa.PrimaryKeyConstraint("company_id", name=op.f("pk_financial_parameters")),
    )


def downgrade() -> None:
    op.drop_table("financial_parameters")
    op.drop_constraint(
        op.f("ck_financial_categories_cost_behavior_operating_only"),
        "financial_categories",
        type_="check",
    )
    op.drop_constraint(
        op.f("ck_financial_categories_activity"), "financial_categories", type_="check"
    )
    op.drop_column("financial_categories", "activity")
