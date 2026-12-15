"""Rotas do módulo financeiro, todas sob /companies/{company_id}.

Permissões (ver companies/permissions.py):
- leitura: qualquer participante da empresa (viewer+);
- lançamentos, títulos, dívidas e categorias: member+;
- contas de caixa (estrutura e saldo inicial): admin+.
"""

from fastapi import APIRouter

from app.modules.financial.routers import accounts, categories, debts, titles, transactions

router = APIRouter(prefix="/companies/{company_id}")
for module in (accounts, categories, transactions, titles, debts):
    router.include_router(module.router)
