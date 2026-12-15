"""Tradução de exceções para respostas HTTP.

- Erros de domínio viram respostas com `detail` e `code` estáveis (o frontend usa `code`).
- Erros de validação (422) são devolvidos SEM o valor enviado: o formato padrão do
  FastAPI ecoa a entrada (`input`), o que devolveria senhas e documentos na resposta e
  nos logs de proxies.
- Erros inesperados são registrados no log com um identificador e devolvidos sem stack
  trace, mensagens do banco ou dados internos.
"""

import logging
import uuid
from typing import Any

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse

from app.core.exceptions import AuthenticationError, DomainError
from app.core.request_context import get_request_id

logger = logging.getLogger("tiajuda.errors")


async def _domain_error_handler(request: Request, exc: Exception) -> JSONResponse:
    assert isinstance(exc, DomainError)
    headers = {"WWW-Authenticate": "Bearer"} if isinstance(exc, AuthenticationError) else None
    return JSONResponse(
        status_code=exc.status_code,
        content={"detail": exc.message, "code": exc.code},
        headers=headers,
    )


def _sanitize(errors: Any) -> list[dict[str, Any]]:
    return [
        {"loc": list(error.get("loc", ())), "msg": error.get("msg"), "type": error.get("type")}
        for error in errors
    ]


async def _validation_error_handler(request: Request, exc: Exception) -> JSONResponse:
    assert isinstance(exc, RequestValidationError)
    return JSONResponse(
        status_code=422,
        content={"detail": _sanitize(exc.errors()), "code": "validation_error"},
    )


async def _unhandled_exception_handler(request: Request, exc: Exception) -> JSONResponse:
    error_id = get_request_id() or uuid.uuid4().hex
    logger.exception("Erro não tratado [%s] em %s %s", error_id, request.method, request.url.path)
    return JSONResponse(
        status_code=500,
        content={
            "detail": "Erro interno. Informe o código ao suporte se o problema persistir.",
            "code": "internal_error",
            "error_id": error_id,
        },
    )


def register_error_handlers(app: FastAPI) -> None:
    app.add_exception_handler(DomainError, _domain_error_handler)
    app.add_exception_handler(RequestValidationError, _validation_error_handler)
    app.add_exception_handler(Exception, _unhandled_exception_handler)
