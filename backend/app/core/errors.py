"""Tratamento seguro de erros.

Erros inesperados são registrados no log com um identificador e devolvidos ao
cliente sem stack trace, mensagens do banco ou dados internos.
"""

import logging
import uuid

from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse

logger = logging.getLogger("tiajuda.errors")


async def _unhandled_exception_handler(request: Request, exc: Exception) -> JSONResponse:
    error_id = str(uuid.uuid4())
    logger.exception("Erro não tratado [%s] em %s %s", error_id, request.method, request.url.path)
    return JSONResponse(
        status_code=500,
        content={
            "detail": "Erro interno. Informe o código ao suporte se o problema persistir.",
            "error_id": error_id,
        },
    )


def register_error_handlers(app: FastAPI) -> None:
    app.add_exception_handler(Exception, _unhandled_exception_handler)
