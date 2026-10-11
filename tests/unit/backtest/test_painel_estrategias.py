"""O que o `PainelPIT` passou a oferecer às Estratégias de referência (Tarefa 7): a cadeia de opções negociada em t, os
pregões anteriores, mais histórico e cadeias só de alguns objetos em `painel_da_base`."""

from __future__ import annotations

from pathlib import Path

import polars as pl
import pytest
from fixtures import mercado_brinquedo as b

from mercado.backtest.painel import AcessoFuturoError, painel_da_base
from mercado.pit.base_em import BaseEm

P = b.PREGOES


def test_series_negociadas_so_as_com_negocio_em_t_e_vencimento_depois():
    painel = b.painel()
    par = {s.ticker for s in painel.em(P[0]).series_negociadas("PETR4")}
    impar = {s.ticker for s in painel.em(P[1]).series_negociadas("PETR4")}
    assert par == {"PETRO19", "PETRC21", "PETRC22", "PETRO20", "PETRO23"}
    assert impar == par - {"PETRC21"}  # PETRC21 só negocia nos pregões pares
    visao = painel.em(P[b.PREGAO_VENCIMENTO])
    assert visao.series_negociadas("PETR4") == ()  # vencimento em t: não é "depois de t"
    assert painel.em(P[b.PREGAO_VENCIMENTO + 1]).series_negociadas("VALE3") == ()


def test_series_negociadas_trazem_strike_e_vencimento_e_contam_leituras():
    painel = b.painel()
    antes = painel.acessos
    (call,) = [s for s in painel.em(P[2]).series_negociadas("PETR4") if s.ticker == "PETRC22"]
    assert (call.tipo, call.strike, call.vencimento, call.objeto) == ("call", 22, b.VENCIMENTO, "PETR4")
    assert painel.acessos > antes  # leituras guardadas (ADR 0010)


def test_series_negociadas_nao_veem_linha_de_opcao_liberada_depois_de_t():
    """Canário PIT (ADR 0010): um negócio de opção em t liberado só em t+1 não aparece na cadeia de t."""
    tabelas = b.quadros()
    tardia = (pl.col("ticker") == "PETRC22") & (pl.col("data") == P[2])
    tabelas["opcoes"] = tabelas["opcoes"].with_columns(
        pl.when(tardia).then(pl.lit(P[3])).otherwise(pl.col("liberado_em")).alias("liberado_em")
    )
    assert tabelas["opcoes"].filter(tardia).height == 1
    painel = b.painel(tabelas)
    assert "PETRC22" not in {s.ticker for s in painel.em(P[2]).series_negociadas("PETR4")}
    assert "PETRC22" in {s.ticker for s in b.painel().em(P[2]).series_negociadas("PETR4")}  # sem adulterar, aparece
    assert "PETRC22" in {s.ticker for s in painel.em(P[3]).series_negociadas("PETR4")}  # negociou em t+1


def test_pregoes_anteriores_e_calendario_da_visao():
    painel = b.painel()
    visao = painel.em(P[5])
    assert visao.pregoes_anteriores(3) == P[2:5]
    assert visao.pregoes_anteriores(10) == P[:5]  # o histórico do painel não alcança
    assert visao.calendario is painel.calendario


def test_painel_da_base_com_mais_historico_e_cadeias_so_do_objeto_pedido(tmp_path: Path):
    cfg = b.gravar_base(tmp_path)
    inicio = P[30]
    with BaseEm(b.FIM, cfg=cfg) as base:
        curto = painel_da_base(base, inicio)
        longo = painel_da_base(base, inicio, historico_dias=400)
        sem_opcoes = painel_da_base(base, inicio, opcoes_de=())
        com_petr4 = painel_da_base(base, inicio, opcoes_de=("PETR4", "BOVA11"))
        with pytest.raises(ValueError, match="historico_dias"):
            painel_da_base(base, inicio, historico_dias=-1)
    assert curto.primeiro_pregao == P[0] and longo.primeiro_pregao == P[0]  # o brinquedo começa em P[0]
    assert len(longo.em(P[30]).pregoes_anteriores(30)) == 30
    assert sem_opcoes.em(P[30]).series_negociadas("PETR4") == ()
    assert com_petr4.em(P[30]).series_negociadas("PETR4") != ()
    assert longo.pregoes == curto.pregoes  # o período da Rodada não muda


def test_painel_da_base_com_pouco_historico_nao_ve_o_comeco(tmp_path: Path):
    cfg = b.gravar_base(tmp_path)
    with BaseEm(b.FIM, cfg=cfg) as base:
        painel = painel_da_base(base, P[30], historico_dias=7)
    visao = painel.em(P[30])
    assert len(visao.pregoes_anteriores(30)) < 30
    assert visao.ultima_barra("PETR4", ate=P[10]) is None
    with pytest.raises(AcessoFuturoError):
        visao.barra("PETR4", P[31])
