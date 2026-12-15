import uuid

from fastapi import APIRouter, status

from app.modules.authentication.dependencies import DbSession
from app.modules.companies.dependencies import CompanyAccess, CompanyAdmin
from app.modules.financial.routers import presenters
from app.modules.financial.schemas import CashAccountCreate, CashAccountRead, CashAccountUpdate
from app.modules.financial.services import accounts as service

router = APIRouter(prefix="/cash-accounts", tags=["contas de caixa"])


@router.get("", response_model=list[CashAccountRead])
def list_accounts(
    ctx: CompanyAccess, db: DbSession, include_inactive: bool = False
) -> list[CashAccountRead]:
    return [presenters.account(a) for a in service.list_with_balances(db, ctx, include_inactive)]


@router.post("", response_model=CashAccountRead, status_code=status.HTTP_201_CREATED)
def create_account(payload: CashAccountCreate, ctx: CompanyAdmin, db: DbSession) -> CashAccountRead:
    return presenters.account(service.create(db, ctx, payload))


@router.get("/{cash_account_id}", response_model=CashAccountRead)
def read_account(cash_account_id: uuid.UUID, ctx: CompanyAccess, db: DbSession) -> CashAccountRead:
    return presenters.account(service.get_with_balance(db, ctx, cash_account_id))


@router.patch("/{cash_account_id}", response_model=CashAccountRead)
def update_account(
    cash_account_id: uuid.UUID, payload: CashAccountUpdate, ctx: CompanyAdmin, db: DbSession
) -> CashAccountRead:
    """Contas não são excluídas: desative com `is_active: false` (o histórico permanece)."""
    return presenters.account(service.update(db, ctx, cash_account_id, payload))
