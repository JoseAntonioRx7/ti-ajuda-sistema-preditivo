"""Endpoints de empresas."""

from typing import Annotated

from fastapi import APIRouter, Depends, status
from sqlalchemy.orm import Session

from app.core.database import get_db
from app.modules.authentication.dependencies import CurrentUser
from app.modules.companies import service
from app.modules.companies.dependencies import AdminOrOwner, AnyMember
from app.modules.companies.schemas import CompanyCreate, CompanyRead, CompanyUpdate

router = APIRouter(prefix="/companies", tags=["companies"])

DbSession = Annotated[Session, Depends(get_db)]


@router.post("", status_code=status.HTTP_201_CREATED)
def create_company(data: CompanyCreate, user: CurrentUser, db: DbSession) -> CompanyRead:
    return service.create_company(db, user, data)


@router.get("")
def list_companies(user: CurrentUser, db: DbSession) -> list[CompanyRead]:
    """Empresas das quais o usuário participa, com o papel dele em cada uma."""
    return service.list_user_companies(db, user)


@router.get("/{company_id}")
def read_company(context: AnyMember) -> CompanyRead:
    return service.get_company(context)


@router.patch("/{company_id}")
def update_company(data: CompanyUpdate, context: AdminOrOwner, db: DbSession) -> CompanyRead:
    return service.update_company(db, context, data)
