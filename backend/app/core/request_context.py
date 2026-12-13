"""Identificador de requisição.

Cada requisição recebe um `X-Request-ID` (aceito do proxy, se válido, ou gerado). Ele é
devolvido na resposta, gravado na auditoria e usado como código de erro, o que permite
rastrear um problema do relato do usuário até o log.
"""

import re
import uuid
from contextvars import ContextVar

from starlette.types import ASGIApp, Message, Receive, Scope, Send

REQUEST_ID_HEADER = "x-request-id"
_VALID_REQUEST_ID = re.compile(r"^[A-Za-z0-9\-_.]{8,64}$")

_request_id: ContextVar[str | None] = ContextVar("request_id", default=None)


def get_request_id() -> str | None:
    return _request_id.get()


class RequestIdMiddleware:
    """Middleware ASGI puro (sem BaseHTTPMiddleware, que interfere em contextvars)."""

    def __init__(self, app: ASGIApp) -> None:
        self.app = app

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return

        incoming = dict(scope["headers"]).get(REQUEST_ID_HEADER.encode(), b"").decode("latin-1")
        request_id = incoming if _VALID_REQUEST_ID.match(incoming) else uuid.uuid4().hex
        # Sem reset ao final de propósito: o handler de erro 500 do Starlette roda FORA
        # deste middleware (na mesma task) e precisa ler o id. Cada requisição roda em
        # sua própria task/contexto, e o valor é sempre sobrescrito no início.
        _request_id.set(request_id)

        async def send_with_header(message: Message) -> None:
            if message["type"] == "http.response.start":
                message.setdefault("headers", [])
                message["headers"].append((REQUEST_ID_HEADER.encode(), request_id.encode()))
            await send(message)

        await self.app(scope, receive, send_with_header)
