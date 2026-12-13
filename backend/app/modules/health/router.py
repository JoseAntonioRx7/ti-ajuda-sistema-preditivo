"""Verificações de saúde.

- `/health`: o processo está de pé (liveness). Não toca no banco.
- `/health/ready`: a aplicação consegue atender (readiness). Verifica o banco.
"""

import logging
from typing import Annotated

from fastapi import APIRouter, Depends, status
from fastapi.responses import JSONResponse
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session

from app.core.database import get_db, ping_database

logger = logging.getLogger("tiajuda.health")

router = APIRouter(prefix="/health", tags=["health"])


@router.get("")
def liveness() -> dict[str, str]:
    return {"status": "ok"}


@router.get("/ready", response_model=None)
def readiness(db: Annotated[Session, Depends(get_db)]) -> dict[str, str] | JSONResponse:
    try:
        ping_database(db)
    except SQLAlchemyError:
        logger.warning("Banco de dados indisponível na verificação de readiness", exc_info=True)
        return JSONResponse(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            content={"status": "unavailable", "database": "unreachable"},
        )
    return {"status": "ok", "database": "ok"}
