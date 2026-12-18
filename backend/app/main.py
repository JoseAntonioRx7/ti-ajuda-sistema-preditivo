"""Ponto de entrada da API TIajuda."""

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app.core.config import Settings, get_settings
from app.core.errors import register_error_handlers
from app.core.logging import configure_logging
from app.core.request_context import RequestIdMiddleware
from app.modules.advisor.router import router as advisor_router
from app.modules.analytics.router import router as analytics_router
from app.modules.authentication.router import router as auth_router
from app.modules.companies.router import router as companies_router
from app.modules.financial.routers import router as financial_router
from app.modules.health.router import router as health_router
from app.modules.users.router import router as users_router


def create_app(settings: Settings | None = None) -> FastAPI:
    settings = settings or get_settings()
    configure_logging(settings.log_level)

    app = FastAPI(
        title=settings.app_name,
        version="0.1.0",
        # Documentação interativa desligada em produção para reduzir superfície exposta.
        docs_url=None if settings.is_production else "/docs",
        redoc_url=None,
        openapi_url=None if settings.is_production else "/openapi.json",
    )

    if settings.cors_allowed_origins:
        app.add_middleware(
            CORSMiddleware,
            allow_origins=settings.cors_allowed_origins,
            allow_credentials=True,
            allow_methods=["GET", "POST", "PUT", "PATCH", "DELETE"],
            allow_headers=["Authorization", "Content-Type", "X-Request-ID"],
            expose_headers=["X-Request-ID"],
        )
    app.add_middleware(RequestIdMiddleware)

    register_error_handlers(app)
    for router in (
        health_router,
        auth_router,
        users_router,
        companies_router,
        financial_router,
        analytics_router,
        advisor_router,
    ):
        app.include_router(router, prefix=settings.api_prefix)
    return app


app = create_app()
