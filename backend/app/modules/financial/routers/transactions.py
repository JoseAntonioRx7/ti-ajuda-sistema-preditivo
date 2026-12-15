import uuid
from datetime import date
from typing import Annotated

from fastapi import APIRouter, Query, Response, status

from app.modules.authentication.dependencies import DbSession
from app.modules.companies.dependencies import CompanyAccess, CompanyMember
from app.modules.financial.models import EntryKind
from app.modules.financial.repository import TransactionFilters
from app.modules.financial.routers import presenters
from app.modules.financial.schemas import (
    MAX_PAGE_SIZE,
    Page,
    TransactionCreate,
    TransactionRead,
    TransactionUpdate,
    TransferCreate,
    TransferRead,
)
from app.modules.financial.services import transactions as service

router = APIRouter(tags=["lançamentos"])

Limit = Annotated[int, Query(ge=1, le=MAX_PAGE_SIZE)]
Offset = Annotated[int, Query(ge=0)]


@router.get("/transactions", response_model=Page[TransactionRead])
def list_transactions(
    ctx: CompanyAccess,
    db: DbSession,
    start: date | None = None,
    end: date | None = None,
    kind: EntryKind | None = None,
    cash_account_id: uuid.UUID | None = None,
    category_id: uuid.UUID | None = None,
    include_transfers: bool = True,
    limit: Limit = 50,
    offset: Offset = 0,
) -> Page[TransactionRead]:
    """Mais recentes primeiro. `start`/`end` são inclusivos."""
    filters = TransactionFilters(
        start=start,
        end=end,
        kind=kind,
        cash_account_id=cash_account_id,
        category_id=category_id,
        include_transfers=include_transfers,
    )
    items, total = service.list_page(db, ctx, filters, limit, offset)
    return Page(
        items=[presenters.transaction(t) for t in items], total=total, limit=limit, offset=offset
    )


@router.post("/transactions", response_model=TransactionRead, status_code=status.HTTP_201_CREATED)
def create_transaction(
    payload: TransactionCreate, ctx: CompanyMember, db: DbSession
) -> TransactionRead:
    return presenters.transaction(service.create(db, ctx, payload))


@router.get("/transactions/{transaction_id}", response_model=TransactionRead)
def read_transaction(
    transaction_id: uuid.UUID, ctx: CompanyAccess, db: DbSession
) -> TransactionRead:
    return presenters.transaction(service.get(db, ctx, transaction_id))


@router.patch("/transactions/{transaction_id}", response_model=TransactionRead)
def update_transaction(
    transaction_id: uuid.UUID, payload: TransactionUpdate, ctx: CompanyMember, db: DbSession
) -> TransactionRead:
    """Só lançamentos manuais."""
    return presenters.transaction(service.update(db, ctx, transaction_id, payload))


@router.delete("/transactions/{transaction_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_transaction(transaction_id: uuid.UUID, ctx: CompanyMember, db: DbSession) -> Response:
    """Manual: exclui. Liquidação: estorna e reabre o título. Transferência: desfaz as duas
    pernas."""
    service.delete(db, ctx, transaction_id)
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.post("/transfers", response_model=TransferRead, status_code=status.HTTP_201_CREATED)
def create_transfer(payload: TransferCreate, ctx: CompanyMember, db: DbSession) -> TransferRead:
    """Move dinheiro entre contas da empresa. Não é receita nem despesa."""
    transfer_id, outgoing, incoming = service.transfer(db, ctx, payload)
    return TransferRead(
        transfer_id=transfer_id,
        outgoing=presenters.transaction(outgoing),
        incoming=presenters.transaction(incoming),
    )
