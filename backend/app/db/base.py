"""Base declarativa, convenções e tipos compartilhados pelos models.

Convenções:
- Nomes de constraints determinísticos (necessário para migrações confiáveis).
- Enums armazenados como VARCHAR + CHECK, nunca ENUM nativo do PostgreSQL.
- Valores monetários sempre NUMERIC(14, 2) mapeados para `Decimal`.
"""

import uuid
from datetime import datetime
from decimal import Decimal
from enum import StrEnum
from typing import Annotated

from sqlalchemy import DateTime, Enum, MetaData, Numeric, UniqueConstraint, func, text
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column

NAMING_CONVENTION = {
    "ix": "ix_%(table_name)s_%(column_0_N_name)s",
    "uq": "uq_%(table_name)s_%(column_0_N_name)s",
    "ck": "ck_%(table_name)s_%(constraint_name)s",
    "fk": "fk_%(table_name)s_%(column_0_N_name)s",
    "pk": "pk_%(table_name)s",
}

MONEY_PRECISION = 14
MONEY_SCALE = 2

Money = Annotated[Decimal, mapped_column(Numeric(MONEY_PRECISION, MONEY_SCALE))]
"""Valor monetário em BRL. Nunca utilize float para dinheiro."""


class Base(DeclarativeBase):
    metadata = MetaData(naming_convention=NAMING_CONVENTION)


class UUIDPrimaryKeyMixin:
    id: Mapped[uuid.UUID] = mapped_column(
        primary_key=True,
        default=uuid.uuid4,
        server_default=text("gen_random_uuid()"),
    )


class TimestampMixin:
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        server_default=func.now(),
        onupdate=func.now(),
        nullable=False,
    )


def str_enum(enum_cls: type[StrEnum], name: str) -> Enum:
    """Enum persistido como VARCHAR com CHECK constraint.

    `name` vira o sufixo da CHECK constraint (ck_<tabela>_<name>).
    """
    return Enum(
        enum_cls,
        name=name,
        native_enum=False,
        create_constraint=True,
        validate_strings=True,
        length=max(len(member.value) for member in enum_cls),
        values_callable=lambda members: [member.value for member in members],
    )


def company_scoped_unique() -> UniqueConstraint:
    """UNIQUE (company_id, id): alvo das FKs compostas entre tabelas da mesma empresa.

    Permite que o banco impeça referências cruzadas entre empresas.
    """
    return UniqueConstraint("company_id", "id")
