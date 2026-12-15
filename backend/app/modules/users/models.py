"""Usuários da plataforma.

Um usuário pode participar de várias empresas (ver `companies.CompanyMembership`).
A senha é armazenada apenas como hash; o algoritmo é definido na Etapa 2.
"""

from datetime import datetime

from sqlalchemy import CheckConstraint, DateTime, String
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base, TimestampMixin, UUIDPrimaryKeyMixin


class User(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    __tablename__ = "users"
    __table_args__ = (
        # O serviço normaliza o e-mail; o banco garante que nenhum caminho burle isso.
        CheckConstraint("email = lower(email)", name="email_lowercase"),
    )

    email: Mapped[str] = mapped_column(String(320), unique=True)
    password_hash: Mapped[str] = mapped_column(String(255))
    full_name: Mapped[str] = mapped_column(String(150))
    is_active: Mapped[bool] = mapped_column(default=True, server_default="true")
    # Equipe da TIentrega: pode criar contas de usuário. NÃO concede acesso aos dados
    # das empresas; esse acesso depende sempre de um vínculo (CompanyMembership).
    is_platform_admin: Mapped[bool] = mapped_column(default=False, server_default="false")
    # Incrementada ao trocar a senha ou desativar a conta: invalida tokens de acesso antigos.
    credentials_version: Mapped[int] = mapped_column(default=0, server_default="0")
    failed_login_attempts: Mapped[int] = mapped_column(default=0, server_default="0")
    locked_until: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    last_login_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
