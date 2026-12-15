import pytest
from pydantic import PostgresDsn, SecretStr, ValidationError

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


_STRONG_DB = PostgresDsn("postgresql+psycopg://app:segredo-forte@db:5432/tiajuda")


def test_production_refuses_default_jwt_secret() -> None:
    with pytest.raises(ValidationError, match="jwt_secret_key"):
        Settings(  # type: ignore[call-arg]
            environment=Environment.PRODUCTION, database_url=_STRONG_DB, _env_file=None
        )


def test_production_refuses_short_jwt_secret() -> None:
    with pytest.raises(ValidationError, match="jwt_secret_key"):
        Settings(  # type: ignore[call-arg]
            environment=Environment.PRODUCTION,
            database_url=_STRONG_DB,
            jwt_secret_key=SecretStr("curto-demais"),
            _env_file=None,
        )


def test_production_requires_secure_refresh_cookie() -> None:
    with pytest.raises(ValidationError, match="refresh_cookie_secure"):
        Settings(  # type: ignore[call-arg]
            environment=Environment.PRODUCTION,
            database_url=_STRONG_DB,
            jwt_secret_key=SecretStr("s" * 48),
            refresh_cookie_secure=False,
            _env_file=None,
        )


def test_valid_production_settings_are_accepted() -> None:
    settings = Settings(  # type: ignore[call-arg]
        environment=Environment.PRODUCTION,
        database_url=_STRONG_DB,
        jwt_secret_key=SecretStr("s" * 48),
        _env_file=None,
    )
    assert settings.is_production
