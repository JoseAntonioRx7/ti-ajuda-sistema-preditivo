"""Contratos de entrada e saída de empresas."""

import uuid
from datetime import datetime
from functools import lru_cache
from typing import Annotated
from zoneinfo import available_timezones

from pydantic import BaseModel, ConfigDict, StringConstraints, field_validator

from app.core.br_documents import normalize_legal_document
from app.modules.companies.models import BusinessSegment, BusinessSize, MembershipRole

CompanyName = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=150)]


@lru_cache
def _timezones() -> frozenset[str]:
    return frozenset(available_timezones())


def _validate_legal_document(value: str | None) -> str | None:
    if value is None or not value.strip():
        return None
    return normalize_legal_document(value)


def _validate_timezone(value: str) -> str:
    if value not in _timezones():
        raise ValueError("Fuso horário desconhecido. Use o formato IANA, ex.: America/Sao_Paulo.")
    return value


class CompanyCreate(BaseModel):
    name: CompanyName
    legal_document: str | None = None
    segment: BusinessSegment
    business_size: BusinessSize
    timezone: str = "America/Sao_Paulo"

    _legal_document = field_validator("legal_document")(_validate_legal_document)
    _timezone = field_validator("timezone")(_validate_timezone)


class CompanyUpdate(BaseModel):
    """Atualização parcial: só os campos enviados são alterados.

    `legal_document: null` remove o documento; os demais campos não aceitam null.
    """

    name: CompanyName | None = None
    legal_document: str | None = None
    segment: BusinessSegment | None = None
    business_size: BusinessSize | None = None
    timezone: str | None = None

    _legal_document = field_validator("legal_document")(_validate_legal_document)

    @field_validator("timezone")
    @classmethod
    def _timezone(cls, value: str | None) -> str | None:
        return None if value is None else _validate_timezone(value)

    @field_validator("name", "segment", "business_size", "timezone", mode="before")
    @classmethod
    def _not_null(cls, value: object) -> object:
        if value is None:
            raise ValueError("Este campo não pode ser nulo.")
        return value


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
    role: MembershipRole
