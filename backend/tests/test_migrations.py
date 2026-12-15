"""As migrações são a fonte do schema; estes testes garantem que elas estão corretas."""

from alembic.autogenerate import compare_metadata
from alembic.migration import MigrationContext
from sqlalchemy import CheckConstraint, Engine, inspect, text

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
    """O autogenerate do Alembic IGNORA CHECK constraints: uma CHECK criada, renomeada ou
    removida no model sem migração passaria pelo teste de sincronia acima.

    Compara os nomes. Mudanças só na expressão exigem teste de comportamento próprio.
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
                    "SELECT c.conname FROM pg_constraint c "
                    "JOIN pg_namespace n ON n.oid = c.connamespace "
                    "WHERE c.contype = 'c' AND n.nspname = 'public'"
                )
            )
        )
    assert expected == actual, f"models: {expected - actual}; banco: {actual - expected}"
