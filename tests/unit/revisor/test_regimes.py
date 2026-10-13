"""Classificadores do regime de mercado (`mercado.revisor.regimes`) com séries de resultado conhecido."""

from __future__ import annotations

import math
from datetime import date
from decimal import Decimal

import pytest

from mercado.revisor.regimes import ciclo_selic, tendencia, volatilidade

BAIXA, ALTA = Decimal("0.15"), Decimal("0.25")


def test_tendencia_compara_o_ultimo_fechamento_com_a_media_da_janela():
    assert tendencia([10.0, 11.0, 12.0], 3) == ("alta", 11.0)
    assert tendencia([12.0, 11.0, 10.0], 3) == ("baixa", 11.0)
    # só a janela conta: o 100 de antes dela não entra na média
    assert tendencia([100.0, 10.0, 11.0, 12.0], 3) == ("alta", 11.0)
    # igual à média não é alta
    assert tendencia([11.0, 11.0, 11.0], 3) == ("baixa", 11.0)


def test_tendencia_indefinida_sem_fechamentos_bastantes():
    assert tendencia([10.0, 11.0], 3) == ("indefinida", None)
    assert tendencia([], 3) == ("indefinida", None)


def _serie(retornos: list[float]) -> list[float]:
    pontos = [100.0]
    for r in retornos:
        pontos.append(pontos[-1] * math.exp(r))
    return pontos


def test_volatilidade_anualizada_dos_retornos_log():
    # retornos ±1%: média 0, desvio amostral = 0,01 × √(4/3) → anual × √252
    serie = _serie([0.01, -0.01, 0.01, -0.01])
    rotulo, vol = volatilidade(serie, 4, BAIXA, ALTA)
    esperado = 0.01 * math.sqrt(4 / 3) * math.sqrt(252)
    assert vol == pytest.approx(esperado)
    assert rotulo == "media"  # 18,3% a.a.
    assert volatilidade(_serie([0.001, -0.001, 0.001, -0.001]), 4, BAIXA, ALTA)[0] == "baixa"
    assert volatilidade(_serie([0.03, -0.03, 0.03, -0.03]), 4, BAIXA, ALTA)[0] == "alta"


def test_volatilidade_usa_so_a_janela_e_exige_um_ponto_a_mais():
    calma = _serie([0.001, -0.001, 0.001, -0.001])
    agitada_antes = _serie([0.2, -0.2]) + calma[1:]
    assert volatilidade(agitada_antes, 4, BAIXA, ALTA) == volatilidade(calma, 4, BAIXA, ALTA)
    assert volatilidade(calma[1:], 4, BAIXA, ALTA) == ("indefinida", None)


def test_ciclo_selic_pela_ultima_mudanca_na_janela():
    metas = [(date(2011, 7, 20), Decimal("12.50")), (date(2011, 8, 31), Decimal("12.00")),
             (date(2011, 10, 19), Decimal("11.50"))]  # fmt: skip
    assert ciclo_selic(metas, date(2012, 1, 5), 365) == ("queda", Decimal("11.50"), date(2011, 10, 19))
    subindo = [(date(2011, 1, 19), Decimal("11.25")), (date(2011, 3, 2), Decimal("11.75"))]
    assert ciclo_selic(subindo, date(2011, 6, 1), 365) == ("alta", Decimal("11.75"), date(2011, 3, 2))
    # mudança fora da janela: estável
    assert ciclo_selic(subindo, date(2012, 6, 1), 365) == ("estavel", Decimal("11.75"), date(2011, 3, 2))


def test_ciclo_selic_mantida_ou_sem_meta():
    mantida = [(date(2011, 1, 19), Decimal("11.25")), (date(2011, 3, 2), Decimal("11.25"))]
    assert ciclo_selic(mantida, date(2011, 6, 1), 365) == ("estavel", Decimal("11.25"), None)
    # a manutenção depois de um corte não apaga o corte
    corte = [(date(2011, 1, 19), Decimal("11.25")), (date(2011, 3, 2), Decimal("11.00")),
             (date(2011, 4, 20), Decimal("11.00"))]  # fmt: skip
    assert ciclo_selic(corte, date(2011, 6, 1), 365) == ("queda", Decimal("11.00"), date(2011, 3, 2))
    assert ciclo_selic([], date(2011, 6, 1), 365) == ("indefinido", None, None)
