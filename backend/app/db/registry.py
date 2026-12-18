"""Importa todos os models para registrá-los em `Base.metadata`.

Usado pelo Alembic e pelos testes. Ao criar um model novo, adicione o import aqui.
"""

from app.db.base import Base
from app.modules.advisor import models as advisor_models
from app.modules.analytics import models as analytics_models
from app.modules.audit import models as audit_models
from app.modules.authentication import models as authentication_models
from app.modules.companies import models as companies_models
from app.modules.financial import models as financial_models
from app.modules.users import models as users_models

__all__ = [
    "Base",
    "advisor_models",
    "analytics_models",
    "audit_models",
    "authentication_models",
    "companies_models",
    "financial_models",
    "users_models",
]
