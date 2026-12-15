"""Engine e sessões do banco de dados.

Escolha: SQLAlchemy síncrono. O FastAPI executa dependências e rotas síncronas
em threadpool, o que é suficiente para a carga esperada no MVP e simplifica
testes, migrações e a integração futura com Pandas.
"""

from collections.abc import Iterator
from functools import lru_cache

from sqlalchemy import Engine, create_engine, text
from sqlalchemy.orm import Session, sessionmaker

from app.core.config import get_settings

# Garante que TODOS os models estejam registrados antes de qualquer sessão ser usada,
# qualquer que seja o ponto de entrada (API, CLI, scripts). Sem isso, um processo que
# importe só parte dos models falha ao resolver chaves estrangeiras.
from app.db import registry as _registry  # noqa: F401


@lru_cache
def get_engine() -> Engine:
    settings = get_settings()
    return create_engine(
        str(settings.database_url),
        echo=settings.database_echo,
        pool_size=settings.database_pool_size,
        max_overflow=settings.database_max_overflow,
        pool_pre_ping=True,
    )


@lru_cache
def get_session_factory() -> sessionmaker[Session]:
    return sessionmaker(bind=get_engine(), autoflush=False, expire_on_commit=False)


def get_db() -> Iterator[Session]:
    """Dependência FastAPI: uma sessão por requisição.

    O commit é responsabilidade da camada de serviço; aqui garantimos rollback
    em caso de erro e o fechamento da sessão.
    """
    session = get_session_factory()()
    try:
        yield session
    except Exception:
        session.rollback()
        raise
    finally:
        session.close()


def ping_database(session: Session) -> None:
    """Executa uma consulta trivial; levanta exceção se o banco estiver indisponível."""
    session.execute(text("SELECT 1"))
