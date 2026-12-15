"""Utilitários compartilhados pelos serviços financeiros."""

import calendar
from datetime import date, datetime
from enum import Enum
from typing import Any
from zoneinfo import ZoneInfo

from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core.exceptions import BusinessRuleError, ConflictError
from app.modules.companies.models import Company


def company_today(company: Company) -> date:
    """ "Hoje" no fuso da empresa. Um lançamento feito às 22h em Fortaleza não pode
    cair no dia seguinte só porque o servidor está em UTC."""
    return datetime.now(ZoneInfo(company.timezone)).date()


def ensure_not_in_future(company: Company, day: date, what: str = "A data") -> None:
    """Regime de caixa: só registramos dinheiro que JÁ entrou ou saiu."""
    if day > company_today(company):
        raise BusinessRuleError(
            f"{what} não pode estar no futuro. Para valores futuros, use contas a pagar/receber."
        )


def add_months(day: date, months: int) -> date:
    """Mesmo dia `months` meses depois, ajustado ao fim do mês (31/01 + 1 → 28/02)."""
    month_index = day.month - 1 + months
    year, month = day.year + month_index // 12, month_index % 12 + 1
    return date(year, month, min(day.day, calendar.monthrange(year, month)[1]))


def snapshot(entity: object, fields: tuple[str, ...]) -> dict[str, Any]:
    """Valores serializáveis em JSON para a auditoria (Decimal/data/UUID/enum → texto)."""
    result: dict[str, Any] = {}
    for field in fields:
        value = getattr(entity, field)
        if isinstance(value, Enum):
            value = value.value
        result[field] = (
            value if value is None or isinstance(value, bool | int | str) else str(value)
        )
    return result


def flush_or_conflict(session: Session, message: str) -> None:
    """Grava pendências; violação de UNIQUE vira 409 com mensagem para o usuário.

    A verificação prévia no serviço cobre o caso comum; esta cobre a corrida entre
    duas requisições simultâneas.
    """
    try:
        session.flush()
    except IntegrityError as exc:
        session.rollback()
        if "unique" in str(exc.orig).lower():
            raise ConflictError(message) from exc
        raise
