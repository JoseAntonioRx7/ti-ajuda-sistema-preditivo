import pytest
from pydantic import PostgresDsn, ValidationError

from app.core.config import Environment, Settings


def test_production_refuses_default_database_credentials() -> None:
    with pytest.raises(ValidationError, match="Credenciais padrão"):
        Settings(environment=Environment.PRODUCTION, _env_file=None)  # type: ignore[call-arg]


def test_production_refuses_sql_echo() -> None:
    with pytest.raises(ValidationError, match="database_echo"):
        Settings(  # type: ignore[call-arg]
            environment=Environment.PRODUCTION,
            database_url=PostgresDsn("postgresql+psycopg://app:segredo-forte@db:5432/tiajuda"),
            database_echo=True,
            _env_file=None,
        )
