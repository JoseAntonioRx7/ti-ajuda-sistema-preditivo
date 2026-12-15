import pytest

from app.core.br_documents import is_valid_cnpj, is_valid_cpf, normalize_legal_document

# Números gerados apenas para teste (dígitos verificadores calculados), sem vínculo real.
VALID_CPF = "52998224725"
VALID_NUMERIC_CNPJ = "11222333000181"
# Exemplo publicado pela Receita Federal/Serpro para o CNPJ alfanumérico.
VALID_ALPHANUMERIC_CNPJ = "12ABC34501DE35"


@pytest.mark.parametrize("cpf", [VALID_CPF, "11144477735"])
def test_valid_cpf(cpf: str) -> None:
    assert is_valid_cpf(cpf)


@pytest.mark.parametrize(
    "cpf",
    ["52998224724", "11111111111", "1234567890", "5299822472A"],
    ids=["dv-errado", "repetido", "curto", "letra"],
)
def test_invalid_cpf(cpf: str) -> None:
    assert not is_valid_cpf(cpf)


@pytest.mark.parametrize("cnpj", [VALID_NUMERIC_CNPJ, VALID_ALPHANUMERIC_CNPJ])
def test_valid_cnpj(cnpj: str) -> None:
    assert is_valid_cnpj(cnpj)


@pytest.mark.parametrize(
    "cnpj",
    ["11222333000182", "12ABC34501DE36", "00000000000000", "12ABC34501DEAB", "12abc34501de35"],
    ids=["dv-errado", "dv-alfa-errado", "repetido", "dv-com-letra", "minusculas"],
)
def test_invalid_cnpj(cnpj: str) -> None:
    assert not is_valid_cnpj(cnpj)


@pytest.mark.parametrize(
    ("raw", "expected"),
    [
        ("529.982.247-25", VALID_CPF),
        ("11.222.333/0001-81", VALID_NUMERIC_CNPJ),
        ("12.abc.345/01de-35", VALID_ALPHANUMERIC_CNPJ),
    ],
)
def test_normalize_strips_punctuation_and_uppercases(raw: str, expected: str) -> None:
    assert normalize_legal_document(raw) == expected


@pytest.mark.parametrize(
    ("raw", "message"),
    [("529.982.247-24", "CPF inválido"), ("11222333000182", "CNPJ inválido"), ("123", "Informe")],
)
def test_normalize_rejects_invalid_documents(raw: str, message: str) -> None:
    with pytest.raises(ValueError, match=message):
        normalize_legal_document(raw)
