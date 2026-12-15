"""Gravação de eventos de auditoria.

A auditoria é gravada na MESMA transação da operação auditada: se a operação falhar,
o registro não existe; se o registro falhar, a operação é desfeita.
Nunca grave senhas, tokens ou hashes em `changes`.
"""

import uuid
from typing import Any

from sqlalchemy.orm import Session

from app.core.request_context import get_request_id
from app.modules.audit.models import AuditAction, AuditLog


def record(
    session: Session,
    *,
    action: AuditAction,
    entity_type: str,
    entity_id: uuid.UUID | None,
    actor_user_id: uuid.UUID | None,
    company_id: uuid.UUID | None = None,
    changes: dict[str, Any] | None = None,
) -> AuditLog:
    entry = AuditLog(
        action=action,
        entity_type=entity_type,
        entity_id=entity_id,
        actor_user_id=actor_user_id,
        company_id=company_id,
        changes=changes,
        request_id=get_request_id(),
    )
    session.add(entry)
    return entry


def diff(before: dict[str, Any], after: dict[str, Any]) -> dict[str, Any]:
    """Somente os campos alterados, no formato {campo: {"de": x, "para": y}}."""
    return {
        key: {"de": before.get(key), "para": value}
        for key, value in after.items()
        if before.get(key) != value
    }
