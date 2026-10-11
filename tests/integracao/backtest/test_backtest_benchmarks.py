"""Rodadas de 100% CDI e buy & hold BOVA11 no mercado de brinquedo, de ponta a ponta pela base em disco (BaseEm →
PainelPIT → motor), contra os resultados calculados à mão (`fixtures/mercado_brinquedo/esperado.py`)."""

from __future__ import annotations

from decimal import Decimal
from pathlib import Path

import pytest
from fixtures import mercado_brinquedo as b
from fixtures.mercado_brinquedo import esperado as e

from mercado.backtest.config import carregar_cfg_backtest, cfg_backtest_padrao
from mercado.backtest.resultado import ResultadoRodada
from mercado.backtest.rodada import PedidoRodada, executar_rodada
from mercado.config import RAIZ_PROJETO, Config

BENCHMARK = RAIZ_PROJETO / "config" / "backtest_benchmark.yaml"


@pytest.fixture
def base(tmp_path: Path) -> Config:
    return b.gravar_base(tmp_path)


def _invariantes(resultado: ResultadoRodada) -> None:
    assert [p.data for p in resultado.patrimonio] == list(b.PREGOES)
    for dia in resultado.patrimonio:
        assert dia.patrimonio == dia.caixa + dia.valor_posicoes
        assert dia.caixa >= 0
    assert all(p.quantidade > 0 for p in resultado.conta.posicoes.values())


def test_100_por_cento_cdi_e_o_cdi_acumulado_exato(base: Config):
    resultado = executar_rodada([], PedidoRodada("treino"), cfg_backtest_padrao(), cfg_dados=base)
    _invariantes(resultado)
    assert (resultado.inicio, resultado.fim) == (b.INICIO, b.FIM)
    assert [p.patrimonio for p in resultado.patrimonio] == e.patrimonio_cdi()
    fator = e.cdi_acumulado()
    assert abs(resultado.patrimonio_final - b.CAPITAL * fator) < Decimal("1e-15")
    assert resultado.patrimonio_final.quantize(Decimal("0.01")) == Decimal("102260.09")
    assert not resultado.execucoes and not resultado.recusadas and not resultado.nao_executadas


def test_buy_and_hold_e_o_retorno_menos_os_custos_de_entrada(base: Config):
    ordem = b.ordem("BOVA11", b.INICIO, id_tese="bh-bova11", tese="buy & hold de BOVA11 (benchmark)")
    resultado = executar_rodada([ordem], PedidoRodada("treino"), carregar_cfg_backtest(BENCHMARK), cfg_dados=base)
    _invariantes(resultado)
    (execucao,) = resultado.execucoes
    assert execucao.data == b.PREGOES[1] and execucao.abertura == e.BH_ABERTURA
    assert execucao.quantidade_pedida == e.BH_QUANTIDADE_DIMENSIONADA
    assert (execucao.slippage_bps, execucao.preco) == (e.BH_SLIPPAGE_BPS, e.BH_PRECO)
    assert (execucao.quantidade, execucao.financeiro, execucao.custo) == (e.BH_QUANTIDADE, e.BH_FINANCEIRO, e.BH_CUSTO)
    assert [p.patrimonio for p in resultado.patrimonio] == e.patrimonio_bh()
    assert resultado.patrimonio_final.quantize(Decimal("0.01")) == Decimal("109668.49")
    # Retorno do ETF no período menos o custo de entrada (slippage + emolumentos) e o pouco caixa que sobrou.
    retorno_etf = b.fechamento("BOVA11", 59) / b.fechamento("BOVA11", 0) - 1
    custo_entrada = e.BH_QUANTIDADE * (e.BH_PRECO - b.fechamento("BOVA11", 0)) + e.BH_CUSTO
    sobra = b.CAPITAL - e.BH_QUANTIDADE * b.fechamento("BOVA11", 0) - custo_entrada
    caixa_final = resultado.conta.caixa
    assert resultado.patrimonio_final == e.BH_QUANTIDADE * b.fechamento("BOVA11", 0) * (1 + retorno_etf) + caixa_final
    assert sobra == e.BH_CAIXA_APOS_COMPRA
    assert abs(resultado.retorno - (retorno_etf - custo_entrada / b.CAPITAL)) < Decimal("0.0007")


def test_buy_and_hold_sem_stop_e_recusado_nas_regras_padrao(base: Config):
    """Com a configuração do analista, a mesma Ordem sem stop é recusada (stop obrigatório)."""
    ordem = b.ordem("BOVA11", b.INICIO)
    resultado = executar_rodada([ordem], PedidoRodada("treino"), cfg_backtest_padrao(), cfg_dados=base)
    assert [r.motivo for r in resultado.recusadas] == ["Ordem de abertura sem stop (as Regras de risco exigem stop)"]
    assert [p.patrimonio for p in resultado.patrimonio] == e.patrimonio_cdi()
