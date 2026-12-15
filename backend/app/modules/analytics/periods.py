"""Período de análise. Funções puras, sem banco.

Normalização mensal: quando o período cobre meses-calendário inteiros, o número de meses
é exato (jan-mar = 3). Caso contrário, usa-se a duração média do mês (365,25 / 12 dias).
Assim "R$ 3.000 de aluguel em jan-mar" vira exatamente R$ 1.000/mês, sem a distorção
de dividir por 90 dias e multiplicar por 30.
"""

import calendar
from collections.abc import Iterator
from dataclasses import dataclass
from datetime import date, timedelta
from decimal import Decimal

from app.core.exceptions import BusinessRuleError

AVERAGE_MONTH_DAYS = Decimal("30.4375")
DEFAULT_WINDOW_DAYS = 90
MAX_PERIOD_DAYS = 1096  # três anos


@dataclass(frozen=True)
class Period:
    start: date
    end: date

    @property
    def days(self) -> int:
        return (self.end - self.start).days + 1

    @property
    def is_whole_months(self) -> bool:
        return self.start.day == 1 and self.end == month_end(self.end)

    @property
    def months(self) -> Decimal:
        """Duração em meses, para converter totais do período em valores mensais."""
        if self.is_whole_months:
            return Decimal(
                (self.end.year - self.start.year) * 12 + self.end.month - self.start.month + 1
            )
        return Decimal(self.days) / AVERAGE_MONTH_DAYS

    def clip(self, start: date) -> "Period | None":
        """O mesmo período, começando no máximo em `start`. None se nada sobrar."""
        if start > self.end:
            return None
        return Period(max(self.start, start), self.end)


def month_start(day: date) -> date:
    return day.replace(day=1)


def month_end(day: date) -> date:
    return day.replace(day=calendar.monthrange(day.year, day.month)[1])


def months_between(period: Period) -> Iterator[Period]:
    """Fatias mensais do período (a primeira e a última podem ser parciais)."""
    cursor = period.start
    while cursor <= period.end:
        end = min(month_end(cursor), period.end)
        yield Period(cursor, end)
        cursor = end + timedelta(days=1)


def resolve(start: date | None, end: date | None, today: date) -> Period:
    """Período pedido pelo usuário. Padrão: os últimos 90 dias, até hoje."""
    end = end or today
    start = start or end - timedelta(days=DEFAULT_WINDOW_DAYS - 1)
    if end > today:
        raise BusinessRuleError("O período não pode terminar no futuro.")
    if start > end:
        raise BusinessRuleError("O início do período deve ser anterior ao fim.")
    period = Period(start, end)
    if period.days > MAX_PERIOD_DAYS:
        raise BusinessRuleError("O período pode ter no máximo três anos.")
    return period
