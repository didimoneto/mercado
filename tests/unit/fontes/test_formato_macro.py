"""Leitura de números, datas e JSON das fontes macro: sem arredondar nunca."""

from datetime import date
from decimal import Decimal

import polars as pl
import pytest

from mercado.fontes.formato_macro import (
    ErroFormatoMacro,
    cientifico_virgula,
    data_br,
    data_iso,
    decimal_exato,
    decimal_ponto,
    decimal_virgula,
    inteiro_milhar,
    ler_json,
    serie_decimal_virgula,
)


def test_ler_json_usa_decimal_e_recusa_vazio_ou_invalido() -> None:
    assert ler_json(b'{"a": 4.2500, "b": 3}', "t") == {"a": Decimal("4.2500"), "b": 3}
    with pytest.raises(ErroFormatoMacro, match="vazia"):
        ler_json(b"  ", "t")
    with pytest.raises(ErroFormatoMacro, match="não é JSON"):
        ler_json(b"<html>", "t")


def test_decimal_exato_recusa_mais_casas_que_a_coluna() -> None:
    assert decimal_exato(Decimal("0.032780"), 6, "t") == Decimal("0.032780")
    assert decimal_exato(Decimal("13.7500"), 2, "t") == Decimal("13.75")  # zeros à direita não contam
    assert decimal_exato(127, 0, "t") == 127
    with pytest.raises(ErroFormatoMacro, match="mais de 2 casas"):
        decimal_exato(Decimal("1.234"), 2, "t")
    for invalido in (True, "1.0", 1.5, Decimal("NaN")):
        with pytest.raises(ErroFormatoMacro):
            decimal_exato(invalido, 4, "t")


def test_decimal_ponto_e_virgula() -> None:
    assert decimal_ponto("0.032780", 10, "t") == Decimal("0.032780")
    assert decimal_ponto("-1.1", 10, "t") == Decimal("-1.1")
    assert decimal_virgula("12,5871", 4, "t") == Decimal("12.5871")
    assert decimal_virgula("-0,0478", 4, "t") == Decimal("-0.0478")
    for invalido in ("1,5", "..", "", "1e3"):
        with pytest.raises(ErroFormatoMacro):
            decimal_ponto(invalido, 10, "t")
    for invalido in ("1.008,5", "1.5", ""):
        with pytest.raises(ErroFormatoMacro):
            decimal_virgula(invalido, 4, "t")


def test_cientifico_e_inteiro_com_milhar() -> None:
    assert cientifico_virgula("1,61816403132344E-02", "t") == pytest.approx(0.0161816403132344)
    assert cientifico_virgula("0,917686361145877", "t") == pytest.approx(0.917686361145877)
    assert inteiro_milhar("1.008", "t") == 1008
    assert inteiro_milhar("252", "t") == 252
    with pytest.raises(ErroFormatoMacro):
        cientifico_virgula("abc", "t")
    with pytest.raises(ErroFormatoMacro):
        inteiro_milhar("1,5", "t")


def test_datas() -> None:
    assert data_br("25/04/2024", "t") == date(2024, 4, 25)
    assert data_iso("2024-02-05", "t") == date(2024, 2, 5)
    with pytest.raises(ErroFormatoMacro):
        data_br("2024-04-25", "t")
    with pytest.raises(ErroFormatoMacro):
        data_iso("05/02/2024", "t")


def test_serie_decimal_virgula_vetorizada_sem_arredondar() -> None:
    serie = pl.Series("pu", ["20035,30", "0,05", "-1,5", "7"])
    assert serie_decimal_virgula(serie, pl.Decimal(18, 2), "t").to_list() == [
        Decimal("20035.30"),
        Decimal("0.05"),
        Decimal("-1.50"),
        Decimal("7.00"),
    ]
    with pytest.raises(ErroFormatoMacro, match="mais de 2 casas"):
        serie_decimal_virgula(pl.Series("pu", ["1,234"]), pl.Decimal(18, 2), "t")
    with pytest.raises(ErroFormatoMacro, match="fora do formato"):
        serie_decimal_virgula(pl.Series("pu", ["1.234,5"]), pl.Decimal(18, 2), "t")
    with pytest.raises(ErroFormatoMacro, match="fora do formato"):
        serie_decimal_virgula(pl.Series("pu", ["1,5", None]), pl.Decimal(18, 2), "t")


@pytest.mark.parametrize("texto", ["NaN", "-NaN", "sNaN", "Infinity", "-Infinity", "inf", "1E+999"])
def test_cientifico_recusa_nan_e_infinito(texto: str) -> None:
    with pytest.raises(ErroFormatoMacro):
        cientifico_virgula(texto, "t")
