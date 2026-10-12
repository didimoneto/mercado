"""Formatação determinística do Snapshot (`snapshot.formato`)."""

from __future__ import annotations

import math
from datetime import date, datetime
from decimal import Decimal

import pytest

from mercado.snapshot import formato as f


@pytest.mark.parametrize(
    ("valor", "casas", "esperado"),
    [
        (1.005, 2, "1.01"),  # meio para cima sobre o texto do float
        (Decimal("123.4500"), 2, "123.45"),
        (Decimal("1E+2"), 2, "100.00"),
        (Decimal("0E-10"), 2, "0.00"),
        (-0.0001, 2, "0.00"),
        (-1.5, 0, "-2"),
        (7, 1, "7.0"),
        (None, 2, "n/d"),
        (math.nan, 2, "n/d"),
        (math.inf, 2, "n/d"),
        (Decimal("NaN"), 2, "n/d"),
    ],
)
def test_num(valor, casas, esperado):
    assert f.num(valor, casas) == esperado


def test_porcentagens_milhoes_e_datas():
    assert f.pct(0.01234) == "1.2%"
    assert f.pct_sinal(0.01234) == "+1.2%"
    assert f.pct_sinal(-0.004) == "-0.4%"
    assert f.pct_sinal(0.0) == "0.0%"
    assert f.pct(None) == "n/d" and f.pct_sinal(None) == "n/d"
    assert f.milhoes(1_234_567) == "1.2"
    assert f.reais(Decimal("100000")) == "100000.00"
    assert f.data(date(2012, 3, 1)) == "2012-03-01" and f.data(None) == "n/d"
    with pytest.raises(TypeError):
        f.data("2012-03-01")
    assert f.data(datetime(2012, 3, 1, 10, 0)) == "2012-03-01T10:00:00"  # datetime é date: nunca usado no Snapshot


def test_texto_e_tabela():
    assert f.texto("a | b\nc", 50) == "a / b c"
    assert f.texto("x" * 10, 5) == "xxxx…"
    assert f.texto("  ") == "n/d" and f.texto(None) == "n/d"
    assert f.tabela(["A", "B"], [["1", "2"]]) == "| A | B |\n|---|---|\n| 1 | 2 |"


def test_tokens_aprox_conservador():
    assert f.tokens_aprox("") == 0
    assert f.tokens_aprox("abc") == 1
    assert f.tokens_aprox("abcd") == 2


def test_quantas_cabem_e_tabela_cortada():
    linhas = [["a" * 10, "b"], ["c" * 10, "d"], ["e" * 10, "f"]]  # cada linha: 13 + 4 + 2 = 19 caracteres
    assert f.quantas_cabem(linhas, 38) == 2 and f.quantas_cabem(linhas, 37) == 1
    assert f.quantas_cabem(linhas, 1000) == 3 and f.quantas_cabem([], 0) == 0
    cortada = f.tabela_cortada(["X", "Y"], linhas, 38, "itens")
    assert cortada.splitlines()[-1] == "| … 1 itens omitidos pelo orçamento de tamanho |  |"
    assert "omitidos" not in f.tabela_cortada(["X", "Y"], linhas, 1000, "itens")


def test_linha_de_aviso_concorda_em_genero():
    assert f.linha_de_aviso(3, "séries", 3, feminino=True) == ["… 3 séries omitidas pelo orçamento de tamanho", "", ""]
    assert f.linha_de_aviso(2, "Eventos", 1) == ["… 2 Eventos omitidos pelo orçamento de tamanho"]
