"""Gatilhos de stop e alvo contra a mínima e a máxima do pregão, gap na abertura, prioridade do stop e prazo."""

from __future__ import annotations

from datetime import date
from decimal import Decimal

import pytest

from mercado.backtest.gatilhos import Disparo, prazo_vencido, verificar
from mercado.backtest.ordens import Gatilhos
from mercado.backtest.painel import Barra

D = Decimal
T = date(2012, 2, 1)


def _barra(abertura: str, maxima: str, minima: str, fechamento: str = "20.00") -> Barra:
    return Barra(
        data=T,
        abertura=D(abertura),
        maxima=D(maxima),
        minima=D(minima),
        fechamento=D(fechamento),
        negocios=100,
        quantidade=10_000,
        vol_financeiro=D("200000"),
        classe="acao",
        liberado_em=T,
    )


def _g(stop: str | None = None, alvo: str | None = None, prazo: int | None = None) -> Gatilhos:
    return Gatilhos(None if stop is None else D(stop), None if alvo is None else D(alvo), prazo)


# --- posição que ganha com a alta (ação comprada, call pelo objeto) ----------------------------------------------


def test_sem_gatilho_nao_dispara():
    assert verificar(Gatilhos(), _barra("20", "25", "15"), alta=True, entrou_no_pregao=False) is None


def test_dentro_da_faixa_nao_dispara():
    assert verificar(_g("19", "21"), _barra("20", "20.90", "19.10"), alta=True, entrou_no_pregao=False) is None


def test_stop_tocado_pela_minima_executa_no_stop():
    disparo = verificar(_g("19", "22"), _barra("20", "20.50", "18.80"), alta=True, entrou_no_pregao=False)
    assert disparo == Disparo("stop", D("19"), na_abertura=False)


def test_alvo_tocado_pela_maxima_executa_no_alvo():
    disparo = verificar(_g("19", "21"), _barra("20", "21.30", "19.50"), alta=True, entrou_no_pregao=False)
    assert disparo == Disparo("alvo", D("21"), na_abertura=False)


def test_gap_alem_do_stop_executa_na_abertura():
    disparo = verificar(_g("19", "22"), _barra("18.40", "18.90", "18.10"), alta=True, entrou_no_pregao=False)
    assert disparo == Disparo("stop", D("18.40"), na_abertura=True)


def test_gap_alem_do_alvo_executa_na_abertura():
    disparo = verificar(_g("19", "21"), _barra("21.50", "22", "21.20"), alta=True, entrou_no_pregao=False)
    assert disparo == Disparo("alvo", D("21.50"), na_abertura=True)


def test_abertura_exatamente_no_stop_e_gap():
    disparo = verificar(_g("19"), _barra("19", "19.50", "18.90"), alta=True, entrou_no_pregao=False)
    assert disparo == Disparo("stop", D("19"), na_abertura=True)


def test_stop_e_alvo_no_mesmo_pregao_assume_o_stop():
    disparo = verificar(_g("19", "21"), _barra("20", "21.50", "18.50"), alta=True, entrou_no_pregao=False)
    assert disparo == Disparo("stop", D("19"), na_abertura=False)


def test_so_alvo_sem_stop():
    assert verificar(_g(alvo="21"), _barra("20", "21", "10"), alta=True, entrou_no_pregao=False) == Disparo(
        "alvo", D("21"), na_abertura=False
    )


def test_posicao_aberta_no_pregao_nao_tem_gap():
    """Entrou no leilão de abertura: a abertura é o preço de entrada, não um gap contra uma posição de ontem."""
    disparo = verificar(_g("19", "22"), _barra("20", "20.50", "18.80"), alta=True, entrou_no_pregao=True)
    assert disparo == Disparo("stop", D("19"), na_abertura=False)


def test_posicao_aberta_abaixo_do_stop_sai_logo_depois_na_abertura():
    """A entrada abriu já além do stop (gap na própria entrada): o stop dispara logo depois do leilão, ao preço da
    abertura, mas não no leilão (a entrada é que foi no leilão)."""
    disparo = verificar(_g("19", "22"), _barra("18.50", "18.90", "18.20"), alta=True, entrou_no_pregao=True)
    assert disparo == Disparo("stop", D("18.50"), na_abertura=False)


# --- posição que ganha com a queda (put pelo objeto): stop acima, alvo abaixo ------------------------------------


def test_queda_stop_pela_maxima():
    disparo = verificar(_g("21", "19"), _barra("20", "21.20", "19.50"), alta=False, entrou_no_pregao=False)
    assert disparo == Disparo("stop", D("21"), na_abertura=False)


def test_queda_alvo_pela_minima():
    disparo = verificar(_g("21", "19"), _barra("20", "20.50", "18.70"), alta=False, entrou_no_pregao=False)
    assert disparo == Disparo("alvo", D("19"), na_abertura=False)


def test_queda_gap_alem_do_stop():
    disparo = verificar(_g("21", "19"), _barra("21.60", "22", "21.40"), alta=False, entrou_no_pregao=False)
    assert disparo == Disparo("stop", D("21.60"), na_abertura=True)


def test_queda_stop_e_alvo_no_mesmo_pregao_assume_o_stop():
    disparo = verificar(_g("21", "19"), _barra("20", "21.50", "18.50"), alta=False, entrou_no_pregao=False)
    assert disparo == Disparo("stop", D("21"), na_abertura=False)


def test_put_comprada_pelo_objeto_e_pelo_premio_disparam_em_sentidos_opostos():
    """A mesma put comprada: pelo objeto ganha com a queda do objeto (stop acima); pelo prêmio ganha com a alta do
    prêmio (stop abaixo). Cada referência olha a própria série."""
    from mercado.backtest.ordens import ganha_com_alta

    objeto = _barra("20", "21.20", "19.80")  # o objeto subiu até 21,20
    premio = _barra("0.60", "0.62", "0.38")  # o prêmio da put caiu até 0,38
    pelo_objeto = verificar(_g("21", "18"), objeto, alta=ganha_com_alta("put", "objeto"), entrou_no_pregao=False)
    pelo_premio = verificar(_g("0.40", "1.00"), premio, alta=ganha_com_alta("put", "premio"), entrou_no_pregao=False)
    assert pelo_objeto == Disparo("stop", D("21"), na_abertura=False)
    assert pelo_premio == Disparo("stop", D("0.40"), na_abertura=False)


# --- prazo ----------------------------------------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("prazo", "pregoes_na_posicao", "vencido"),
    [(None, 100, False), (1, 1, True), (3, 2, False), (3, 3, True), (3, 4, True)],
)
def test_prazo_vencido(prazo: int | None, pregoes_na_posicao: int, vencido: bool):
    assert prazo_vencido(_g(prazo=prazo), pregoes_na_posicao) is vencido


def test_prazo_com_contagem_invalida():
    with pytest.raises(ValueError, match="pelo menos 1"):
        prazo_vencido(_g(prazo=2), 0)
