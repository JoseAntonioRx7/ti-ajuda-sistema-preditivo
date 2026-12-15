"""Configuração da aplicação, lida exclusivamente de variáveis de ambiente.

Nenhum segredo possui valor padrão utilizável em produção: a aplicação recusa
iniciar em `production` com configurações inseguras.
"""

from enum import StrEnum
from functools import lru_cache

from pydantic import Field, PostgresDsn, SecretStr, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

# Valor só para desenvolvimento e testes. Produção recusa iniciar com ele.
_DEV_JWT_SECRET = "dev-inseguro-troque-em-producao-0123456789abcdef"
MIN_JWT_SECRET_LENGTH = 32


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

    # Autenticação. O algoritmo do JWT é fixo no código (HS256): torná-lo configurável
    # abre espaço para ataques de confusão de algoritmo sem nenhum ganho no MVP.
    jwt_secret_key: SecretStr = SecretStr(_DEV_JWT_SECRET)
    access_token_ttl_minutes: int = Field(default=15, ge=1, le=60)
    refresh_token_ttl_days: int = Field(default=30, ge=1, le=90)
    # Navegadores aceitam cookies Secure em http://localhost; desligar só em casos específicos.
    refresh_cookie_secure: bool = True

    @model_validator(mode="after")
    def _validate_production(self) -> "Settings":
        if self.environment is Environment.PRODUCTION:
            if "tiajuda:tiajuda@" in str(self.database_url):
                raise ValueError("Credenciais padrão do banco não podem ser usadas em produção.")
            if self.database_echo:
                raise ValueError("database_echo expõe dados em log e é proibido em produção.")
            secret = self.jwt_secret_key.get_secret_value()
            if secret == _DEV_JWT_SECRET or len(secret) < MIN_JWT_SECRET_LENGTH:
                raise ValueError(
                    "jwt_secret_key deve ser definida em produção, com pelo menos "
                    f"{MIN_JWT_SECRET_LENGTH} caracteres aleatórios."
                )
            if not self.refresh_cookie_secure:
                raise ValueError("refresh_cookie_secure não pode ser desligado em produção.")
        return self

    @property
    def refresh_cookie_path(self) -> str:
        """O cookie de refresh só é enviado às rotas de autenticação."""
        return f"{self.api_prefix}/auth"

    @property
    def is_production(self) -> bool:
        return self.environment is Environment.PRODUCTION


@lru_cache
def get_settings() -> Settings:
    """Instância única das configurações (cacheada)."""
    return Settings()
