"""Exceções de domínio.

Serviços levantam estas exceções sem conhecer HTTP; `core/errors.py` as traduz para
respostas. Assim a regra de negócio fica testável fora da API.
"""


class DomainError(Exception):
    status_code: int = 400
    code: str = "domain_error"

    def __init__(self, message: str) -> None:
        super().__init__(message)
        self.message = message


class AuthenticationError(DomainError):
    """Identidade não comprovada (credenciais ou token inválidos)."""

    status_code = 401
    code = "not_authenticated"


class PermissionDeniedError(DomainError):
    """Identidade conhecida, mas sem permissão para a ação."""

    status_code = 403
    code = "permission_denied"


class NotFoundError(DomainError):
    """Recurso inexistente OU fora do alcance do usuário.

    Usado também quando o usuário não participa da empresa: responder 404 em vez de
    403 evita revelar a existência de dados de outras empresas.
    """

    status_code = 404
    code = "not_found"


class ConflictError(DomainError):
    status_code = 409
    code = "conflict"


class BusinessRuleError(DomainError):
    """Operação válida em formato, mas que viola uma regra de negócio."""

    status_code = 422
    code = "business_rule_violation"
