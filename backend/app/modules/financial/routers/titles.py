"""Contas a pagar e a receber: o mesmo conjunto de rotas para os dois sentidos."""

import uuid
from datetime import date
from typing import Annotated

from fastapi import APIRouter, Query, Response, status

from app.modules.authentication.dependencies import DbSession
from app.modules.companies.dependencies import CompanyAccess, CompanyMember
from app.modules.financial.repository import TitleFilters
from app.modules.financial.routers import presenters
from app.modules.financial.schemas import (
    MAX_PAGE_SIZE,
    Page,
    SettlementCreate,
    TitleCreate,
    TitleDetail,
    TitleRead,
    TitleStatusFilter,
    TitleUpdate,
    TransactionRead,
)
from app.modules.financial.services import titles as service
from app.modules.financial.services.titles import PAYABLE, RECEIVABLE, TitleSpec


class SettlementResult(TitleRead):
    transaction: TransactionRead


def _build(spec: TitleSpec, prefix: str, tag: str) -> APIRouter:
    router = APIRouter(prefix=prefix, tags=[tag])

    @router.get("", response_model=Page[TitleRead])
    def list_titles(
        ctx: CompanyAccess,
        db: DbSession,
        status_filter: Annotated[TitleStatusFilter | None, Query(alias="status")] = None,
        due_from: date | None = None,
        due_to: date | None = None,
        limit: Annotated[int, Query(ge=1, le=MAX_PAGE_SIZE)] = 50,
        offset: Annotated[int, Query(ge=0)] = 0,
    ) -> Page[TitleRead]:
        """Ordenado por vencimento. `status=overdue` lista os vencidos em aberto."""
        filters = TitleFilters(status=status_filter, due_from=due_from, due_to=due_to)
        views, total = service.list_views(db, ctx, spec, filters, limit, offset)
        return Page(
            items=[presenters.title(v) for v in views], total=total, limit=limit, offset=offset
        )

    @router.post("", response_model=TitleRead, status_code=status.HTTP_201_CREATED)
    def create_title(payload: TitleCreate, ctx: CompanyMember, db: DbSession) -> TitleRead:
        return presenters.title(service.create(db, ctx, spec, payload))

    @router.get("/{title_id}", response_model=TitleDetail)
    def read_title(title_id: uuid.UUID, ctx: CompanyAccess, db: DbSession) -> TitleDetail:
        view = service.view(db, ctx, spec, title_id)
        return presenters.title_detail(view, service.settlements(db, ctx, spec, title_id))

    @router.patch("/{title_id}", response_model=TitleRead)
    def update_title(
        title_id: uuid.UUID, payload: TitleUpdate, ctx: CompanyMember, db: DbSession
    ) -> TitleRead:
        return presenters.title(service.update(db, ctx, spec, title_id, payload))

    @router.delete("/{title_id}", status_code=status.HTTP_204_NO_CONTENT)
    def delete_title(title_id: uuid.UUID, ctx: CompanyMember, db: DbSession) -> Response:
        """Só sem liquidações. Com liquidações, use cancelar (cancela o restante)."""
        service.delete(db, ctx, spec, title_id)
        return Response(status_code=status.HTTP_204_NO_CONTENT)

    @router.post("/{title_id}/settle", response_model=SettlementResult)
    def settle_title(
        title_id: uuid.UUID, payload: SettlementCreate, ctx: CompanyMember, db: DbSession
    ) -> SettlementResult:
        """Registra o pagamento/recebimento (total ou parcial) e gera o lançamento."""
        view, transaction = service.settle(db, ctx, spec, title_id, payload)
        return SettlementResult(
            **presenters.title(view).model_dump(),
            transaction=presenters.transaction(transaction),
        )

    @router.post("/{title_id}/cancel", response_model=TitleRead)
    def cancel_title(title_id: uuid.UUID, ctx: CompanyMember, db: DbSession) -> TitleRead:
        return presenters.title(service.cancel(db, ctx, spec, title_id))

    return router


payables_router = _build(PAYABLE, "/payables", "contas a pagar")
receivables_router = _build(RECEIVABLE, "/receivables", "contas a receber")

router = APIRouter()
router.include_router(payables_router)
router.include_router(receivables_router)
