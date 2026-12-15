"""Validação de documentos brasileiros (CPF e CNPJ).

CNPJ alfanumérico: a partir de julho de 2026 a Receita Federal emite CNPJs cujas 12
primeiras posições podem conter letras maiúsculas (IN RFB nº 2.229/2024). Os dois
dígitos verificadores continuam numéricos e são calculados pelo mesmo módulo 11;
a única mudança é que cada caractere vale (código ASCII menos 48). Para dígitos, isso
dá o próprio valor; 'A' vale 17, 'Z' vale 42. CNPJs numéricos antigos continuam válidos.
"""

import re

_PUNCTUATION = re.compile(r"[.\-/\s]")
_CPF = re.compile(r"^[0-9]{11}$")
_CNPJ = re.compile(r"^[0-9A-Z]{12}[0-9]{2}$")

_CNPJ_FIRST_WEIGHTS = (5, 4, 3, 2, 9, 8, 7, 6, 5, 4, 3, 2)
_CNPJ_SECOND_WEIGHTS = (6, *_CNPJ_FIRST_WEIGHTS)


def _mod11_digit(values: list[int], weights: tuple[int, ...]) -> int:
    remainder = sum(v * w for v, w in zip(values, weights, strict=True)) % 11
    return 0 if remainder < 2 else 11 - remainder


def is_valid_cpf(cpf: str) -> bool:
    if not _CPF.match(cpf) or len(set(cpf)) == 1:
        return False
    digits = [int(c) for c in cpf]
    first = _mod11_digit(digits[:9], tuple(range(10, 1, -1)))
    second = _mod11_digit(digits[:10], tuple(range(11, 1, -1)))
    return digits[9] == first and digits[10] == second


def is_valid_cnpj(cnpj: str) -> bool:
    if not _CNPJ.match(cnpj) or len(set(cnpj)) == 1:
        return False
    values = [ord(c) - 48 for c in cnpj]
    first = _mod11_digit(values[:12], _CNPJ_FIRST_WEIGHTS)
    second = _mod11_digit(values[:13], _CNPJ_SECOND_WEIGHTS)
    return values[12] == first and values[13] == second


def normalize_legal_document(raw: str) -> str:
    """Remove pontuação, padroniza maiúsculas e valida como CPF (11) ou CNPJ (14).

    Levanta `ValueError` com mensagem para o usuário se o documento for inválido.
    """
    value = _PUNCTUATION.sub("", raw).upper()
    if len(value) == 11:
        if is_valid_cpf(value):
            return value
        raise ValueError("CPF inválido.")
    if len(value) == 14:
        if is_valid_cnpj(value):
            return value
        raise ValueError("CNPJ inválido.")
    raise ValueError("Informe um CPF (11 dígitos) ou CNPJ (14 caracteres).")
