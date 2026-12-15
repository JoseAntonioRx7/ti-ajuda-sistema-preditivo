"""Empresas e participação de usuários (multiempresa)."""

import uuid
from enum import StrEnum

from sqlalchemy import CheckConstraint, ForeignKey, String, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base, TimestampMixin, UUIDPrimaryKeyMixin, str_enum


class BusinessSegment(StrEnum):
    """Segmento de atuação. Lista controlada para permitir comparações e
    categorias padrão por segmento (Etapa 3)."""

    RETAIL = "retail"
    FOOD_SERVICE = "food_service"
    BEAUTY_AND_WELLNESS = "beauty_and_wellness"
    PROFESSIONAL_SERVICES = "professional_services"
    TECHNOLOGY = "technology"
    HEALTH = "health"
    EDUCATION = "education"
    CONSTRUCTION = "construction"
    TRANSPORTATION = "transportation"
    MANUFACTURING = "manufacturing"
    AGRIBUSINESS = "agribusiness"
    OTHER = "other"


class BusinessSize(StrEnum):
    """Porte/enquadramento declarado pela empresa."""

    MEI = "mei"
    MICRO = "micro"  # ME
    SMALL = "small"  # EPP
    OTHER = "other"


class MembershipRole(StrEnum):
    OWNER = "owner"
    ADMIN = "admin"
    MEMBER = "member"
    VIEWER = "viewer"

    @property
    def level(self) -> int:
        """Hierarquia: cada papel inclui as permissões dos papéis abaixo dele."""
        return _ROLE_LEVELS[self]

    def includes(self, required: "MembershipRole") -> bool:
        return self.level >= required.level


_ROLE_LEVELS = {
    MembershipRole.VIEWER: 1,
    MembershipRole.MEMBER: 2,
    MembershipRole.ADMIN: 3,
    MembershipRole.OWNER: 4,
}


class Company(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    __tablename__ = "companies"
    __table_args__ = (
        # CPF (11 dígitos) ou CNPJ (14 caracteres; alfanumérico desde jul/2026).
        # Os dígitos verificadores são validados no serviço (app/core/br_documents.py).
        CheckConstraint(
            "legal_document ~ '^([0-9]{11}|[0-9A-Z]{12}[0-9]{2})$'", name="legal_document_format"
        ),
    )

    name: Mapped[str] = mapped_column(String(150))
    legal_document: Mapped[str | None] = mapped_column(
        String(14), comment="CPF ou CNPJ sem pontuação (CNPJ pode ser alfanumérico). Opcional."
    )
    segment: Mapped[BusinessSegment] = mapped_column(str_enum(BusinessSegment, "segment"))
    business_size: Mapped[BusinessSize] = mapped_column(str_enum(BusinessSize, "business_size"))
    timezone: Mapped[str] = mapped_column(
        String(64), default="America/Sao_Paulo", server_default="America/Sao_Paulo"
    )


class CompanyMembership(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    """Vínculo usuário ↔ empresa. É a base da autorização por empresa."""

    __tablename__ = "company_memberships"
    __table_args__ = (UniqueConstraint("user_id", "company_id"),)

    # Sem índice próprio: o UNIQUE (user_id, company_id) já cobre buscas por user_id.
    user_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"))
    company_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("companies.id", ondelete="CASCADE"), index=True
    )
    role: Mapped[MembershipRole] = mapped_column(str_enum(MembershipRole, "role"))
