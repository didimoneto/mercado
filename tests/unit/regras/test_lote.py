from decimal import Decimal

import polars as pl
import pytest

from mercado.regras.lote import FATCOT_VALIDOS, TIPO_PRECO, expr_preco_por_unidade


def preco_por_unidade(centavos: int, fatcot: int) -> Decimal:
    """Avalia `expr_preco_por_unidade` numa linha."""
    valor = pl.select(expr_preco_por_unidade(pl.lit(centavos, pl.Int64), pl.lit(fatcot, pl.Int64))).item()
    assert isinstance(valor, Decimal)
    return valor


@pytest.mark.parametrize(
    ("centavos", "fatcot", "esperado"),
    [
        (3846, 1, Decimal("38.46")),
        (33, 1000, Decimal("0.00033")),  # FNAM11: R$ 0,33 por lote de 1.000 cotas
        (12345, 100, Decimal("1.2345")),
        (9900, 1_000_000, Decimal("0.000099")),  # AZUL53 em 13/01/2026: R$ 99,00 por lote de 1 milhão
        (0, 1000, Decimal("0")),
    ],
)
def test_preco_por_unidade_divide_pelo_fatcot_sem_perder_precisao(
    centavos: int, fatcot: int, esperado: Decimal
) -> None:
    assert preco_por_unidade(centavos, fatcot) == esperado


def test_expressao_vetorizada_tem_tipo_decimal_fixo_e_preserva_nulos() -> None:
    df = pl.DataFrame({"c": [3846, 33, None], "f": [1, 1000, 1]})
    serie = df.select(p=expr_preco_por_unidade(pl.col("c"), pl.col("f")))["p"]
    assert serie.dtype == TIPO_PRECO
    assert serie.to_list() == [Decimal("38.46"), Decimal("0.00033"), None]


def test_fatcot_validos_sao_potencias_de_dez_que_cabem_na_escala() -> None:
    assert {1, 100, 1000, 1_000_000} <= FATCOT_VALIDOS
    maior = max(FATCOT_VALIDOS)
    assert preco_por_unidade(1, maior) == Decimal(1) / (100 * maior)  # a menor fração ainda é exata
    assert all(str(f).strip("0") == "1" for f in FATCOT_VALIDOS)
