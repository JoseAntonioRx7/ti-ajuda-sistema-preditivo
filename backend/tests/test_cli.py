from contextlib import nullcontext

import pytest
from sqlalchemy.orm import Session

from app import cli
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
