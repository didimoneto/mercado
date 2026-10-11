"""Execução na abertura de D+1: slippage por faixa, sem negócio, participação, caixa e custo de leilão."""

from __future__ import annotations

from decimal import Decimal

import pytest
from fixtures import mercado_brinquedo as b

from mercado.backtest.config import cfg_backtest_padrao
from mercado.backtest.conta import Conta, Posicao
from mercado.backtest.execucao import (
    Execucao,
    NaoExecutada,
    executar,
    limite_participacao,
    maximo_pelo_caixa,
    preco_com_slippage,
    slippage_bps,
)
from mercado.backtest.risco import Abertura, Fechamento, NaFila

D = Decimal
P = b.PREGOES
CFG = cfg_backtest_padrao()
FAIXAS = CFG.execucao.slippage_acoes


@pytest.mark.parametrize(
    ("volume", "bps"),
    [
        ("150000000", 5),
        ("100000000", 5),
        ("99999999.99", 10),
        ("20000000", 10),
        ("19999999", 25),
        ("5000000", 25),
        ("4999999.99", 50),
        ("0", 50),
    ],
)
def test_slippage_por_faixa(volume: str, bps: int):
    assert slippage_bps(D(volume), FAIXAS) == D(bps)


def test_preco_com_slippage_no_tick_contra_a_ordem():
    assert preco_com_slippage(D("20.00"), D(10), "compra") == D("20.02")
    assert preco_com_slippage(D("20.01"), D(10), "compra") == D("20.04")  # 20,03001 → tick acima
    assert preco_com_slippage(D("20.01"), D(10), "venda") == D("19.98")  # 19,98999 → tick abaixo


def test_limite_de_participacao():
    assert limite_participacao(5_000, CFG) == 500
    assert limite_participacao(9, CFG) == 0


def test_maximo_pelo_caixa_inclui_o_custo():
    assert maximo_pelo_caixa(D("100000"), D("60.09"), P[1], CFG) == 1663
    assert maximo_pelo_caixa(D("10"), D("60.09"), P[1], CFG) == 0


def _executar(ordem, quantidade: int, t, conta=None):  # type: ignore[no-untyped-def]
    painel = b.painel()
    conta = conta or Conta.nova(D("100000"))
    aceita: NaFila = (
        Abertura(ordem, quantidade, b.fechamento(ordem.ativo, P.index(ordem.data_decisao)))
        if ordem.acao == "abrir"
        else Fechamento(ordem, quantidade)
    )
    return executar(aceita, painel.em(t), conta, CFG), conta


def test_compra_na_abertura_do_pregao_seguinte_nao_no_fechamento_de_d():
    ordem = b.ordem("PETR4", P[3], stop=D("19"))
    resultado, conta = _executar(ordem, 600, P[4])
    assert isinstance(resultado, Execucao)
    assert resultado.abertura == b.abertura("PETR4", 4) == D("20.23")
    assert resultado.abertura != b.fechamento("PETR4", 3)
    assert resultado.slippage_bps == 10
    assert resultado.preco == D("20.26")  # 20,23 × 1,001 = 20,25023 → 20,26
    assert resultado.financeiro == D("12156.00")
    assert resultado.custo == D("4.19")  # 12.156 × 0,0345% = 4,19382 (taxa de leilão de 2012)
    assert conta.caixa == D("100000") - D("12156.00") - D("4.19")
    assert conta.posicoes["PETR4"].quantidade == 600
    posicao = conta.posicoes["PETR4"]
    assert posicao.gatilhos == ordem.gatilhos and posicao.gatilhos.stop == D("19")
    assert (posicao.aberta_em, posicao.conviccao) == (P[4], ordem.conviccao)


def test_ordem_nao_executa_no_proprio_pregao_de_decisao():
    with pytest.raises(ValueError, match="pregão seguinte"):
        _executar(b.ordem("PETR4", P[4]), 100, P[4])


def test_sem_negocio_nao_executa():
    resultado, conta = _executar(b.ordem("VALE3", P[9], stop=D("30")), 100, b.SEM_NEGOCIO_VALE3)
    assert isinstance(resultado, NaoExecutada)
    assert resultado.motivo == f"VALE3 sem negócio em {b.SEM_NEGOCIO_VALE3}"
    assert conta.caixa == D("100000") and not conta.posicoes


def test_participacao_limita_e_registra_o_excedente():
    resultado, conta = _executar(b.ordem("VALE3", P[3], stop=D("30")), 2000, P[4])
    assert isinstance(resultado, Execucao)
    assert (resultado.quantidade_pedida, resultado.quantidade) == (2000, 500)
    assert resultado.motivo_parcial == "participação: até 500 de 5000 negociadas; 1500 sem execução"
    assert resultado.slippage_bps == 50
    assert conta.posicoes["VALE3"].quantidade == 500


def test_caixa_limita_a_compra():
    resultado, conta = _executar(b.ordem("BOVA11", P[0]), 1666, P[1])
    assert isinstance(resultado, Execucao)
    assert (resultado.preco, resultado.quantidade, resultado.custo) == (D("60.09"), 1663, D("34.48"))
    assert resultado.motivo_parcial == "caixa insuficiente: 3 sem execução"
    assert conta.caixa == D("35.85")


def test_participacao_e_caixa_limitam_juntos_e_os_dois_motivos_ficam():
    conta = Conta.nova(D("8000"))
    resultado, _ = _executar(b.ordem("VALE3", P[3], stop=D("30")), 2000, P[4], conta=conta)
    assert isinstance(resultado, Execucao)
    pelo_caixa = maximo_pelo_caixa(D("8000"), resultado.preco, P[4], CFG)
    assert 0 < pelo_caixa < 500 and resultado.quantidade == pelo_caixa
    assert resultado.motivo_parcial == (
        f"participação: até 500 de 5000 negociadas; 1500 sem execução; caixa insuficiente: {500 - pelo_caixa} sem "
        "execução"
    )


def test_caixa_zerado_nao_executa():
    resultado, _ = _executar(b.ordem("BOVA11", P[0]), 10, P[1], conta=Conta.nova(D("50")))
    assert isinstance(resultado, NaoExecutada)
    assert "caixa insuficiente" in resultado.motivo


def test_venda_na_abertura_com_slippage_para_baixo():
    conta = Conta.nova(D("0"))
    conta.posicoes["PETR4"] = Posicao("PETR4", 600, D("20.00"), "acao", "t", P[1], 3)
    resultado, conta = _executar(b.ordem("PETR4", P[3], acao="fechar"), 600, P[4], conta=conta)
    assert isinstance(resultado, Execucao)
    assert resultado.lado == "venda"
    assert resultado.preco == D("20.20")  # 20,23 × 0,999 = 20,20977 → 20,20
    assert resultado.custo == D("4.18")  # 12.120 × 0,0345% = 4,1814
    assert resultado.resultado == D("12120.00") - D("4.18") - 600 * D("20.00")
    assert conta.caixa == D("12115.82") and "PETR4" not in conta.posicoes


def test_venda_sem_posicao_nao_executa():
    resultado, _ = _executar(b.ordem("PETR4", P[3], acao="fechar"), 600, P[4])
    assert isinstance(resultado, NaoExecutada)
    assert "sem posição" in resultado.motivo
