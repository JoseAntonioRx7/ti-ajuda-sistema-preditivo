"""Comandos administrativos.

Uso:
    python -m app.cli create-admin --email voce@tientrega.com.br --name "Seu Nome"

A senha é pedida no terminal (nunca passe senhas como argumento: elas ficam no
histórico do shell e na lista de processos).
"""

import argparse
import getpass
import sys
from contextlib import AbstractContextManager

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


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="python -m app.cli", description="Administração TIajuda")
    commands = parser.add_subparsers(dest="command", required=True)
    admin = commands.add_parser("create-admin", help="Cria um administrador da plataforma")
    admin.add_argument("--email", required=True)
    admin.add_argument("--name", required=True)
    args = parser.parse_args(argv)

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
