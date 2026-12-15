"""Autenticação e CNPJ alfanumérico — Etapa 2.

- Cria `refresh_tokens` (sessões com rotação e detecção de reuso).
- Troca a CHECK de `companies.legal_document` para aceitar o CNPJ alfanumérico
  (Receita Federal, a partir de jul/2026). ATENÇÃO: o autogenerate do Alembic NÃO
  detecta mudanças em CHECK constraints; esta parte foi escrita à mão e é coberta por
  `tests/test_migrations.py::test_legal_document_check_accepts_alphanumeric_cnpj`.

Revision ID: 0002
Revises: 0001
Create Date: 2026-12-15
"""

from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

revision: str = "0002"
down_revision: str | None = "0001"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

_OLD_COMMENT = "CPF ou CNPJ, apenas dígitos. Opcional no MVP."
_NEW_COMMENT = "CPF ou CNPJ sem pontuação (CNPJ pode ser alfanumérico). Opcional."


def upgrade() -> None:
    op.create_table(
        "refresh_tokens",
        sa.Column("user_id", sa.Uuid(), nullable=False),
        sa.Column("family_id", sa.Uuid(), nullable=False),
        sa.Column("token_hash", sa.String(length=64), nullable=False),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("revoked_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column("id", sa.Uuid(), server_default=sa.text("gen_random_uuid()"), nullable=False),
        sa.ForeignKeyConstraint(
            ["user_id"], ["users.id"], name=op.f("fk_refresh_tokens_user_id"), ondelete="CASCADE"
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_refresh_tokens")),
        sa.UniqueConstraint("token_hash", name=op.f("uq_refresh_tokens_token_hash")),
    )
    op.create_index(op.f("ix_refresh_tokens_family_id"), "refresh_tokens", ["family_id"])
    op.create_index(op.f("ix_refresh_tokens_user_id"), "refresh_tokens", ["user_id"])

    op.drop_constraint(op.f("ck_companies_legal_document_digits"), "companies", type_="check")
    op.create_check_constraint(
        op.f("ck_companies_legal_document_format"),
        "companies",
        "legal_document ~ '^([0-9]{11}|[0-9A-Z]{12}[0-9]{2})$'",
    )
    op.alter_column(
        "companies",
        "legal_document",
        existing_type=sa.String(length=14),
        comment=_NEW_COMMENT,
        existing_comment=_OLD_COMMENT,
        existing_nullable=True,
    )


def downgrade() -> None:
    # Falha (de propósito) se já existir empresa com CNPJ alfanumérico: voltar a regra
    # antiga exigiria apagar dados, decisão que não cabe a uma migração automática.
    op.alter_column(
        "companies",
        "legal_document",
        existing_type=sa.String(length=14),
        comment=_OLD_COMMENT,
        existing_comment=_NEW_COMMENT,
        existing_nullable=True,
    )
    op.drop_constraint(op.f("ck_companies_legal_document_format"), "companies", type_="check")
    op.create_check_constraint(
        op.f("ck_companies_legal_document_digits"),
        "companies",
        "legal_document ~ '^([0-9]{11}|[0-9]{14})$'",
    )
    op.drop_index(op.f("ix_refresh_tokens_user_id"), table_name="refresh_tokens")
    op.drop_index(op.f("ix_refresh_tokens_family_id"), table_name="refresh_tokens")
    op.drop_table("refresh_tokens")
