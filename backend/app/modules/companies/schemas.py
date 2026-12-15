import uuid
from datetime import datetime
from typing import Annotated
from zoneinfo import available_timezones

from pydantic import AfterValidator, BaseModel, ConfigDict, StringConstraints

from app.core.br_documents import validate_legal_document
from app.modules.companies.models import BusinessSegment, BusinessSize, MembershipRole
from app.modules.users.schemas import NormalizedEmail

_TIMEZONES = frozenset(available_timezones())


def _validate_timezone(value: str) -> str:
    if value not in _TIMEZONES:
        raise ValueError("Fuso horário inválido. Use o formato IANA, ex.: America/Fortaleza.")
    return value


CompanyName = Annotated[str, StringConstraints(strip_whitespace=True, min_length=2, max_length=150)]
LegalDocument = Annotated[str, AfterValidator(validate_legal_document)]
Timezone = Annotated[str, AfterValidator(_validate_timezone)]


class CompanyCreate(BaseModel):
    name: CompanyName
    legal_document: LegalDocument | None = None
    segment: BusinessSegment
    business_size: BusinessSize
    timezone: Timezone = "America/Sao_Paulo"


class CompanyUpdate(BaseModel):
    """Atualização parcial. Enviar `legal_document: null` remove o documento."""

    name: CompanyName | None = None
    legal_document: LegalDocument | None = None
    segment: BusinessSegment | None = None
    business_size: BusinessSize | None = None
    timezone: Timezone | None = None


class CompanyRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    name: str
    legal_document: str | None
    segment: BusinessSegment
    business_size: BusinessSize
    timezone: str
    created_at: datetime
    updated_at: datetime


class CompanyWithRole(CompanyRead):
    my_role: MembershipRole


class MemberCreate(BaseModel):
    email: NormalizedEmail
    role: MembershipRole


class MemberRoleUpdate(BaseModel):
    role: MembershipRole


class MemberRead(BaseModel):
    membership_id: uuid.UUID
    user_id: uuid.UUID
    email: str
    full_name: str
    role: MembershipRole
    joined_at: datetime
