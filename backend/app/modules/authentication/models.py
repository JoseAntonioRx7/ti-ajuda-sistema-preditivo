"""Sessões de refresh (rotação com detecção de reuso).

Cada login cria uma FAMÍLIA de tokens. A cada refresh, o token usado é revogado e
um novo é emitido na mesma família. Se um token já revogado for apresentado de novo,
alguém está reutilizando um token roubado (ou antigo): a família inteira é revogada
e o usuário precisa entrar novamente.

Só o hash SHA-256 do token é armazenado; o valor existe apenas no cookie do cliente.
"""

import uuid
from datetime import datetime

from sqlalchemy import DateTime, ForeignKey, String, func
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base, UUIDPrimaryKeyMixin


class RefreshToken(UUIDPrimaryKeyMixin, Base):
    __tablename__ = "refresh_tokens"

    user_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"), index=True
    )
    family_id: Mapped[uuid.UUID] = mapped_column(index=True)
    token_hash: Mapped[str] = mapped_column(String(64), unique=True)
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    revoked_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )
