"""Validação de documentos brasileiros (CPF e CNPJ, inclusive alfanumérico).

Desde julho de 2026 a Receita Federal emite CNPJs alfanuméricos: as 12 primeiras
posições aceitam 0-9 e A-Z; os 2 dígitos verificadores continuam numéricos. O cálculo
segue o módulo 11, com o valor de cada caractere = código ASCII - 48
(0-9 mantêm o valor; A=17 ... Z=42). CNPJs numéricos continuam válidos e convivem com
o novo formato por tempo indeterminado.

Formato de armazenamento: 11 (CPF) ou 14 (CNPJ) caracteres, sem pontuação, maiúsculos.
"""

import re

_PUNCTUATION = re.compile(r"[.\-/\s]")
_CPF_SHAPE = re.compile(r"^[0-9]{11}$")
_CNPJ_SHAPE = re.compile(r"^[0-9A-Z]{12}[0-9]{2}$")

_CNPJ_WEIGHTS_FIRST = (5, 4, 3, 2, 9, 8, 7, 6, 5, 4, 3, 2)
_CNPJ_WEIGHTS_SECOND = (6, 5, 4, 3, 2, 9, 8, 7, 6, 5, 4, 3, 2)


def normalize_document(value: str) -> str:
    return _PUNCTUATION.sub("", value).upper()


def _mod11_digit(values: list[int], weights: tuple[int, ...] | range) -> int:
    remainder = sum(v * w for v, w in zip(values, weights, strict=True)) % 11
    return 0 if remainder < 2 else 11 - remainder


def is_valid_cpf(value: str) -> bool:
    if not _CPF_SHAPE.match(value) or len(set(value)) == 1:
        return False
    digits = [int(c) for c in value]
    first = _mod11_digit(digits[:9], range(10, 1, -1))
    second = _mod11_digit(digits[:10], range(11, 1, -1))
    return digits[9] == first and digits[10] == second


def is_valid_cnpj(value: str) -> bool:
    if not _CNPJ_SHAPE.match(value) or len(set(value)) == 1:
        return False
    values = [ord(c) - 48 for c in value]
    first = _mod11_digit(values[:12], _CNPJ_WEIGHTS_FIRST)
    second = _mod11_digit(values[:13], _CNPJ_WEIGHTS_SECOND)
    return values[12] == first and values[13] == second


def validate_legal_document(raw: str) -> str:
    """Normaliza e valida CPF ou CNPJ. Retorna o valor normalizado ou levanta ValueError."""
    value = normalize_document(raw)
    if len(value) == 11 and is_valid_cpf(value):
        return value
    if len(value) == 14 and is_valid_cnpj(value):
        return value
    raise ValueError("CPF ou CNPJ inválido.")
