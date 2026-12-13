"""Configuração da aplicação, lida exclusivamente de variáveis de ambiente.

Nenhum segredo possui valor padrão utilizável em produção: a aplicação recusa
iniciar em `production` com configurações inseguras.
"""

from enum import StrEnum
from functools import lru_cache

from pydantic import Field, PostgresDsn, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


class Environment(StrEnum):
    DEVELOPMENT = "development"
    TEST = "test"
    PRODUCTION = "production"


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_prefix="TIAJUDA_",
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )

    environment: Environment = Environment.DEVELOPMENT
    app_name: str = "TIajuda API"
    api_prefix: str = "/api/v1"
    log_level: str = "INFO"

    database_url: PostgresDsn = Field(
        default=PostgresDsn("postgresql+psycopg://tiajuda:tiajuda@localhost:5432/tiajuda"),
        description="DSN SQLAlchemy. Use o driver psycopg 3: postgresql+psycopg://",
    )
    database_echo: bool = False
    database_pool_size: int = Field(default=5, ge=1)
    database_max_overflow: int = Field(default=10, ge=0)

    cors_allowed_origins: list[str] = Field(default_factory=list)

    @model_validator(mode="after")
    def _validate_production(self) -> "Settings":
        if self.environment is Environment.PRODUCTION:
            if "tiajuda:tiajuda@" in str(self.database_url):
                raise ValueError("Credenciais padrão do banco não podem ser usadas em produção.")
            if self.database_echo:
                raise ValueError("database_echo expõe dados em log e é proibido em produção.")
        return self

    @property
    def is_production(self) -> bool:
        return self.environment is Environment.PRODUCTION


@lru_cache
def get_settings() -> Settings:
    """Instância única das configurações (cacheada)."""
    return Settings()
