"""As migrações são a fonte do schema; estes testes garantem que elas estão corretas."""

import pytest
from alembic.autogenerate import compare_metadata
from alembic.migration import MigrationContext
from sqlalchemy import CheckConstraint, Engine, inspect, text
from sqlalchemy.exc import IntegrityError

from alembic import command
from app.db.registry import Base
from tests.conftest import alembic_config


def test_models_and_migrations_are_in_sync(engine: Engine) -> None:
    """Falha se alguém alterar um model sem criar a migração correspondente."""
    with engine.connect() as conn:
        context = MigrationContext.configure(
            conn, opts={"compare_type": True, "compare_server_default": True}
        )
        diff = compare_metadata(context, Base.metadata)
    assert diff == [], f"Models divergem das migrações: {diff}"


def test_downgrade_and_upgrade_roundtrip(engine: Engine) -> None:
    """Executado dentro de uma transação revertida (DDL transacional do PostgreSQL)."""
    with engine.connect() as conn:
        trans = conn.begin()
        try:
            config = alembic_config()
            config.attributes["connection"] = conn

            command.downgrade(config, "base")
            assert set(inspect(conn).get_table_names()) == {"alembic_version"}

            command.upgrade(config, "head")
            assert "financial_transactions" in inspect(conn).get_table_names()
        finally:
            trans.rollback()


def test_check_constraints_match_models(engine: Engine) -> None:
    """O autogenerate do Alembic ignora CHECK constraints; este teste cobre a lacuna.

    Compara os NOMES das CHECKs dos models com as do banco. Mudanças só na expressão
    precisam de teste de comportamento (ver o teste do CNPJ abaixo).
    """
    expected = {
        str(constraint.name)
        for table in Base.metadata.tables.values()
        for constraint in table.constraints
        if isinstance(constraint, CheckConstraint)
    }
    with engine.connect() as conn:
        actual = set(
            conn.scalars(
                text(
                    "SELECT conname FROM pg_constraint c "
                    "JOIN pg_namespace n ON n.oid = c.connamespace "
                    "WHERE c.contype = 'c' AND n.nspname = 'public'"
                )
            )
        )
    assert expected == actual


@pytest.mark.parametrize(
    ("document", "accepted"),
    [("52998224725", True), ("12ABC34501DE35", True), ("12abc34501de35", False), ("123", False)],
)
def test_legal_document_check_accepts_alphanumeric_cnpj(
    engine: Engine, document: str, accepted: bool
) -> None:
    with engine.connect() as conn, conn.begin() as trans:
        statement = text(
            "INSERT INTO companies (name, legal_document, segment, business_size) "
            "VALUES ('Fictícia', :doc, 'retail', 'mei')"
        )
        try:
            if accepted:
                conn.execute(statement, {"doc": document})
            else:
                with pytest.raises(IntegrityError, match="ck_companies_legal_document_format"):
                    conn.execute(statement, {"doc": document})
        finally:
            trans.rollback()
