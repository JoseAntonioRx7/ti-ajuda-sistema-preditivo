"""Infraestrutura de testes.

- Os testes rodam contra PostgreSQL real (nunca SQLite): constraints, NUMERIC e FKs
  compostas fazem parte do que está sendo testado.
- O schema é criado pelas MIGRAÇÕES, não por `metadata.create_all`, garantindo que
  o banco testado seja o mesmo que vai para produção.
- Cada teste roda dentro de uma transação revertida ao final: testes independentes
  e banco limpo, sem custo de recriação.
"""

import os
from collections.abc import Iterator
from typing import TYPE_CHECKING

# Precisa acontecer antes de qualquer import de `app`, pois as configurações são cacheadas.
os.environ["TIAJUDA_ENVIRONMENT"] = "test"
os.environ["TIAJUDA_JWT_SECRET_KEY"] = "chave-exclusiva-para-testes-com-mais-de-32-caracteres"
# O TestClient usa http://; cookies Secure não seriam enviados de volta.
os.environ["TIAJUDA_REFRESH_COOKIE_SECURE"] = "false"
os.environ["TIAJUDA_ALLOW_PUBLIC_SIGNUP"] = "false"
os.environ["TIAJUDA_DATABASE_URL"] = os.environ.get(
    "TIAJUDA_TEST_DATABASE_URL",
    "postgresql+psycopg://tiajuda:tiajuda@localhost:5432/tiajuda_test",
)

from pathlib import Path

import pytest
from alembic.config import Config
from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlalchemy import Engine, create_engine, make_url, pool, text
from sqlalchemy.orm import Session

from alembic import command
from app.core.config import get_settings
from app.core.database import get_db
from app.main import create_app

if TYPE_CHECKING:
    from tests.financial_api import FinancialScenario

BACKEND_DIR = Path(__file__).resolve().parents[1]


def alembic_config() -> Config:
    config = Config(str(BACKEND_DIR / "alembic.ini"))
    config.attributes["configure_logger"] = False
    return config


@pytest.fixture(scope="session")
def engine() -> Iterator[Engine]:
    url = make_url(str(get_settings().database_url))
    # Trava de segurança: os testes apagam o schema inteiro.
    if not (url.database or "").endswith("_test"):
        pytest.exit(f"Banco de teste deve terminar com '_test' (recebido: {url.database!r}).")

    test_engine = create_engine(url, poolclass=pool.NullPool)
    with test_engine.begin() as conn:
        conn.execute(text("DROP SCHEMA IF EXISTS public CASCADE"))
        conn.execute(text("CREATE SCHEMA public"))

    with test_engine.begin() as conn:
        config = alembic_config()
        config.attributes["connection"] = conn
        command.upgrade(config, "head")

    yield test_engine
    test_engine.dispose()


@pytest.fixture
def db_session(engine: Engine) -> Iterator[Session]:
    """Sessão isolada: tudo que o teste grava é revertido ao final.

    `create_savepoint` permite que o código testado chame commit/rollback sem
    encerrar a transação externa.
    """
    connection = engine.connect()
    outer = connection.begin()
    session = Session(bind=connection, join_transaction_mode="create_savepoint")
    try:
        yield session
    finally:
        session.close()
        outer.rollback()
        connection.close()


@pytest.fixture
def app(db_session: Session) -> FastAPI:
    application = create_app(get_settings())
    application.dependency_overrides[get_db] = lambda: db_session
    return application


@pytest.fixture
def client(app: FastAPI) -> Iterator[TestClient]:
    with TestClient(app) as test_client:
        yield test_client


@pytest.fixture
def fin(client: TestClient, db_session: Session) -> "FinancialScenario":
    from tests.financial_api import build_scenario

    return build_scenario(client, db_session)
