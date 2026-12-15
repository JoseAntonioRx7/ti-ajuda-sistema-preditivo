"""Autenticação e papéis de plataforma — Etapa 2.

- Tabela de tokens de renovação (rotação + detecção de reuso).
- Usuários: administrador da plataforma, versão de credenciais, bloqueio por tentativas.
- Auditoria: novas ações (falha de login, logout, troca de senha, reuso de token).
- Empresas: documento aceita CNPJ alfanumérico (Receita Federal, desde jul/2026).

Gerado com autogenerate e reescrito manualmente: as CHECK constraints de enums e do
documento não são detectadas pelo Alembic.

Revision ID: 0002
Revises: 0001
Create Date: 2026-12-13
"""

from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

revision: str = "0002"
down_revision: str | None = "0001"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

_AUDIT_ACTIONS_V1 = ("create", "update", "delete", "settle", "login")
_AUDIT_ACTIONS_V2 = (
    *_AUDIT_ACTIONS_V1,
    "login_failed",
    "logout",
    "password_change",
    "token_reuse_detected",
)


def _in_list(values: tuple[str, ...]) -> str:
    return "action IN (" + ", ".join(f"'{v}'" for v in values) + ")"


def upgrade() -> None:
    op.create_table(
        "refresh_tokens",
        sa.Column("user_id", sa.Uuid(), nullable=False),
        sa.Column("family_id", sa.Uuid(), nullable=False),
        sa.Column("token_hash", sa.CHAR(length=64), nullable=False),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("revoked_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("replaced_by_id", sa.Uuid(), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column("id", sa.Uuid(), server_default=sa.text("gen_random_uuid()"), nullable=False),
        sa.ForeignKeyConstraint(
            ["replaced_by_id"],
            ["refresh_tokens.id"],
            name=op.f("fk_refresh_tokens_replaced_by_id"),
            ondelete="SET NULL",
        ),
        sa.ForeignKeyConstraint(
            ["user_id"], ["users.id"], name=op.f("fk_refresh_tokens_user_id"), ondelete="CASCADE"
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_refresh_tokens")),
        sa.UniqueConstraint("token_hash", name=op.f("uq_refresh_tokens_token_hash")),
    )
    op.create_index(op.f("ix_refresh_tokens_family_id"), "refresh_tokens", ["family_id"])
    op.create_index(
        "ix_refresh_tokens_user_id_revoked_at", "refresh_tokens", ["user_id", "revoked_at"]
    )

    op.add_column(
        "users",
        sa.Column("is_platform_admin", sa.Boolean(), server_default="false", nullable=False),
    )
    op.add_column(
        "users", sa.Column("credentials_version", sa.Integer(), server_default="0", nullable=False)
    )
    op.add_column(
        "users",
        sa.Column("failed_login_attempts", sa.Integer(), server_default="0", nullable=False),
    )
    op.add_column("users", sa.Column("locked_until", sa.DateTime(timezone=True), nullable=True))
    op.add_column("users", sa.Column("last_login_at", sa.DateTime(timezone=True), nullable=True))

    op.drop_constraint(op.f("ck_audit_logs_action"), "audit_logs", type_="check")
    op.alter_column(
        "audit_logs",
        "action",
        existing_type=sa.VARCHAR(length=6),
        type_=sa.VARCHAR(length=20),
        existing_nullable=False,
    )
    op.create_check_constraint(
        op.f("ck_audit_logs_action"), "audit_logs", _in_list(_AUDIT_ACTIONS_V2)
    )

    op.drop_constraint(op.f("ck_companies_legal_document_digits"), "companies", type_="check")
    op.create_check_constraint(
        op.f("ck_companies_legal_document_format"),
        "companies",
        "legal_document ~ '^([0-9]{11}|[0-9A-Z]{12}[0-9]{2})$'",
    )
    op.alter_column(
        "companies",
        "legal_document",
        existing_type=sa.VARCHAR(length=14),
        comment="CPF ou CNPJ normalizado (sem pontuação, maiúsculo). Opcional.",
        existing_comment="CPF ou CNPJ, apenas dígitos. Opcional no MVP.",
        existing_nullable=True,
    )


def downgrade() -> None:
    # Reverter falha de propósito se já houver CNPJ alfanumérico ou ações novas gravadas:
    # perder esses dados silenciosamente seria pior.
    op.alter_column(
        "companies",
        "legal_document",
        existing_type=sa.VARCHAR(length=14),
        comment="CPF ou CNPJ, apenas dígitos. Opcional no MVP.",
        existing_comment="CPF ou CNPJ normalizado (sem pontuação, maiúsculo). Opcional.",
        existing_nullable=True,
    )
    op.drop_constraint(op.f("ck_companies_legal_document_format"), "companies", type_="check")
    op.create_check_constraint(
        op.f("ck_companies_legal_document_digits"),
        "companies",
        "legal_document ~ '^([0-9]{11}|[0-9]{14})$'",
    )

    op.drop_constraint(op.f("ck_audit_logs_action"), "audit_logs", type_="check")
    op.alter_column(
        "audit_logs",
        "action",
        existing_type=sa.VARCHAR(length=20),
        type_=sa.VARCHAR(length=6),
        existing_nullable=False,
    )
    op.create_check_constraint(
        op.f("ck_audit_logs_action"), "audit_logs", _in_list(_AUDIT_ACTIONS_V1)
    )

    op.drop_column("users", "last_login_at")
    op.drop_column("users", "locked_until")
    op.drop_column("users", "failed_login_attempts")
    op.drop_column("users", "credentials_version")
    op.drop_column("users", "is_platform_admin")

    op.drop_index("ix_refresh_tokens_user_id_revoked_at", table_name="refresh_tokens")
    op.drop_index(op.f("ix_refresh_tokens_family_id"), table_name="refresh_tokens")
    op.drop_table("refresh_tokens")
