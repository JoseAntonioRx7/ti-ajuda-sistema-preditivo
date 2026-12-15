import uuid

from fastapi import APIRouter, Response, status

from app.modules.authentication.dependencies import DbSession
from app.modules.companies.dependencies import CompanyAccess, CompanyMember
from app.modules.financial.routers import presenters
from app.modules.financial.schemas import DebtCreate, DebtRead, DebtUpdate
from app.modules.financial.services import debts as service

router = APIRouter(prefix="/debts", tags=["dívidas"])


@router.get("", response_model=list[DebtRead])
def list_debts(ctx: CompanyAccess, db: DbSession) -> list[DebtRead]:
    return [presenters.debt(s) for s in service.list_summaries(db, ctx)]


@router.post("", response_model=DebtRead, status_code=status.HTTP_201_CREATED)
def create_debt(payload: DebtCreate, ctx: CompanyMember, db: DbSession) -> DebtRead:
    """Com `schedule`, gera as parcelas como contas a pagar mensais (listar em
    `/payables?...` ou pelo `debt_id` de cada parcela)."""
    return presenters.debt(service.create(db, ctx, payload))


@router.get("/{debt_id}", response_model=DebtRead)
def read_debt(debt_id: uuid.UUID, ctx: CompanyAccess, db: DbSession) -> DebtRead:
    return presenters.debt(service.get_summary(db, ctx, debt_id))


@router.patch("/{debt_id}", response_model=DebtRead)
def update_debt(
    debt_id: uuid.UUID, payload: DebtUpdate, ctx: CompanyMember, db: DbSession
) -> DebtRead:
    return presenters.debt(service.update(db, ctx, debt_id, payload))


@router.delete("/{debt_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_debt(debt_id: uuid.UUID, ctx: CompanyMember, db: DbSession) -> Response:
    """Só sem parcelas pagas; remove também as parcelas em aberto."""
    service.delete(db, ctx, debt_id)
    return Response(status_code=status.HTTP_204_NO_CONTENT)
