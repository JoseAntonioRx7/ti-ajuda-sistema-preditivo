"""CPF e CNPJ (numérico e alfanumérico). Números abaixo são gerados para teste e
não pertencem a pessoas ou empresas reais conhecidas."""

import pytest

from app.core.br_documents import is_valid_cnpj, is_valid_cpf, validate_legal_document


def test_alphanumeric_cnpj_reference_example() -> None:
    # Exemplo de referência do cálculo publicado para o formato alfanumérico.
    assert is_valid_cnpj("12ABC34501DE35")
    assert not is_valid_cnpj("12ABC34501DE36")


def test_numeric_cnpj_still_valid() -> None:
    assert is_valid_cnpj("11222333000181")
    assert not is_valid_cnpj("11222333000182")


def test_cpf_check_digits() -> None:
    assert is_valid_cpf("52998224725")
    assert not is_valid_cpf("52998224724")


@pytest.mark.parametrize("value", ["00000000000", "11111111111", "00000000000000"])
def test_repeated_characters_are_rejected(value: str) -> None:
    assert not (is_valid_cpf(value) or is_valid_cnpj(value))


@pytest.mark.parametrize(
    ("raw", "expected"),
    [
        ("529.982.247-25", "52998224725"),
        ("11.222.333/0001-81", "11222333000181"),
        ("12.abc.345/01de-35", "12ABC34501DE35"),
    ],
)
def test_normalization(raw: str, expected: str) -> None:
    assert validate_legal_document(raw) == expected


@pytest.mark.parametrize("raw", ["", "123", "12ABC34501DEAB", "529982247251"])
def test_invalid_documents(raw: str) -> None:
    with pytest.raises(ValueError):
        validate_legal_document(raw)
