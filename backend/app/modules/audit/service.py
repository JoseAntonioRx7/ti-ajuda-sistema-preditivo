"""Gravação de eventos de auditoria.

Chamado pelos serviços de domínio DENTRO da mesma transação da alteração: ou a
alteração e o registro são gravados juntos, ou nenhum dos dois.
"""

import uuid
from datetime import date, datetime
from decimal import Decimal
from enum import Enum
from typing import Any

from sqlalchemy.orm import Session

from app.core.request_context import get_request_id
from app.modules.audit.models import AuditAction, AuditLog


def to_json_value(value: Any) -> Any:
    """Converte valores de domínio para algo serializável em JSONB sem perda."""
    if isinstance(value, Enum):
        return value.value
    if isinstance(value, uuid.UUID | Decimal):
        return str(value)
    if isinstance(value, date | datetime):
        return value.isoformat()
    return value


def diff(before: dict[str, Any], after: dict[str, Any]) -> dict[str, Any]:
    """Somente os campos que mudaram, no formato {campo: {"from": ..., "to": ...}}."""
    return {
        key: {"from": to_json_value(before.get(key)), "to": to_json_value(value)}
        for key, value in after.items()
        if before.get(key) != value
    }


def record_event(
    db: Session,
    *,
    action: AuditAction,
    entity_type: str,
    entity_id: uuid.UUID | None,
    actor_user_id: uuid.UUID | None,
    company_id: uuid.UUID | None = None,
    changes: dict[str, Any] | None = None,
) -> None:
    db.add(
        AuditLog(
            action=action,
            entity_type=entity_type,
            entity_id=entity_id,
            actor_user_id=actor_user_id,
            company_id=company_id,
            changes=changes,
            request_id=get_request_id(),
        )
    )
