"""Categorias sugeridas por segmento.

Objetivo: reduzir o atrito do primeiro uso e, principalmente, padronizar a
classificação. Indicadores e previsões (Etapas 4 e 5) dependem de dados bem
categorizados, e o `cost_behavior` (fixo/variável) é o que permite calcular o ponto
de equilíbrio.

A classificação fixo/variável é um PONTO DE PARTIDA genérico. Cada empresa pode
alterá-la, porque a mesma despesa varia de negócio para negócio.
"""

from dataclasses import dataclass

from app.modules.companies.models import BusinessSegment
from app.modules.financial.models import CashFlowActivity, CostBehavior, EntryKind


@dataclass(frozen=True)
class CategoryTemplate:
    name: str
    kind: EntryKind
    cost_behavior: CostBehavior | None = None
    activity: CashFlowActivity = CashFlowActivity.OPERATING


_FINANCING = CashFlowActivity.FINANCING
_INVESTING = CashFlowActivity.INVESTING
_OWNER = CashFlowActivity.OWNER


def _income(name: str) -> CategoryTemplate:
    return CategoryTemplate(name, EntryKind.INCOME)


def _fixed(name: str) -> CategoryTemplate:
    return CategoryTemplate(name, EntryKind.EXPENSE, CostBehavior.FIXED)


def _variable(name: str) -> CategoryTemplate:
    return CategoryTemplate(name, EntryKind.EXPENSE, CostBehavior.VARIABLE)


BASE: tuple[CategoryTemplate, ...] = (
    _income("Vendas de produtos"),
    _income("Prestação de serviços"),
    _income("Outras receitas"),
    _fixed("Aluguel"),
    _fixed("Energia elétrica"),
    _fixed("Água"),
    _fixed("Internet e telefone"),
    _fixed("Salários e encargos"),
    _fixed("Pró-labore"),
    _fixed("Contador e serviços profissionais"),
    _fixed("Sistemas e assinaturas"),
    _fixed("Manutenção"),
    _fixed("Marketing e divulgação"),
    _variable("Impostos sobre vendas (DAS/Simples)"),
    _variable("Taxas de cartão e maquininha"),
    _variable("Tarifas bancárias"),
    _variable("Fretes e entregas"),
    _variable("Combustível e transporte"),
    _variable("Juros e multas"),
    CategoryTemplate("Outras despesas", EntryKind.EXPENSE),
    # Fora da operação: não entram em faturamento, margem nem ponto de equilíbrio.
    CategoryTemplate("Empréstimos recebidos", EntryKind.INCOME, None, _FINANCING),
    CategoryTemplate("Pagamento de empréstimos", EntryKind.EXPENSE, None, _FINANCING),
    CategoryTemplate("Aportes dos sócios", EntryKind.INCOME, None, _OWNER),
    # Pró-labore (remuneração pelo trabalho) é operacional; retirada é distribuição.
    CategoryTemplate("Retiradas dos sócios", EntryKind.EXPENSE, None, _OWNER),
    CategoryTemplate("Venda de equipamentos", EntryKind.INCOME, None, _INVESTING),
    CategoryTemplate("Compra de equipamentos", EntryKind.EXPENSE, None, _INVESTING),
)

BY_SEGMENT: dict[BusinessSegment, tuple[CategoryTemplate, ...]] = {
    BusinessSegment.RETAIL: (_variable("Mercadorias para revenda"), _variable("Embalagens")),
    BusinessSegment.FOOD_SERVICE: (
        _variable("Insumos e ingredientes"),
        _variable("Embalagens"),
        _variable("Taxas de aplicativos de entrega"),
        _fixed("Gás"),
    ),
    BusinessSegment.BEAUTY_AND_WELLNESS: (
        _variable("Produtos e materiais de atendimento"),
        _variable("Comissões de profissionais"),
    ),
    BusinessSegment.PROFESSIONAL_SERVICES: (_variable("Comissões"),),
    BusinessSegment.TECHNOLOGY: (
        _fixed("Infraestrutura e nuvem"),
        _variable("Comissões"),
    ),
    BusinessSegment.HEALTH: (_variable("Materiais e insumos"),),
    BusinessSegment.EDUCATION: (_variable("Materiais didáticos"),),
    BusinessSegment.CONSTRUCTION: (
        _variable("Materiais de construção"),
        _variable("Mão de obra terceirizada"),
    ),
    BusinessSegment.TRANSPORTATION: (
        _fixed("Seguro de veículos"),
        _variable("Pedágios"),
    ),
    BusinessSegment.MANUFACTURING: (
        _variable("Matéria-prima"),
        _variable("Embalagens"),
    ),
    BusinessSegment.AGRIBUSINESS: (
        _variable("Insumos agrícolas"),
        _variable("Ração e cuidados com animais"),
    ),
    BusinessSegment.OTHER: (),
}


def templates_for(segment: BusinessSegment) -> tuple[CategoryTemplate, ...]:
    return BASE + BY_SEGMENT.get(segment, ())
