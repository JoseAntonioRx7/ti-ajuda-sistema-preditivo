"""Matriz de papéis dentro de uma empresa.

| Ação                                  | viewer | member | admin | owner |
|---------------------------------------|:------:|:------:|:-----:|:-----:|
| Ver empresa, membros e (futuro) dados |   ✓    |   ✓    |   ✓   |   ✓   |
| Registrar movimentações (Etapa 3)     |        |   ✓    |   ✓   |   ✓   |
| Editar dados da empresa               |        |        |   ✓   |   ✓   |
| Adicionar/remover member e viewer     |        |        |   ✓   |   ✓   |
| Gerenciar admins e owners             |        |        |       |   ✓   |

Regras adicionais: a empresa nunca fica sem owner; qualquer membro pode sair da
empresa, exceto o último owner.
"""

from app.modules.companies.models import MembershipRole

ROLE_RANK: dict[MembershipRole, int] = {
    MembershipRole.VIEWER: 1,
    MembershipRole.MEMBER: 2,
    MembershipRole.ADMIN: 3,
    MembershipRole.OWNER: 4,
}


def has_at_least(role: MembershipRole, minimum: MembershipRole) -> bool:
    return ROLE_RANK[role] >= ROLE_RANK[minimum]


def can_manage(actor: MembershipRole, target: MembershipRole) -> bool:
    """O ator pode alterar ou remover um membro com o papel `target`?"""
    if actor is MembershipRole.OWNER:
        return True
    return actor is MembershipRole.ADMIN and ROLE_RANK[target] < ROLE_RANK[MembershipRole.ADMIN]


def can_assign(actor: MembershipRole, role: MembershipRole) -> bool:
    """O ator pode conceder o papel `role`? (admin não cria outros admins nem owners)"""
    return can_manage(actor, role)
