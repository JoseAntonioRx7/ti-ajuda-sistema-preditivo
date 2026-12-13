"""Schema inicial — Etapa 1 (fundação).

Cria usuários, empresas e vínculos, o núcleo financeiro (contas de caixa,
categorias, lançamentos realizados, contas a pagar/receber, dívidas) e a
auditoria. Gerado com autogenerate e revisado manualmente.

Revision ID: 0001
Revises:
Create Date: 2026-12-13
"""

from collections.abc import Sequence

import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

from alembic import op

revision: str = "0001"
down_revision: str | None = None
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "companies",
        sa.Column("name", sa.String(length=150), nullable=False),
        sa.Column(
            "legal_document",
            sa.String(length=14),
            nullable=True,
            comment="CPF ou CNPJ, apenas dígitos. Opcional no MVP.",
        ),
        sa.Column(
            "segment",
            sa.Enum(
                "retail",
                "food_service",
                "beauty_and_wellness",
                "professional_services",
                "technology",
                "health",
                "education",
                "construction",
                "transportation",
                "manufacturing",
                "agribusiness",
                "other",
                name="segment",
                native_enum=False,
                create_constraint=True,
            ),
            nullable=False,
        ),
        sa.Column(
            "business_size",
            sa.Enum(
                "mei",
                "micro",
                "small",
                "other",
                name="business_size",
                native_enum=False,
                create_constraint=True,
            ),
            nullable=False,
        ),
        sa.Column(
            "timezone", sa.String(length=64), server_default="America/Sao_Paulo", nullable=False
        ),
        sa.Column("id", sa.Uuid(), server_default=sa.text("gen_random_uuid()"), nullable=False),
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
            "legal_document ~ '^([0-9]{11}|[0-9]{14})$'",
            name=op.f("ck_companies_legal_document_digits"),
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_companies")),
    )
    op.create_table(
        "users",
        sa.Column("email", sa.String(length=320), nullable=False),
        sa.Column("password_hash", sa.String(length=255), nullable=False),
        sa.Column("full_name", sa.String(length=150), nullable=False),
        sa.Column("is_active", sa.Boolean(), server_default="true", nullable=False),
        sa.Column("id", sa.Uuid(), server_default=sa.text("gen_random_uuid()"), nullable=False),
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
        sa.CheckConstraint("email = lower(email)", name=op.f("ck_users_email_lowercase")),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_users")),
        sa.UniqueConstraint("email", name=op.f("uq_users_email")),
    )
    op.create_table(
        "audit_logs",
        sa.Column("company_id", sa.Uuid(), nullable=True),
        sa.Column("actor_user_id", sa.Uuid(), nullable=True),
        sa.Column(
            "action",
            sa.Enum(
                "create",
                "update",
                "delete",
                "settle",
                "login",
                name="action",
                native_enum=False,
                create_constraint=True,
            ),
            nullable=False,
        ),
        sa.Column("entity_type", sa.String(length=64), nullable=False),
        sa.Column("entity_id", sa.Uuid(), nullable=True),
        sa.Column("changes", postgresql.JSONB(astext_type=sa.Text()), nullable=True),
        sa.Column("request_id", sa.String(length=64), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column("id", sa.Uuid(), server_default=sa.text("gen_random_uuid()"), nullable=False),
        sa.ForeignKeyConstraint(
            ["actor_user_id"],
            ["users.id"],
            name=op.f("fk_audit_logs_actor_user_id"),
            ondelete="SET NULL",
        ),
        sa.ForeignKeyConstraint(
            ["company_id"],
            ["companies.id"],
            name=op.f("fk_audit_logs_company_id"),
            ondelete="SET NULL",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_audit_logs")),
    )
    op.create_index(
        "ix_audit_logs_company_id_created_at",
        "audit_logs",
        ["company_id", "created_at"],
        unique=False,
    )
    op.create_index(
        "ix_audit_logs_entity_type_entity_id",
        "audit_logs",
        ["entity_type", "entity_id"],
        unique=False,
    )
    op.create_table(
        "cash_accounts",
        sa.Column("company_id", sa.Uuid(), nullable=False),
        sa.Column("name", sa.String(length=100), nullable=False),
        sa.Column(
            "kind",
            sa.Enum(
                "cash",
                "bank",
                "digital_wallet",
                name="kind",
                native_enum=False,
                create_constraint=True,
            ),
            nullable=False,
        ),
        sa.Column(
            "opening_balance", sa.Numeric(precision=14, scale=2), server_default="0", nullable=False
        ),
        sa.Column("opening_balance_on", sa.Date(), nullable=False),
        sa.Column("is_active", sa.Boolean(), server_default="true", nullable=False),
        sa.Column("id", sa.Uuid(), server_default=sa.text("gen_random_uuid()"), nullable=False),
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
        sa.ForeignKeyConstraint(
            ["company_id"], ["companies.id"], name=op.f("fk_cash_accounts_company_id")
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_cash_accounts")),
        sa.UniqueConstraint("company_id", "id", name=op.f("uq_cash_accounts_company_id_id")),
        sa.UniqueConstraint("company_id", "name", name=op.f("uq_cash_accounts_company_id_name")),
    )
    op.create_table(
        "company_memberships",
        sa.Column("user_id", sa.Uuid(), nullable=False),
        sa.Column("company_id", sa.Uuid(), nullable=False),
        sa.Column(
            "role",
            sa.Enum(
                "owner",
                "admin",
                "member",
                "viewer",
                name="role",
                native_enum=False,
                create_constraint=True,
            ),
            nullable=False,
        ),
        sa.Column("id", sa.Uuid(), server_default=sa.text("gen_random_uuid()"), nullable=False),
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
        sa.ForeignKeyConstraint(
            ["company_id"],
            ["companies.id"],
            name=op.f("fk_company_memberships_company_id"),
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["user_id"],
            ["users.id"],
            name=op.f("fk_company_memberships_user_id"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_company_memberships")),
        sa.UniqueConstraint(
            "user_id", "company_id", name=op.f("uq_company_memberships_user_id_company_id")
        ),
    )
    op.create_index(
        op.f("ix_company_memberships_company_id"),
        "company_memberships",
        ["company_id"],
        unique=False,
    )
    op.create_table(
        "debts",
        sa.Column("company_id", sa.Uuid(), nullable=False),
        sa.Column("creditor", sa.String(length=150), nullable=False),
        sa.Column("description", sa.String(length=255), nullable=True),
        sa.Column(
            "kind",
            sa.Enum(
                "loan",
                "financing",
                "overdraft",
                "credit_card",
                "supplier",
                "tax",
                "other",
                name="kind",
                native_enum=False,
                create_constraint=True,
            ),
            nullable=False,
        ),
        sa.Column("principal_amount", sa.Numeric(precision=14, scale=2), nullable=False),
        sa.Column("monthly_interest_rate", sa.Numeric(precision=7, scale=6), nullable=True),
        sa.Column("contracted_on", sa.Date(), nullable=False),
        sa.Column("installments_count", sa.Integer(), nullable=True),
        sa.Column("reported_balance", sa.Numeric(precision=14, scale=2), nullable=True),
        sa.Column("reported_balance_on", sa.Date(), nullable=True),
        sa.Column(
            "status",
            sa.Enum(
                "active",
                "settled",
                "renegotiated",
                "cancelled",
                name="status",
                native_enum=False,
                create_constraint=True,
            ),
            server_default="active",
            nullable=False,
        ),
        sa.Column("id", sa.Uuid(), server_default=sa.text("gen_random_uuid()"), nullable=False),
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
            "(reported_balance IS NULL) = (reported_balance_on IS NULL)",
            name=op.f("ck_debts_reported_balance_dated"),
        ),
        sa.CheckConstraint(
            "installments_count IS NULL OR installments_count > 0",
            name=op.f("ck_debts_installments_positive"),
        ),
        sa.CheckConstraint(
            "monthly_interest_rate IS NULL OR monthly_interest_rate >= 0",
            name=op.f("ck_debts_interest_non_negative"),
        ),
        sa.CheckConstraint("principal_amount > 0", name=op.f("ck_debts_principal_positive")),
        sa.CheckConstraint(
            "reported_balance IS NULL OR reported_balance >= 0",
            name=op.f("ck_debts_reported_balance_non_negative"),
        ),
        sa.ForeignKeyConstraint(["company_id"], ["companies.id"], name=op.f("fk_debts_company_id")),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_debts")),
        sa.UniqueConstraint("company_id", "id", name=op.f("uq_debts_company_id_id")),
    )
    op.create_table(
        "financial_categories",
        sa.Column("company_id", sa.Uuid(), nullable=False),
        sa.Column("parent_id", sa.Uuid(), nullable=True),
        sa.Column("name", sa.String(length=100), nullable=False),
        sa.Column(
            "kind",
            sa.Enum("income", "expense", name="kind", native_enum=False, create_constraint=True),
            nullable=False,
        ),
        sa.Column("id", sa.Uuid(), server_default=sa.text("gen_random_uuid()"), nullable=False),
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
            "parent_id IS NULL OR parent_id <> id",
            name=op.f("ck_financial_categories_not_self_parent"),
        ),
        sa.ForeignKeyConstraint(
            ["company_id", "parent_id"],
            ["financial_categories.company_id", "financial_categories.id"],
            name=op.f("fk_financial_categories_company_id_parent_id"),
        ),
        sa.ForeignKeyConstraint(
            ["company_id"], ["companies.id"], name=op.f("fk_financial_categories_company_id")
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_financial_categories")),
        sa.UniqueConstraint("company_id", "id", name=op.f("uq_financial_categories_company_id_id")),
        sa.UniqueConstraint(
            "company_id", "kind", "name", name=op.f("uq_financial_categories_company_id_kind_name")
        ),
    )
    op.create_table(
        "accounts_payable",
        sa.Column("debt_id", sa.Uuid(), nullable=True),
        sa.Column("company_id", sa.Uuid(), nullable=False),
        sa.Column("category_id", sa.Uuid(), nullable=True),
        sa.Column("description", sa.String(length=255), nullable=False),
        sa.Column("counterparty", sa.String(length=150), nullable=True),
        sa.Column("amount", sa.Numeric(precision=14, scale=2), nullable=False),
        sa.Column("issued_on", sa.Date(), nullable=True),
        sa.Column("due_on", sa.Date(), nullable=False),
        sa.Column(
            "status",
            sa.Enum(
                "open",
                "partially_settled",
                "settled",
                "cancelled",
                name="status",
                native_enum=False,
                create_constraint=True,
            ),
            server_default="open",
            nullable=False,
        ),
        sa.Column("notes", sa.String(length=1000), nullable=True),
        sa.Column("id", sa.Uuid(), server_default=sa.text("gen_random_uuid()"), nullable=False),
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
        sa.CheckConstraint("amount > 0", name=op.f("ck_accounts_payable_amount_positive")),
        sa.CheckConstraint(
            "issued_on IS NULL OR due_on >= issued_on",
            name=op.f("ck_accounts_payable_due_after_issue"),
        ),
        sa.ForeignKeyConstraint(
            ["company_id", "category_id"],
            ["financial_categories.company_id", "financial_categories.id"],
            name=op.f("fk_accounts_payable_company_id_category_id"),
        ),
        sa.ForeignKeyConstraint(
            ["company_id", "debt_id"],
            ["debts.company_id", "debts.id"],
            name=op.f("fk_accounts_payable_company_id_debt_id"),
        ),
        sa.ForeignKeyConstraint(
            ["company_id"], ["companies.id"], name=op.f("fk_accounts_payable_company_id")
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_accounts_payable")),
        sa.UniqueConstraint("company_id", "id", name=op.f("uq_accounts_payable_company_id_id")),
    )
    op.create_index(
        "ix_accounts_payable_company_id_status_due_on",
        "accounts_payable",
        ["company_id", "status", "due_on"],
        unique=False,
    )
    op.create_index(
        op.f("ix_accounts_payable_debt_id"), "accounts_payable", ["debt_id"], unique=False
    )
    op.create_table(
        "accounts_receivable",
        sa.Column("company_id", sa.Uuid(), nullable=False),
        sa.Column("category_id", sa.Uuid(), nullable=True),
        sa.Column("description", sa.String(length=255), nullable=False),
        sa.Column("counterparty", sa.String(length=150), nullable=True),
        sa.Column("amount", sa.Numeric(precision=14, scale=2), nullable=False),
        sa.Column("issued_on", sa.Date(), nullable=True),
        sa.Column("due_on", sa.Date(), nullable=False),
        sa.Column(
            "status",
            sa.Enum(
                "open",
                "partially_settled",
                "settled",
                "cancelled",
                name="status",
                native_enum=False,
                create_constraint=True,
            ),
            server_default="open",
            nullable=False,
        ),
        sa.Column("notes", sa.String(length=1000), nullable=True),
        sa.Column("id", sa.Uuid(), server_default=sa.text("gen_random_uuid()"), nullable=False),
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
        sa.CheckConstraint("amount > 0", name=op.f("ck_accounts_receivable_amount_positive")),
        sa.CheckConstraint(
            "issued_on IS NULL OR due_on >= issued_on",
            name=op.f("ck_accounts_receivable_due_after_issue"),
        ),
        sa.ForeignKeyConstraint(
            ["company_id", "category_id"],
            ["financial_categories.company_id", "financial_categories.id"],
            name=op.f("fk_accounts_receivable_company_id_category_id"),
        ),
        sa.ForeignKeyConstraint(
            ["company_id"], ["companies.id"], name=op.f("fk_accounts_receivable_company_id")
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_accounts_receivable")),
        sa.UniqueConstraint("company_id", "id", name=op.f("uq_accounts_receivable_company_id_id")),
    )
    op.create_index(
        "ix_accounts_receivable_company_id_status_due_on",
        "accounts_receivable",
        ["company_id", "status", "due_on"],
        unique=False,
    )
    op.create_table(
        "financial_transactions",
        sa.Column("company_id", sa.Uuid(), nullable=False),
        sa.Column("cash_account_id", sa.Uuid(), nullable=False),
        sa.Column("category_id", sa.Uuid(), nullable=True),
        sa.Column("payable_id", sa.Uuid(), nullable=True),
        sa.Column("receivable_id", sa.Uuid(), nullable=True),
        sa.Column(
            "kind",
            sa.Enum("income", "expense", name="kind", native_enum=False, create_constraint=True),
            nullable=False,
        ),
        sa.Column("amount", sa.Numeric(precision=14, scale=2), nullable=False),
        sa.Column("occurred_on", sa.Date(), nullable=False),
        sa.Column("description", sa.String(length=255), nullable=False),
        sa.Column("created_by_user_id", sa.Uuid(), nullable=True),
        sa.Column("id", sa.Uuid(), server_default=sa.text("gen_random_uuid()"), nullable=False),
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
            "(payable_id IS NULL OR kind = 'expense') "
            "AND (receivable_id IS NULL OR kind = 'income')",
            name=op.f("ck_financial_transactions_settlement_kind_matches"),
        ),
        sa.CheckConstraint("amount > 0", name=op.f("ck_financial_transactions_amount_positive")),
        sa.ForeignKeyConstraint(
            ["company_id", "cash_account_id"],
            ["cash_accounts.company_id", "cash_accounts.id"],
            name=op.f("fk_financial_transactions_company_id_cash_account_id"),
        ),
        sa.ForeignKeyConstraint(
            ["company_id", "category_id"],
            ["financial_categories.company_id", "financial_categories.id"],
            name=op.f("fk_financial_transactions_company_id_category_id"),
        ),
        sa.ForeignKeyConstraint(
            ["company_id", "payable_id"],
            ["accounts_payable.company_id", "accounts_payable.id"],
            name=op.f("fk_financial_transactions_company_id_payable_id"),
        ),
        sa.ForeignKeyConstraint(
            ["company_id", "receivable_id"],
            ["accounts_receivable.company_id", "accounts_receivable.id"],
            name=op.f("fk_financial_transactions_company_id_receivable_id"),
        ),
        sa.ForeignKeyConstraint(
            ["company_id"], ["companies.id"], name=op.f("fk_financial_transactions_company_id")
        ),
        sa.ForeignKeyConstraint(
            ["created_by_user_id"],
            ["users.id"],
            name=op.f("fk_financial_transactions_created_by_user_id"),
            ondelete="SET NULL",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_financial_transactions")),
        sa.UniqueConstraint(
            "company_id", "id", name=op.f("uq_financial_transactions_company_id_id")
        ),
    )
    op.create_index(
        "ix_financial_transactions_company_id_occurred_on",
        "financial_transactions",
        ["company_id", "occurred_on"],
        unique=False,
    )
    op.create_index(
        "ix_financial_transactions_payable_id",
        "financial_transactions",
        ["payable_id"],
        unique=False,
    )
    op.create_index(
        "ix_financial_transactions_receivable_id",
        "financial_transactions",
        ["receivable_id"],
        unique=False,
    )


def downgrade() -> None:
    op.drop_index("ix_financial_transactions_receivable_id", table_name="financial_transactions")
    op.drop_index("ix_financial_transactions_payable_id", table_name="financial_transactions")
    op.drop_index(
        "ix_financial_transactions_company_id_occurred_on", table_name="financial_transactions"
    )
    op.drop_table("financial_transactions")
    op.drop_index(
        "ix_accounts_receivable_company_id_status_due_on", table_name="accounts_receivable"
    )
    op.drop_table("accounts_receivable")
    op.drop_index(op.f("ix_accounts_payable_debt_id"), table_name="accounts_payable")
    op.drop_index("ix_accounts_payable_company_id_status_due_on", table_name="accounts_payable")
    op.drop_table("accounts_payable")
    op.drop_table("financial_categories")
    op.drop_table("debts")
    op.drop_index(op.f("ix_company_memberships_company_id"), table_name="company_memberships")
    op.drop_table("company_memberships")
    op.drop_table("cash_accounts")
    op.drop_index("ix_audit_logs_entity_type_entity_id", table_name="audit_logs")
    op.drop_index("ix_audit_logs_company_id_created_at", table_name="audit_logs")
    op.drop_table("audit_logs")
    op.drop_table("users")
    op.drop_table("companies")
