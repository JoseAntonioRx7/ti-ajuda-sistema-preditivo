"""Empresa de demonstração: uma padaria FICTÍCIA com seis meses de movimento.

Serve para mostrar o TIajuda funcionando (telas, testes de ponta a ponta, apresentação
interna) sem usar dados de cliente. Tudo passa pelos mesmos serviços da API, então as
regras de negócio (datas, categorias, liquidações) valem aqui também.

A história foi montada para exercitar as sugestões: as vendas pagam a operação com
pouca folga, as retiradas dos sócios são maiores que o resultado, há uma parcela de
financiamento e um cliente atrasado. O caixa vem caindo e a reserva está abaixo da meta.

Os valores são gerados com semente fixa: a mesma data de hoje produz os mesmos números.
"""

import random
from dataclasses import dataclass
from datetime import date, timedelta
from decimal import Decimal

from sqlalchemy.orm import Session

from app.modules.analytics import service as analytics
from app.modules.analytics.schemas import ParametersUpdate
from app.modules.companies import service as companies
from app.modules.companies.dependencies import CompanyContext
from app.modules.companies.models import BusinessSegment, BusinessSize, CompanyMembership
from app.modules.companies.schemas import CompanyCreate
from app.modules.financial.common import company_today
from app.modules.financial.models import (
    AccountPayable,
    CashAccount,
    CashAccountKind,
    DebtKind,
    EntryKind,
    FinancialCategory,
)
from app.modules.financial.schemas import (
    CashAccountCreate,
    DebtCreate,
    InstallmentSchedule,
    SettlementCreate,
    TitleCreate,
    TransactionCreate,
)
from app.modules.financial.services import accounts, categories, debts, titles, transactions
from app.modules.users.models import User

DEMO_COMPANY_NAME = "Padaria Pão Dourado (demonstração)"
HISTORY_DAYS = 180
_CENTS = Decimal("0.01")


@dataclass
class _Demo:
    session: Session
    ctx: CompanyContext
    today: date
    rng: random.Random
    category: dict[str, FinancialCategory]
    bank: CashAccount
    cash: CashAccount

    def money(self, base: float, spread: float = 0.0) -> Decimal:
        value = base * (1 + self.rng.uniform(-spread, spread))
        return Decimal(str(value)).quantize(_CENTS)

    def tx(self, kind: EntryKind, amount: Decimal, day: date, category: str, text: str) -> None:
        account = (
            self.cash if category == "Vendas de produtos" and day.weekday() >= 5 else self.bank
        )
        transactions.create(
            self.session,
            self.ctx,
            TransactionCreate(
                kind=kind,
                amount=amount,
                occurred_on=day,
                cash_account_id=account.id,
                category_id=self.category[category].id,
                description=text,
            ),
        )

    def title(
        self,
        spec: titles.TitleSpec,
        amount: Decimal,
        due: date,
        category: str,
        text: str,
        counterparty: str,
        paid_on: date | None = None,
    ) -> None:
        view = titles.create(
            self.session,
            self.ctx,
            spec,
            TitleCreate(
                description=text,
                amount=amount,
                due_on=due,
                category_id=self.category[category].id,
                counterparty=counterparty,
            ),
        )
        if paid_on is not None:
            titles.settle(
                self.session,
                self.ctx,
                spec,
                view.title.id,
                SettlementCreate(cash_account_id=self.bank.id, occurred_on=paid_on),
            )


def _month_days(start: date, end: date, day_of_month: int) -> list[date]:
    days, cursor = [], date(start.year, start.month, 1)
    while cursor <= end:
        candidate = cursor.replace(day=min(day_of_month, 28))
        if start <= candidate <= end:
            days.append(candidate)
        cursor = (cursor + timedelta(days=32)).replace(day=1)
    return days


def seed_demo(session: Session, owner: User) -> CompanyContext:
    company = companies.create_company(
        session,
        CompanyCreate(
            name=DEMO_COMPANY_NAME,
            segment=BusinessSegment.FOOD_SERVICE,
            business_size=BusinessSize.MICRO,
        ),
        owner,
    )
    membership = session.query(CompanyMembership).filter_by(company_id=company.id).one()
    ctx = CompanyContext(company=company, membership=membership, user=owner)
    today = company_today(company)
    start = today - timedelta(days=HISTORY_DAYS)

    categories.apply_defaults(session, ctx)
    by_name = {
        c.name: c for c in session.query(FinancialCategory).filter_by(company_id=company.id).all()
    }
    bank = accounts.create(
        session,
        ctx,
        CashAccountCreate(
            name="Conta da padaria",
            kind=CashAccountKind.BANK,
            opening_balance=Decimal("26000.00"),
            opening_balance_on=start,
        ),
    ).account
    cash = accounts.create(
        session,
        ctx,
        CashAccountCreate(
            name="Caixa da loja",
            kind=CashAccountKind.CASH,
            opening_balance=Decimal("800.00"),
            opening_balance_on=start,
        ),
    ).account
    demo = _Demo(session, ctx, today, random.Random(today.toordinal()), by_name, bank, cash)
    income, expense = EntryKind.INCOME, EntryKind.EXPENSE

    # Dia a dia: vendas diárias e compras de insumos duas vezes por semana.
    day = start + timedelta(days=1)
    while day <= today - timedelta(days=1):
        weekend = day.weekday() >= 5
        demo.tx(
            income,
            demo.money(1450 if weekend else 1000, 0.18),
            day,
            "Vendas de produtos",
            "Vendas do dia",
        )
        if day.weekday() in (0, 3):
            demo.tx(
                expense,
                demo.money(1650, 0.15),
                day,
                "Insumos e ingredientes",
                "Farinha, fermento e laticínios",
            )
        if day.weekday() == 4:
            demo.tx(expense, demo.money(260, 0.2), day, "Embalagens", "Sacos e caixas")
        day += timedelta(days=1)

    # Mensais lançados direto (sem conta agendada).
    for due in _month_days(start, today - timedelta(days=1), 20):
        demo.tx(
            expense,
            demo.money(1950, 0.05),
            due,
            "Impostos sobre vendas (DAS/Simples)",
            "DAS do mês",
        )
        demo.tx(
            expense,
            demo.money(980, 0.05),
            due,
            "Taxas de cartão e maquininha",
            "Taxas da maquininha",
        )
    for due in _month_days(start, today - timedelta(days=1), 15):
        demo.tx(expense, demo.money(1150, 0.12), due, "Energia elétrica", "Conta de luz")
        demo.tx(expense, demo.money(640, 0.1), due, "Gás", "Gás dos fornos")
        demo.tx(
            expense,
            Decimal("480.00"),
            due,
            "Contador e serviços profissionais",
            "Honorários do contador",
        )
    for due in _month_days(start, today - timedelta(days=1), 10):
        demo.tx(expense, Decimal("5500.00"), due, "Retiradas dos sócios", "Retirada dos sócios")

    # Aluguel e folha como contas agendadas: as passadas pagas, as próximas em aberto.
    horizon = today + timedelta(days=90)
    for due in _month_days(start, horizon, 5):
        paid = due + timedelta(days=1) if due < today else None
        demo.title(
            titles.PAYABLE,
            Decimal("4200.00"),
            due,
            "Aluguel",
            "Aluguel da loja",
            "Imobiliária Exemplo",
            paid,
        )
        demo.title(
            titles.PAYABLE,
            Decimal("9600.00"),
            due,
            "Salários e encargos",
            "Folha de pagamento",
            "Equipe",
            paid,
        )

    # Encomendas para empresas: a cada 15 dias, o cliente costuma pagar 3 dias depois.
    due = start + timedelta(days=20)
    while due <= horizon:
        paid = due + timedelta(days=3) if due + timedelta(days=3) < today else None
        demo.title(
            titles.RECEIVABLE,
            demo.money(2600, 0.1),
            due,
            "Vendas de produtos",
            "Coffee break corporativo",
            "Escritório Fictício Ltda.",
            paid,
        )
        due += timedelta(days=15)
    demo.title(
        titles.RECEIVABLE,
        Decimal("1840.00"),
        today - timedelta(days=12),
        "Vendas de produtos",
        "Encomenda de festa",
        "Cliente Fictício",
        None,
    )

    # Compra a prazo de um fornecedor, vencendo em breve.
    demo.title(
        titles.PAYABLE,
        Decimal("3400.00"),
        today + timedelta(days=9),
        "Insumos e ingredientes",
        "Compra grande de farinha",
        "Moinho Fictício",
        None,
    )

    # Financiamento do forno: 12 parcelas; as vencidas foram pagas no dia.
    debt = debts.create(
        session,
        ctx,
        DebtCreate(
            creditor="Banco Fictício",
            description="Financiamento do forno",
            kind=DebtKind.FINANCING,
            principal_amount=Decimal("18000.00"),
            contracted_on=today - timedelta(days=130),
            installments_count=12,
            schedule=InstallmentSchedule(
                installment_amount=Decimal("1680.00"),
                first_due_on=today - timedelta(days=100),
                category_id=by_name["Pagamento de empréstimos"].id,
            ),
        ),
    )
    installments = (
        session.query(AccountPayable)
        .filter_by(company_id=company.id, debt_id=debt.debt.id)
        .order_by(AccountPayable.due_on)
        .all()
    )
    for installment in installments:
        if installment.due_on < today:
            titles.settle(
                session,
                ctx,
                titles.PAYABLE,
                installment.id,
                SettlementCreate(cash_account_id=bank.id, occurred_on=installment.due_on),
            )

    analytics.update_parameters(
        session,
        ctx,
        ParametersUpdate(
            min_cash_reserve_days=30,
            target_operating_margin=Decimal("0.12"),
            max_debt_service_ratio=Decimal("0.08"),
        ),
    )
    return ctx
