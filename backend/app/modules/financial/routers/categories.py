import uuid

from fastapi import APIRouter, Response, status

from app.modules.authentication.dependencies import DbSession
from app.modules.companies.dependencies import CompanyAccess, CompanyMember
from app.modules.financial import repository
from app.modules.financial.models import EntryKind
from app.modules.financial.schemas import CategoryCreate, CategoryRead, CategoryUpdate
from app.modules.financial.services import categories as service

router = APIRouter(prefix="/categories", tags=["categorias"])


@router.get("", response_model=list[CategoryRead])
def list_categories(
    ctx: CompanyAccess, db: DbSession, kind: EntryKind | None = None, include_inactive: bool = False
) -> list[CategoryRead]:
    return [
        CategoryRead.model_validate(c)
        for c in repository.list_categories(db, ctx.company_id, kind, include_inactive)
    ]


@router.post("", response_model=CategoryRead, status_code=status.HTTP_201_CREATED)
def create_category(payload: CategoryCreate, ctx: CompanyMember, db: DbSession) -> CategoryRead:
    return CategoryRead.model_validate(service.create(db, ctx, payload))


@router.post("/defaults", response_model=list[CategoryRead])
def apply_default_categories(ctx: CompanyMember, db: DbSession) -> list[CategoryRead]:
    """Cria as categorias sugeridas para o segmento da empresa (as que ainda não existem).

    Devolve só as criadas. Pode ser chamado mais de uma vez com segurança.
    """
    return [CategoryRead.model_validate(c) for c in service.apply_defaults(db, ctx)]


@router.get("/{category_id}", response_model=CategoryRead)
def read_category(category_id: uuid.UUID, ctx: CompanyAccess, db: DbSession) -> CategoryRead:
    return CategoryRead.model_validate(service.get(db, ctx, category_id))


@router.patch("/{category_id}", response_model=CategoryRead)
def update_category(
    category_id: uuid.UUID, payload: CategoryUpdate, ctx: CompanyMember, db: DbSession
) -> CategoryRead:
    return CategoryRead.model_validate(service.update(db, ctx, category_id, payload))


@router.delete("/{category_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_category(category_id: uuid.UUID, ctx: CompanyMember, db: DbSession) -> Response:
    """Só categorias nunca usadas. Em uso? Arquive com `is_active: false`."""
    service.delete(db, ctx, category_id)
    return Response(status_code=status.HTTP_204_NO_CONTENT)
