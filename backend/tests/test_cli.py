import io
from contextlib import nullcontext
from datetime import UTC, datetime, timedelta

import pytest
from sqlalchemy.orm import Session

from app import cli
from app.core.config import get_settings
from app.core.security import verify_password
from app.modules.authentication import sessions
from app.modules.users import service as users_service


def test_create_admin_command(db_session: Session, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(cli, "open_session", lambda: nullcontext(db_session))
    monkeypatch.setattr("getpass.getpass", lambda *_: "senha administrativa longa")

    exit_code = cli.main(
        ["create-admin", "--email", "Admin@TIentrega-Teste.com.br", "--name", "Admin Fictício"]
    )

    assert exit_code == 0
    user = users_service.get_by_email(db_session, "admin@tientrega-teste.com.br")
    assert user is not None and user.is_platform_admin


def test_create_admin_rejects_mismatched_passwords(monkeypatch: pytest.MonkeyPatch) -> None:
    answers = iter(["senha administrativa longa", "outra senha qualquer"])
    monkeypatch.setattr("getpass.getpass", lambda *_: next(answers))
    assert cli.main(["create-admin", "--email", "a@tientrega-teste.com.br", "--name", "A"]) == 1


def test_create_user_command_creates_a_regular_user(
    db_session: Session, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(cli, "open_session", lambda: nullcontext(db_session))
    monkeypatch.setattr("sys.stdin", io.StringIO("senha do piloto longa\n"))

    exit_code = cli.main(
        [
            "create-user",
            "--email",
            "dono@negocio-teste.com.br",
            "--name",
            "Dono Fictício",
            "--password-stdin",
        ]
    )

    assert exit_code == 0
    user = users_service.get_by_email(db_session, "dono@negocio-teste.com.br")
    assert user is not None and not user.is_platform_admin


def test_create_user_reports_duplicate_email(
    db_session: Session, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.setattr(cli, "open_session", lambda: nullcontext(db_session))
    args = [
        "create-user",
        "--email",
        "dup@negocio-teste.com.br",
        "--name",
        "Dup",
        "--password-stdin",
    ]
    monkeypatch.setattr("sys.stdin", io.StringIO("senha do piloto longa\n"))
    assert cli.main(args) == 0
    monkeypatch.setattr("sys.stdin", io.StringIO("senha do piloto longa\n"))
    assert cli.main(args) == 1
    assert "Erro:" in capsys.readouterr().err


def test_reset_password_replaces_the_password_ends_sessions_and_unlocks(
    db_session: Session, monkeypatch: pytest.MonkeyPatch
) -> None:
    user = users_service.create_user(
        db_session,
        email="esqueceu@negocio-teste.com.br",
        password="senha antiga do piloto",
        full_name="Esqueceu",
    )
    issued = sessions.issue(db_session, user.id, get_settings())
    user.failed_login_attempts = 3
    user.locked_until = datetime.now(UTC) + timedelta(minutes=15)
    version = user.credentials_version
    db_session.commit()
    monkeypatch.setattr(cli, "open_session", lambda: nullcontext(db_session))
    monkeypatch.setattr("sys.stdin", io.StringIO("senha nova do piloto\n"))

    exit_code = cli.main(
        ["reset-password", "--email", "Esqueceu@negocio-teste.com.br", "--password-stdin"]
    )

    assert exit_code == 0
    db_session.refresh(user)
    assert verify_password("senha nova do piloto", user.password_hash)[0]
    assert not verify_password("senha antiga do piloto", user.password_hash)[0]
    assert user.credentials_version == version + 1
    assert user.locked_until is None and user.failed_login_attempts == 0
    db_session.refresh(issued.record)
    assert issued.record.revoked_at is not None


def test_reset_password_reports_unknown_email_and_weak_password(
    db_session: Session, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.setattr(cli, "open_session", lambda: nullcontext(db_session))
    monkeypatch.setattr("sys.stdin", io.StringIO("senha nova do piloto\n"))
    assert cli.main(["reset-password", "--email", "ninguem@x.com.br", "--password-stdin"]) == 1
    assert "Nenhum usuário" in capsys.readouterr().err

    users_service.create_user(
        db_session, email="fraca@negocio-teste.com.br", password="senha boa e longa", full_name="F"
    )
    monkeypatch.setattr("sys.stdin", io.StringIO("curta\n"))
    args = ["reset-password", "--email", "fraca@negocio-teste.com.br", "--password-stdin"]
    assert cli.main(args) == 1
    assert "Erro:" in capsys.readouterr().err


def test_cli_entrypoint_loads_every_model() -> None:
    """Regressão: o CLI, importado num processo novo, precisa enxergar todas as tabelas
    (antes, a FK audit_logs -> companies não era resolvida e o comando falhava)."""
    import subprocess
    import sys
    from pathlib import Path

    code = "import app.cli; from app.db.base import Base; Base.metadata.sorted_tables"
    result = subprocess.run(
        [sys.executable, "-c", code],
        cwd=Path(__file__).resolve().parents[1],
        capture_output=True,
        text=True,
        check=False,
    )
    assert result.returncode == 0, result.stderr


def test_frontend_api_contract_is_up_to_date() -> None:
    """O frontend gera os tipos a partir de `frontend/src/api/openapi.json`. Se a API mudar
    sem regenerar o arquivo, o frontend compila contra um contrato velho.

    Para corrigir: python -m app.cli export-openapi ../frontend/src/api/openapi.json
    e, no frontend, npm run api:types.
    """
    import json
    from pathlib import Path

    contract = Path(__file__).resolve().parents[2] / "frontend" / "src" / "api" / "openapi.json"
    if not contract.exists():
        pytest.skip("frontend ausente neste checkout")
    assert json.loads(contract.read_text(encoding="utf-8")) == cli.openapi_schema()
