"""Comandos administrativos.

Uso:
    python -m app.cli create-admin --email voce@tientrega.com.br --name "Seu Nome"
    python -m app.cli export-openapi ../frontend/src/api/openapi.json
    python -m app.cli seed-demo --email demo@tientrega.com.br --name "Demonstração"

A senha é pedida no terminal (nunca passe senhas como argumento: elas ficam no
histórico do shell e na lista de processos).
"""

import argparse
import getpass
import json
import sys
from contextlib import AbstractContextManager
from pathlib import Path
from typing import Any

from sqlalchemy.orm import Session

from app.core.database import get_session_factory
from app.core.exceptions import DomainError
from app.modules.users import service as users_service


def open_session() -> AbstractContextManager[Session]:
    return get_session_factory()()


def create_admin(session: Session, email: str, full_name: str, password: str) -> None:
    user = users_service.create_user(
        session, email=email, password=password, full_name=full_name, is_platform_admin=True
    )
    print(f"Administrador criado: {user.email} ({user.id})")


def openapi_schema() -> dict[str, Any]:
    """O contrato da API, do qual o frontend gera os tipos (npm run api:types)."""
    from app.core.config import get_settings
    from app.main import create_app

    return create_app(get_settings()).openapi()


def export_openapi(target: Path) -> None:
    target.write_text(
        json.dumps(openapi_schema(), ensure_ascii=False, indent=2, sort_keys=True) + "\n",
        encoding="utf-8",
    )
    print(f"Contrato da API exportado para {target}")


def seed_demo(session: Session, email: str, full_name: str, password: str) -> None:
    """Cria (ou reaproveita) o usuário e uma empresa de demonstração com dados fictícios."""
    from app.demo import seed_demo as build

    user = users_service.get_by_email(session, email)
    if user is None:
        user = users_service.create_user(
            session, email=email, password=password, full_name=full_name
        )
    ctx = build(session, user)
    print(f"Empresa de demonstração criada: {ctx.company.name} ({ctx.company_id})")
    print(f"Entre com {user.email}.")


def _read_password(from_stdin: bool) -> str | None:
    if from_stdin:
        return sys.stdin.readline().rstrip("\n")
    password = getpass.getpass("Senha: ")
    if password != getpass.getpass("Confirme a senha: "):
        print("As senhas não conferem.", file=sys.stderr)
        return None
    return password


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="python -m app.cli", description="Administração TIajuda")
    commands = parser.add_subparsers(dest="command", required=True)
    admin = commands.add_parser("create-admin", help="Cria um administrador da plataforma")
    admin.add_argument("--email", required=True)
    admin.add_argument("--name", required=True)
    export = commands.add_parser("export-openapi", help="Exporta o contrato da API (JSON)")
    export.add_argument("target", type=Path)
    demo = commands.add_parser(
        "seed-demo", help="Cria uma empresa de demonstração com dados fictícios (não em produção)"
    )
    demo.add_argument("--email", required=True)
    demo.add_argument("--name", required=True)
    demo.add_argument(
        "--password-stdin", action="store_true", help="Lê a senha da entrada padrão (automação)"
    )
    args = parser.parse_args(argv)

    if args.command == "seed-demo":
        from app.core.config import get_settings

        if get_settings().is_production:
            print("Dados de demonstração não são criados em produção.", file=sys.stderr)
            return 1
        password = _read_password(args.password_stdin)
        if password is None:
            return 1
        try:
            with open_session() as session:
                seed_demo(session, args.email, args.name, password)
        except DomainError as exc:
            print(f"Erro: {exc.message}", file=sys.stderr)
            return 1
        return 0

    if args.command == "export-openapi":
        export_openapi(args.target)
        return 0

    if args.command == "create-admin":
        password = getpass.getpass("Senha: ")
        if password != getpass.getpass("Confirme a senha: "):
            print("As senhas não conferem.", file=sys.stderr)
            return 1
        try:
            with open_session() as session:
                create_admin(session, args.email, args.name, password)
        except DomainError as exc:
            print(f"Erro: {exc.message}", file=sys.stderr)
            return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
