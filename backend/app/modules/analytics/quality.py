"""Portão de qualidade dos dados. Funções puras.

Antes de mostrar um número, a TIajuda verifica se os dados permitem calculá-lo. Cada
problema encontrado diz quais indicadores ele BLOQUEIA (não são calculados: um número
errado é pior que nenhum) e quais ele apenas ENFRAQUECE (calculados, com ressalva).

Os limites abaixo são escolhas de produto, não verdades estatísticas. Estão em
constantes para serem revistos com o uso interno.
"""

from dataclasses import dataclass, field
from datetime import date
from decimal import Decimal
from enum import StrEnum

from app.modules.analytics.catalog import FLOW_CODES, PERIOD_CODES, Code
from app.modules.analytics.facts import PeriodFacts, PositionFacts
from app.modules.analytics.periods import months_between
from app.modules.analytics.text import plural

# Abaixo disso, converter para "por mês" multiplica contas mensais (um aluguel pago em
# 10 dias de registro viraria três aluguéis por mês).
MIN_HISTORY_DAYS = 30
# Sem lançamento há mais tempo que isso, o saldo provavelmente está desatualizado.
STALE_AFTER_DAYS = 15
# Mês com pelo menos esses dias dentro do período e nenhum lançamento é suspeito.
EMPTY_MONTH_MIN_DAYS = 15
# Acima dessa fatia de saídas sem fixo/variável, a margem de contribuição não é calculada.
MAX_UNCLASSIFIED_SHARE = Decimal("0.20")


class Severity(StrEnum):
    BLOCKING = "blocking"
    WARNING = "warning"
    INFO = "info"


@dataclass(frozen=True)
class Issue:
    code: str
    message: str
    blocks: frozenset[Code] = frozenset()
    warns: frozenset[Code] = frozenset()
    details: dict[str, str] = field(default_factory=dict)
    # Para problemas que não afetam indicadores do catálogo (ex.: a projeção de caixa).
    level: Severity | None = None

    @property
    def severity(self) -> Severity:
        if self.level is not None:
            return self.level
        if self.blocks:
            return Severity.BLOCKING
        return Severity.WARNING if self.warns else Severity.INFO


def _br(day: date | None) -> str:
    return day.strftime("%d/%m/%Y") if day is not None else "—"


def _percent(ratio: Decimal) -> str:
    return f"{(ratio * 100).quantize(Decimal('1'))}%"


def check(period: PeriodFacts, position: PositionFacts) -> list[Issue]:
    if not position.has_accounts:
        return [
            Issue(
                "no_cash_accounts",
                "Nenhuma conta de caixa cadastrada. Cadastre onde o dinheiro da empresa "
                "está (caixa, banco, carteira digital) com o saldo inicial.",
                blocks=frozenset(PERIOD_CODES) | {Code.CASH_BALANCE, Code.DAYS_OF_CASH},
            )
        ]

    issues: list[Issue] = []
    effective = period.effective
    if effective is None:
        issues.append(
            Issue(
                "period_without_data",
                f"O período termina antes do início dos registros ({_br(period.tracking_start)}).",
                blocks=frozenset(PERIOD_CODES) | {Code.DAYS_OF_CASH},
            )
        )
    else:
        if effective.start > period.requested.start:
            issues.append(
                Issue(
                    "period_before_tracking",
                    f"Os registros começam em {_br(effective.start)}; o período foi "
                    "analisado a partir dessa data.",
                    details={"effective_start": effective.start.isoformat()},
                )
            )
        if effective.days < MIN_HISTORY_DAYS:
            issues.append(
                Issue(
                    "short_history",
                    f"Há só {effective.days} {plural(effective.days, 'dia', 'dias')} de "
                    f"registros; os valores mensais precisam de {MIN_HISTORY_DAYS}. Faltam "
                    f"{MIN_HISTORY_DAYS - effective.days}.",
                    blocks=frozenset(
                        {Code.BREAK_EVEN, Code.BREAK_EVEN_WITH_DEBT, Code.DAYS_OF_CASH}
                    ),
                    warns=frozenset(
                        {Code.OPERATING_MARGIN, Code.CONTRIBUTION_MARGIN, Code.DEBT_SERVICE}
                    ),
                )
            )
        empty = [
            month.start.strftime("%m/%Y")
            for month in months_between(effective)
            if month.days >= EMPTY_MONTH_MIN_DAYS
            and month.start.replace(day=1) not in period.months_with_entries
        ]
        if empty:
            issues.append(
                Issue(
                    "months_without_entries",
                    f"Sem lançamentos em {', '.join(empty)}. Se houve movimento e não foi "
                    "lançado, os indicadores do período estão distorcidos.",
                    warns=FLOW_CODES | {Code.DAYS_OF_CASH},
                    details={"months": ", ".join(empty)},
                )
            )

    flows = period.flows
    if flows.unclassified_expenses > 0 and flows.operating_expenses > 0:
        share = flows.unclassified_expenses / flows.operating_expenses
        affected = frozenset({Code.CONTRIBUTION_MARGIN, Code.BREAK_EVEN, Code.BREAK_EVEN_WITH_DEBT})
        too_much = share > MAX_UNCLASSIFIED_SHARE
        issues.append(
            Issue(
                "unclassified_expenses",
                f"{_percent(share)} das saídas operacionais estão sem classificação "
                "fixo/variável (categoria sem marcação ou lançamento sem categoria). "
                + (
                    f"Acima de {_percent(MAX_UNCLASSIFIED_SHARE)}, a margem de "
                    "contribuição e o ponto de equilíbrio não são calculados."
                    if too_much
                    else "Classifique as categorias para melhorar a precisão."
                ),
                blocks=affected if too_much else frozenset(),
                warns=frozenset() if too_much else affected,
                details={"share": str(share.quantize(Decimal("0.0001")))},
            )
        )

    for name in position.negative_cash_accounts:
        issues.append(
            Issue(
                "negative_physical_cash",
                f"O saldo da conta '{name}' ficou negativo em algum dia, e dinheiro físico "
                "não fica negativo. Provável lançamento de entrada faltando ou saldo "
                "inicial errado.",
                warns=frozenset({Code.CASH_BALANCE, Code.CLOSING_BALANCE, Code.DAYS_OF_CASH}),
                details={"account": name},
            )
        )

    last = position.last_entry_on
    if last is None or (position.today - last).days > STALE_AFTER_DAYS:
        issues.append(
            Issue(
                "stale_entries",
                "Nenhum lançamento registrado ainda; o saldo é apenas o saldo inicial."
                if last is None
                else f"O último lançamento é de {_br(last)} "
                f"({(position.today - last).days} dias atrás). O saldo pode estar "
                "desatualizado.",
                warns=frozenset({Code.CASH_BALANCE, Code.DAYS_OF_CASH}),
            )
        )

    if position.debts.unknown_count:
        issues.append(
            Issue(
                "debt_balance_unknown",
                f"{position.debts.unknown_count} "
                f"{plural(position.debts.unknown_count, 'dívida ativa', 'dívidas ativas')} sem "
                "parcelas nem saldo informado "
                f"{plural(position.debts.unknown_count, 'ficou', 'ficaram')} fora do saldo "
                "devedor. Informe o saldo atual.",
                warns=frozenset({Code.DEBT_OUTSTANDING}),
            )
        )
    return issues
