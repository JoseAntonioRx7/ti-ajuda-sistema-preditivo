"""Diagnóstico e sugestões — Etapa 6.

- `financial_diagnoses`: o diagnóstico gravado, com a evidência daquele momento
  (`snapshot`: indicadores, parâmetros, alertas, qualidade e projeção).
- `recommendations`: as sugestões calculadas de cada diagnóstico e a decisão da empresa
  sobre cada uma (aberta, aceita, descartada, feita).

Gerado com autogenerate e revisado. As CHECK de `priority` e `status` vêm dos Enums
(create_constraint=True); a de `position` foi conferida contra o model
(`test_check_constraints_match_models`).

Revision ID: 0005
Revises: 0004
Create Date: 2026-12-18
"""

from collections.abc import Sequence

import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

from alembic import op

revision: str = "0005"
down_revision: str | None = "0004"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "financial_diagnoses",
        sa.Column("company_id", sa.Uuid(), nullable=False),
        sa.Column("as_of", sa.Date(), nullable=False),
        sa.Column("period_start", sa.Date(), nullable=True),
        sa.Column("period_end", sa.Date(), nullable=True),
        sa.Column("snapshot", postgresql.JSONB(astext_type=sa.Text()), nullable=False),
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
        sa.ForeignKeyConstraint(
            ["company_id"], ["companies.id"], name=op.f("fk_financial_diagnoses_company_id")
        ),
        sa.ForeignKeyConstraint(
            ["created_by_user_id"],
            ["users.id"],
            name=op.f("fk_financial_diagnoses_created_by_user_id"),
            ondelete="SET NULL",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_financial_diagnoses")),
        sa.UniqueConstraint("company_id", "id", name=op.f("uq_financial_diagnoses_company_id_id")),
    )
    op.create_index(
        "ix_financial_diagnoses_company_id_created_at",
        "financial_diagnoses",
        ["company_id", "created_at"],
        unique=False,
    )
    op.create_table(
        "recommendations",
        sa.Column("company_id", sa.Uuid(), nullable=False),
        sa.Column("diagnosis_id", sa.Uuid(), nullable=False),
        sa.Column("position", sa.Integer(), nullable=False),
        sa.Column("code", sa.String(length=50), nullable=False),
        sa.Column("alert_code", sa.String(length=50), nullable=False),
        sa.Column(
            "priority",
            sa.Enum(
                "high", "medium", "low", name="priority", native_enum=False, create_constraint=True
            ),
            nullable=False,
        ),
        sa.Column("title", sa.String(length=150), nullable=False),
        sa.Column("message", sa.String(length=1000), nullable=False),
        sa.Column("actions", postgresql.JSONB(astext_type=sa.Text()), nullable=False),
        sa.Column("figures", postgresql.JSONB(astext_type=sa.Text()), nullable=False),
        sa.Column(
            "status",
            sa.Enum(
                "open",
                "accepted",
                "dismissed",
                "done",
                name="status",
                native_enum=False,
                create_constraint=True,
            ),
            server_default="open",
            nullable=False,
        ),
        sa.Column("status_note", sa.String(length=500), nullable=True),
        sa.Column("status_changed_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("status_changed_by_user_id", sa.Uuid(), nullable=True),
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
        sa.CheckConstraint("position >= 0", name=op.f("ck_recommendations_position_non_negative")),
        sa.ForeignKeyConstraint(
            ["company_id", "diagnosis_id"],
            ["financial_diagnoses.company_id", "financial_diagnoses.id"],
            name=op.f("fk_recommendations_company_id_diagnosis_id"),
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["company_id"], ["companies.id"], name=op.f("fk_recommendations_company_id")
        ),
        sa.ForeignKeyConstraint(
            ["status_changed_by_user_id"],
            ["users.id"],
            name=op.f("fk_recommendations_status_changed_by_user_id"),
            ondelete="SET NULL",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_recommendations")),
        sa.UniqueConstraint("company_id", "id", name=op.f("uq_recommendations_company_id_id")),
        sa.UniqueConstraint(
            "diagnosis_id", "position", name=op.f("uq_recommendations_diagnosis_id_position")
        ),
    )
    op.create_index(
        op.f("ix_recommendations_diagnosis_id"), "recommendations", ["diagnosis_id"], unique=False
    )


def downgrade() -> None:
    op.drop_index(op.f("ix_recommendations_diagnosis_id"), table_name="recommendations")
    op.drop_table("recommendations")
    op.drop_index("ix_financial_diagnoses_company_id_created_at", table_name="financial_diagnoses")
    op.drop_table("financial_diagnoses")
