"""Fatores de ajuste de proventos (`mercado.regras.ajuste`) com resultados calculados à mão."""

from datetime import date
from decimal import Decimal

import duckdb
import pytest

from mercado.regras.ajuste import (
    TIPOS,
    TIPOS_DE_RAZAO,
    TIPOS_EM_DINHEIRO,
    data_ex,
    fator_data_ex,
    fator_dinheiro,
    fator_razao,
    razao_do_fator_b3,
    sql_fator_data_ex,
)
from mercado.regras.calendario import Calendario, Feriados

D = Decimal


# --- razão dos eventos da B3 -------------------------------------------------------------------


@pytest.mark.parametrize(
    ("tipo", "fator_b3", "razao"),
    [
        ("desdobramento", D("300"), D("4")),  # MGLU 10/2020: 1:4
        ("desdobramento", D("100"), D("2")),  # PETR 04/2008: 1:2
        ("bonificacao", D("20"), D("1.2")),  # CIEL 04/2017: 20%
        ("bonificacao", D("5"), D("1.05")),  # MGLU 12/2025: 5%
        ("grupamento", D("0.1"), D("0.1")),  # MGLU 05/2024: 10:1
        ("grupamento", D("0.01"), D("0.01")),  # PETR 06/2000: 100:1
        ("subscricao", D("20"), D("0.2")),
    ],
)
def test_razao_do_fator_b3(tipo: str, fator_b3: Decimal, razao: Decimal) -> None:
    assert razao_do_fator_b3(tipo, fator_b3) == razao


def test_razao_recusa_tipo_sem_razao_e_fator_nao_positivo() -> None:
    with pytest.raises(ValueError, match="dividendo"):
        razao_do_fator_b3("dividendo", D("1"))
    with pytest.raises(ValueError, match="positivo"):
        razao_do_fator_b3("grupamento", D("0"))


# --- fatores de preço --------------------------------------------------------------------------


def test_fator_de_dividendo_e_um_menos_valor_sobre_fechamento_da_data_com() -> None:
    # PETR4 25/04/2024: dividendo de R$ 0,55015787 com fechamento de R$ 42,22 na data-com.
    assert fator_dinheiro(D("0.55015787"), D("42.22")) == 1 - D("0.55015787") / D("42.22")
    assert fator_dinheiro(D("2"), D("40")) == D("0.95")


@pytest.mark.parametrize(
    ("valor", "fechamento"),
    [(D("1"), None), (D("1"), D("0")), (D("-0.1"), D("10")), (D("10"), D("10")), (D("11"), D("10"))],
)
def test_fator_de_dinheiro_incoerente_nao_existe(valor: Decimal, fechamento: Decimal | None) -> None:
    assert fator_dinheiro(valor, fechamento) is None


def test_fator_de_desdobramento_e_grupamento_e_o_inverso_da_razao() -> None:
    assert fator_razao(D("2")) == D("0.5")  # 1:2 -> preços anteriores pela metade
    assert fator_razao(D("0.1")) == D("10")  # 10:1 -> preços anteriores × 10
    assert fator_razao(D("0")) is None


def test_fator_da_data_ex_soma_o_dinheiro_e_multiplica_as_razoes() -> None:
    # Dois dividendos de R$ 1 na mesma data-ex com fechamento 20: 1 − 2/20 (não 0,95 × 0,95).
    assert fator_data_ex(D("2"), None, D("20")) == D("0.9")
    assert fator_data_ex(None, D("2"), None) == D("0.5")
    assert fator_data_ex(D("2"), D("0.1"), D("20")) == D("9")  # dividendo e grupamento no mesmo dia
    assert fator_data_ex(D("30"), D("2"), D("20")) == D("0.5")  # dinheiro incoerente não entra
    assert fator_data_ex(D("1"), None, None) is None  # sem fechamento de referência
    assert fator_data_ex(None, None, D("20")) is None


def test_tipos() -> None:
    assert set(TIPOS) == {*TIPOS_EM_DINHEIRO, *TIPOS_DE_RAZAO, "subscricao"}


def test_serie_sintetica_com_dividendo_desdobramento_e_grupamento_tem_o_resultado_conhecido() -> None:
    """Fechamento 40 na data-com de um dividendo de R$ 2, depois desdobramento 1:2 e grupamento 10:1.

    Fatores: dividendo 1 − 2/40 = 0,95; desdobramento 1/2; grupamento 10. Um preço antes de todos os
    eventos é multiplicado por 0,95 × 0,5 × 10 = 4,75.
    """
    desdobramento = razao_do_fator_b3("desdobramento", D("100"))
    grupamento = razao_do_fator_b3("grupamento", D("0.1"))
    fatores = [fator_data_ex(D("2"), None, D("40")), fator_data_ex(None, desdobramento, None)]
    fatores.append(fator_data_ex(None, grupamento, None))
    acumulado = D(1)
    for fator in fatores:
        assert fator is not None
        acumulado *= fator
    assert acumulado == D("4.75")
    assert D("40") * acumulado == D("190")


# --- data-ex -----------------------------------------------------------------------------------


def test_data_ex_e_o_pregao_seguinte_a_data_com() -> None:
    feriados = Feriados({2024: frozenset({date(2024, 5, 1)})})
    cal = Calendario([date(2024, 4, 25), date(2024, 4, 26), date(2024, 4, 29), date(2024, 4, 30)], feriados)
    assert data_ex(date(2024, 4, 25), cal) == date(2024, 4, 26)
    assert data_ex(date(2024, 4, 26), cal) == date(2024, 4, 29)  # sexta -> segunda
    assert data_ex(date(2024, 4, 30), cal) == date(2024, 5, 2)  # véspera do feriado (projeção)


# --- a expressão SQL é a mesma regra -----------------------------------------------------------


CASOS_SQL = [
    (D("2"), None, D("40")),
    (D("0.55015787"), None, D("42.22")),
    (D("50"), None, D("40")),
    (D("1"), None, None),
    (D("1"), None, D("0")),
    (D("-1"), None, D("10")),
    (None, D("4"), None),
    (None, D("0.1"), D("3")),
    (D("2"), D("0.1"), D("20")),
    (D("30"), D("2"), D("20")),
    (None, D("0"), None),
    (None, None, D("20")),
]


@pytest.mark.parametrize(("valor", "razao", "fechamento"), CASOS_SQL)
def test_sql_fator_data_ex_e_igual_a_versao_escalar(
    valor: Decimal | None, razao: Decimal | None, fechamento: Decimal | None
) -> None:
    expressao = sql_fator_data_ex("valor", "razao", "fechamento")
    consulta = (
        f"SELECT {expressao} AS f FROM (SELECT ?::DECIMAL(24, 12) AS valor, "
        "?::DECIMAL(24, 12) AS razao, ?::DECIMAL(20, 10) AS fechamento)"
    )
    obtido = duckdb.execute(consulta, [valor, razao, fechamento]).fetchone()
    assert obtido is not None
    esperado = fator_data_ex(valor, razao, fechamento)
    if esperado is None:
        assert obtido[0] is None
    else:
        assert obtido[0] == pytest.approx(float(esperado), rel=1e-15)
