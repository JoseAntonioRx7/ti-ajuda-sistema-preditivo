"""Formatação de valores para as mensagens em português (alertas e sugestões)."""

from datetime import date
from decimal import ROUND_HALF_UP, Decimal

_CENTS = Decimal("0.01")


def brl(value: Decimal) -> str:
    """R$ 1.234,56 (negativos com sinal: -R$ 10,00)."""
    cents = value.quantize(_CENTS, ROUND_HALF_UP)
    text = f"{abs(cents):,.2f}".replace(",", "_").replace(".", ",").replace("_", ".")
    return ("-R$ " if cents < 0 else "R$ ") + text


def day(value: date) -> str:
    return value.strftime("%d/%m/%Y")


def pct(ratio: Decimal) -> str:
    """0.1234 -> 12,3%."""
    return f"{(ratio * 100).quantize(Decimal('0.1'), ROUND_HALF_UP)}%".replace(".", ",")


def plural(count: int, one: str, many: str) -> str:
    return one if count == 1 else many
