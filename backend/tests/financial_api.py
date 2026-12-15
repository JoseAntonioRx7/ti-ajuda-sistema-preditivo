"""Cenário financeiro para testes de API. Todos os dados são FICTÍCIOS."""

import uuid
from dataclasses import dataclass, field
from typing import Any

from fastapi.testclient import TestClient
from httpx2 import Response
from sqlalchemy.orm import Session

from app.modules.companies.models import Company, MembershipRole
from tests import factories
from tests.api import API, LoggedUser, logged_user

OPENING_DATE = "2026-01-01"


@dataclass
class FinancialScenario:
    """Empresa com uma conta "Caixa" (R$ 1.000,00 em 01/01/2026) e duas categorias."""

    client: TestClient
    db: Session
    company: Company
    owner: LoggedUser
    account_id: str = ""
    income_category_id: str = ""
    expense_category_id: str = ""
    extra: dict[str, Any] = field(default_factory=dict)

    def url(self, path: str = "") -> str:
        return f"{API}/companies/{self.company.id}{path}"

    def call(
        self, method: str, path: str, json: Any = None, as_user: LoggedUser | None = None
    ) -> Response:
        user = as_user or self.owner
        return self.client.request(method, self.url(path), json=json, headers=user.headers)

    def ok(self, method: str, path: str, json: Any = None, expected: int = 200) -> Any:
        response = self.call(method, path, json)
        assert response.status_code == expected, response.text
        return response.json() if response.content else None

    def member(self, role: MembershipRole) -> LoggedUser:
        user = logged_user(self.client, self.db)
        factories.add_member(self.db, self.company, user.user, role)
        return user

    # Atalhos -----------------------------------------------------------------------

    def new_account(self, name: str, opening: str = "0.00", kind: str = "bank") -> str:
        body = {
            "name": name,
            "kind": kind,
            "opening_balance": opening,
            "opening_balance_on": OPENING_DATE,
        }
        account_id: str = self.ok("POST", "/cash-accounts", body, 201)["id"]
        return account_id

    def balance(self, account_id: str | None = None) -> str:
        balance: str = self.ok("GET", f"/cash-accounts/{account_id or self.account_id}")["balance"]
        return balance

    def transaction(self, kind: str, amount: str, day: str = "2026-03-10", **extra: Any) -> Any:
        body = {
            "kind": kind,
            "amount": amount,
            "occurred_on": day,
            "cash_account_id": self.account_id,
            "category_id": (
                self.income_category_id if kind == "income" else self.expense_category_id
            ),
            "description": f"Lançamento fictício de {amount}",
        } | extra
        return self.ok("POST", "/transactions", body, 201)

    def title(self, kind: str, amount: str, due_on: str = "2026-04-10", **extra: Any) -> Any:
        body = {"description": f"Título fictício {amount}", "amount": amount, "due_on": due_on}
        return self.ok("POST", f"/{kind}", body | extra, 201)


def build_scenario(
    client: TestClient, db: Session, name: str = "Padaria Fictícia"
) -> FinancialScenario:
    owner = logged_user(client, db)
    company = factories.make_company(db, name)
    factories.add_member(db, company, owner.user, MembershipRole.OWNER)
    scenario = FinancialScenario(client=client, db=db, company=company, owner=owner)
    scenario.account_id = scenario.new_account("Caixa", "1000.00", kind="cash")
    scenario.income_category_id = scenario.ok(
        "POST", "/categories", {"name": "Vendas", "kind": "income"}, 201
    )["id"]
    scenario.expense_category_id = scenario.ok(
        "POST",
        "/categories",
        {"name": "Aluguel", "kind": "expense", "cost_behavior": "fixed"},
        201,
    )["id"]
    return scenario


def random_id() -> str:
    return str(uuid.uuid4())
