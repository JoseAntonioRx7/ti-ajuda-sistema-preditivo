"""Catálogo dos indicadores: nome, unidade, fórmula e limitações.

Cada número que a TIajuda mostra sai acompanhado de como foi calculado e do que ele NÃO
diz. Isso é parte do produto: sugestão sem explicação não gera confiança, e "resultado
de caixa" confundido com lucro leva a decisões erradas.
"""

from dataclasses import dataclass
from enum import StrEnum


class Unit(StrEnum):
    BRL = "brl"  # reais, duas casas
    RATIO = "ratio"  # fração: 0.1500 = 15%
    DAYS = "days"


class Code(StrEnum):
    # Período
    OPERATING_INCOME = "operating_income"
    OPERATING_EXPENSES = "operating_expenses"
    FIXED_EXPENSES = "fixed_expenses"
    VARIABLE_EXPENSES = "variable_expenses"
    UNCLASSIFIED_EXPENSES = "unclassified_expenses"
    OPERATING_RESULT = "operating_result"
    OPERATING_MARGIN = "operating_margin"
    CONTRIBUTION_MARGIN = "contribution_margin_ratio"
    BREAK_EVEN = "break_even_revenue"
    BREAK_EVEN_WITH_DEBT = "break_even_revenue_with_debt"
    INVESTING_NET = "investing_net"
    FINANCING_NET = "financing_net"
    OWNER_NET = "owner_net"
    NET_CASH_FLOW = "net_cash_flow"
    DEBT_SERVICE = "debt_service_ratio"
    RECEIVABLES_DELAY = "receivables_average_delay_days"
    PAYABLES_DELAY = "payables_average_delay_days"
    DEFAULT_RATE = "receivables_default_rate"
    CLOSING_BALANCE = "closing_balance"
    # Posição de hoje
    CASH_BALANCE = "cash_balance"
    DAYS_OF_CASH = "days_of_cash"
    RECEIVABLES_OPEN = "receivables_open"
    RECEIVABLES_OVERDUE = "receivables_overdue"
    PAYABLES_OPEN = "payables_open"
    PAYABLES_OVERDUE = "payables_overdue"
    DEBT_OUTSTANDING = "debt_outstanding"


@dataclass(frozen=True)
class Spec:
    label: str
    unit: Unit
    formula: str
    limitation: str | None = None


_CASH_REGIME = "Regime de caixa: vendas e compras a prazo só entram quando o dinheiro entra ou sai."
_NOT_PROFIT = (
    "Não é lucro contábil: não considera competência, estoque, depreciação nem valores "
    "a receber ou a pagar."
)

CATALOG: dict[Code, Spec] = {
    Code.OPERATING_INCOME: Spec(
        "Entradas operacionais",
        Unit.BRL,
        "Soma das entradas em categorias operacionais. Não inclui transferências entre "
        "contas, empréstimos, aportes dos sócios nem venda de equipamentos.",
        _CASH_REGIME,
    ),
    Code.OPERATING_EXPENSES: Spec(
        "Saídas operacionais",
        Unit.BRL,
        "Soma das saídas em categorias operacionais. Não inclui transferências, parcelas "
        "de dívidas, retiradas dos sócios nem compra de equipamentos.",
        _CASH_REGIME,
    ),
    Code.FIXED_EXPENSES: Spec(
        "Custos fixos",
        Unit.BRL,
        "Saídas operacionais em categorias marcadas como custo fixo.",
        "A classificação fixo/variável é da própria empresa e pode ser revista.",
    ),
    Code.VARIABLE_EXPENSES: Spec(
        "Custos variáveis",
        Unit.BRL,
        "Saídas operacionais em categorias marcadas como custo variável.",
        "A classificação fixo/variável é da própria empresa e pode ser revista.",
    ),
    Code.UNCLASSIFIED_EXPENSES: Spec(
        "Saídas sem classificação fixo/variável",
        Unit.BRL,
        "Saídas operacionais sem categoria ou em categoria sem marcação de fixo/variável.",
        "Quanto maior, menos confiáveis a margem de contribuição e o ponto de equilíbrio.",
    ),
    Code.OPERATING_RESULT: Spec(
        "Resultado operacional de caixa",
        Unit.BRL,
        "Entradas operacionais - saídas operacionais.",
        _NOT_PROFIT,
    ),
    Code.OPERATING_MARGIN: Spec(
        "Margem operacional de caixa",
        Unit.RATIO,
        "Resultado operacional de caixa ÷ entradas operacionais.",
        _NOT_PROFIT,
    ),
    Code.CONTRIBUTION_MARGIN: Spec(
        "Margem de contribuição",
        Unit.RATIO,
        "(Entradas operacionais - custos variáveis) ÷ entradas operacionais. Quanto de "
        "cada real vendido sobra para pagar os custos fixos.",
        "Supõe que os custos variáveis acompanham as vendas na mesma proporção.",
    ),
    Code.BREAK_EVEN: Spec(
        "Ponto de equilíbrio (mensal)",
        Unit.BRL,
        "Custos fixos por mês ÷ margem de contribuição. Quanto é preciso vender por mês "
        "para cobrir os custos da operação.",
        "Não inclui parcelas de dívidas (veja o ponto de equilíbrio com dívidas) nem "
        "retiradas dos sócios além do pró-labore.",
    ),
    Code.BREAK_EVEN_WITH_DEBT: Spec(
        "Ponto de equilíbrio com dívidas (mensal)",
        Unit.BRL,
        "(Custos fixos + pagamentos de dívidas) por mês ÷ margem de contribuição.",
        "Usa os pagamentos de dívida do período; parcelas que mudam de valor ou "
        "terminam em breve alteram este número.",
    ),
    Code.INVESTING_NET: Spec(
        "Investimentos (saldo)",
        Unit.BRL,
        "Venda de equipamentos - compra de equipamentos.",
    ),
    Code.FINANCING_NET: Spec(
        "Dívidas (saldo)",
        Unit.BRL,
        "Empréstimos recebidos - pagamentos de dívidas (inclui parcelas cadastradas).",
        "Parcelas misturam amortização e juros; o sistema não separa as duas partes.",
    ),
    Code.OWNER_NET: Spec(
        "Sócios (saldo)",
        Unit.BRL,
        "Aportes dos sócios - retiradas dos sócios. Pró-labore é custo operacional e não "
        "entra aqui.",
    ),
    Code.NET_CASH_FLOW: Spec(
        "Variação do caixa",
        Unit.BRL,
        "Todas as entradas - todas as saídas do período, exceto transferências entre "
        "contas da empresa.",
    ),
    Code.DEBT_SERVICE: Spec(
        "Comprometimento com dívidas",
        Unit.RATIO,
        "Pagamentos de dívidas ÷ entradas operacionais. Fatia do que entra que vai para credores.",
        "Dívidas pagas fora do sistema ou lançadas em categorias operacionais não entram.",
    ),
    Code.RECEIVABLES_DELAY: Spec(
        "Atraso médio de recebimento",
        Unit.DAYS,
        "Média, ponderada pelo valor, dos dias entre o vencimento e o recebimento das "
        "contas a receber liquidadas no período. Negativo = recebido antes do vencimento.",
        "Só considera contas a receber cadastradas; vendas lançadas direto não entram.",
    ),
    Code.PAYABLES_DELAY: Spec(
        "Atraso médio de pagamento",
        Unit.DAYS,
        "Média, ponderada pelo valor, dos dias entre o vencimento e o pagamento das "
        "contas a pagar liquidadas no período. Negativo = pago antes do vencimento.",
        "Só considera contas a pagar cadastradas.",
    ),
    Code.DEFAULT_RATE: Spec(
        "Inadimplência",
        Unit.RATIO,
        "Valor não recebido até o fim do período ÷ valor das contas a receber que "
        "venceram nele (antes do último dia).",
        "Contas canceladas ficam de fora: o sistema não sabe se foram perda ou engano.",
    ),
    Code.CLOSING_BALANCE: Spec(
        "Saldo no fim do período",
        Unit.BRL,
        "Saldos iniciais das contas + entradas - saídas até o último dia do período.",
    ),
    Code.CASH_BALANCE: Spec(
        "Saldo disponível hoje",
        Unit.BRL,
        "Soma do saldo de todas as contas de caixa, banco e carteiras digitais.",
        "Só reflete o que foi lançado; lançamentos atrasados deixam o saldo desatualizado.",
    ),
    Code.DAYS_OF_CASH: Spec(
        "Dias de caixa",
        Unit.DAYS,
        "Saldo de hoje ÷ média diária de saídas operacionais e pagamentos de dívidas no "
        "período. Por quantos dias o dinheiro atual cobre as saídas, se nada entrar.",
        "Não considera vendas futuras nem contas já agendadas (projeção na Etapa 5).",
    ),
    Code.RECEIVABLES_OPEN: Spec(
        "A receber em aberto",
        Unit.BRL,
        "Valor que falta receber das contas a receber em aberto.",
        "É expectativa, não dinheiro em caixa.",
    ),
    Code.RECEIVABLES_OVERDUE: Spec(
        "A receber vencido",
        Unit.BRL,
        "Parte do valor a receber cujo vencimento já passou.",
    ),
    Code.PAYABLES_OPEN: Spec(
        "A pagar em aberto",
        Unit.BRL,
        "Valor que falta pagar das contas a pagar em aberto (inclui parcelas de dívidas).",
    ),
    Code.PAYABLES_OVERDUE: Spec(
        "A pagar vencido",
        Unit.BRL,
        "Parte do valor a pagar cujo vencimento já passou.",
        "Se já foi pago e não registrado, o saldo e este valor estão errados.",
    ),
    Code.DEBT_OUTSTANDING: Spec(
        "Saldo devedor conhecido",
        Unit.BRL,
        "Soma do que falta pagar nas dívidas ativas: parcelas em aberto ou saldo "
        "informado pelo usuário.",
        "Dívidas sem parcelas e sem saldo informado não entram (o sistema não inventa).",
    ),
}

PERIOD_CODES: tuple[Code, ...] = (
    Code.OPERATING_INCOME,
    Code.OPERATING_EXPENSES,
    Code.FIXED_EXPENSES,
    Code.VARIABLE_EXPENSES,
    Code.UNCLASSIFIED_EXPENSES,
    Code.OPERATING_RESULT,
    Code.OPERATING_MARGIN,
    Code.CONTRIBUTION_MARGIN,
    Code.BREAK_EVEN,
    Code.BREAK_EVEN_WITH_DEBT,
    Code.INVESTING_NET,
    Code.FINANCING_NET,
    Code.OWNER_NET,
    Code.NET_CASH_FLOW,
    Code.DEBT_SERVICE,
    Code.RECEIVABLES_DELAY,
    Code.PAYABLES_DELAY,
    Code.DEFAULT_RATE,
    Code.CLOSING_BALANCE,
)
POSITION_CODES: tuple[Code, ...] = (
    Code.CASH_BALANCE,
    Code.DAYS_OF_CASH,
    Code.RECEIVABLES_OPEN,
    Code.RECEIVABLES_OVERDUE,
    Code.PAYABLES_OPEN,
    Code.PAYABLES_OVERDUE,
    Code.DEBT_OUTSTANDING,
)
assert set(PERIOD_CODES) | set(POSITION_CODES) == set(CATALOG) == set(Code)

# Indicadores calculados a partir dos lançamentos do período.
FLOW_CODES: frozenset[Code] = frozenset(PERIOD_CODES) - {
    Code.RECEIVABLES_DELAY,
    Code.PAYABLES_DELAY,
    Code.DEFAULT_RATE,
    Code.CLOSING_BALANCE,
}
