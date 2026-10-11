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
    Saida,
    SaidaAdiada,
    executar,
    executar_gatilho,
    executar_saida,
    limite_participacao,
    liquidar_deslistado,
    maximo_pelo_caixa,
    preco_com_slippage,
    slippage_bps,
)
from mercado.backtest.gatilhos import verificar
from mercado.backtest.ordens import Gatilhos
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


def test_fechamento_vende_a_posicao_inteira_do_pregao_da_execucao():
    """Um desdobramento no data-ex muda a quantidade decidida em D: o fechamento vende o que há no leilão."""
    conta = Conta.nova(D("0"))
    conta.posicoes["PETR4"] = Posicao("PETR4", 1200, D("10.00"), "acao", "t", P[1], 3)
    resultado, conta = _executar(b.ordem("PETR4", P[3], acao="fechar"), 600, P[4], conta=conta)
    assert isinstance(resultado, Execucao)
    assert (resultado.quantidade_pedida, resultado.quantidade) == (1200, 1200)
    assert resultado.motivo_saida == "fechamento" and resultado.tipo_custo == "leilao"
    assert not conta.posicoes


# --- saídas por gatilho, agendadas e por deslistagem ---------------------------------------------------------------
# PETR4 no pregão 16: abertura 20,83, mínima 20,60, máxima 21,03; volume R$ 30 mi → 10 bps.


def _com_petr4(aberta_em=P[6], quantidade: int = 600, **gatilhos):  # type: ignore[no-untyped-def]
    conta = Conta.nova(D("1000"))
    conta.posicoes["PETR4"] = Posicao(
        "PETR4", quantidade, D("20.40"), "acao", "tese-p", aberta_em, 5, Gatilhos(**gatilhos)
    )
    return conta


def _gatilho(conta: Conta, t, ativo: str = "PETR4"):  # type: ignore[no-untyped-def]
    visao = b.painel().em(t)
    posicao = conta.posicoes[ativo]
    barra = visao.barra(ativo)
    assert barra is not None
    disparo = verificar(posicao.gatilhos, barra, alta=True, entrou_no_pregao=posicao.aberta_em == t)
    assert disparo is not None
    return executar_gatilho(posicao, disparo, barra, visao, conta, CFG)


def test_stop_no_pregao_com_slippage_e_taxa_a_vista():
    conta = _com_petr4(stop=D("20.70"))
    execucao, resta = _gatilho(conta, P[16])
    assert execucao is not None and resta == 0
    assert (execucao.motivo_saida, execucao.day_trade, execucao.tipo_custo) == ("stop", False, "vista")
    assert execucao.preco == D("20.67")  # 20,70 × 0,999 = 20,6793 → tick abaixo
    assert execucao.slippage_bps == 10 and execucao.ordem is None
    assert (execucao.ativo, execucao.id_tese) == ("PETR4", "tese-p")
    assert execucao.custo == D("4.28")  # 12.402 × 0,0345% = 4,2787
    assert conta.caixa == D("1000") + D("12402.00") - D("4.28") and not conta.posicoes


def test_stop_com_slippage_nao_passa_da_minima_do_pregao():
    conta = _com_petr4(stop=D("20.61"))
    execucao, _ = _gatilho(conta, P[16])
    assert execucao is not None and execucao.preco == D("20.60")  # 20,589 → limitado à mínima


def test_alvo_no_pregao_ao_preco_do_alvo_sem_slippage():
    conta = _com_petr4(stop=D("19"), alvo=D("21"))
    execucao, _ = _gatilho(conta, P[16])
    assert execucao is not None
    assert (execucao.motivo_saida, execucao.preco, execucao.slippage_bps) == ("alvo", D("21.00"), 0)
    assert execucao.resultado == D("12600.00") - execucao.custo - 600 * D("20.40")


def test_gap_alem_do_stop_executa_na_abertura_com_taxa_de_leilao():
    conta = _com_petr4(stop=D("20.90"))
    execucao, _ = _gatilho(conta, P[16])
    assert execucao is not None
    assert (execucao.preco, execucao.tipo_custo) == (D("20.80"), "leilao")  # 20,83 × 0,999 = 20,809


def test_saida_no_pregao_da_entrada_e_day_trade():
    conta = _com_petr4(aberta_em=P[16], stop=D("20.70"))
    execucao, _ = _gatilho(conta, P[16])
    assert execucao is not None
    assert (execucao.day_trade, execucao.tipo_custo) == (True, "vista_day_trade")
    assert execucao.custo == D("3.10")  # 12.402 × 0,025% = 3,1005


def test_gatilho_respeita_a_participacao_e_devolve_a_sobra():
    conta = Conta.nova(D("0"))
    conta.posicoes["VALE3"] = Posicao("VALE3", 800, D("40"), "acao", "t", P[2], 5, Gatilhos(stop=D("39.10")))
    execucao, resta = _gatilho(conta, P[20], "VALE3")  # mínima de VALE3 no pregão 20 = 39,00
    assert execucao is not None and (execucao.quantidade, resta) == (500, 300)
    assert execucao.motivo_parcial == "participação: até 500 de 5000 negociadas; 300 ficam agendadas"
    assert conta.posicoes["VALE3"].quantidade == 300


def test_saida_agendada_vende_na_abertura_com_slippage():
    conta = _com_petr4()
    saida = Saida("PETR4", "tese-p", "prazo", P[15])
    execucao = executar_saida(saida, b.painel().em(P[16]), conta, CFG)
    assert isinstance(execucao, Execucao)
    assert (execucao.preco, execucao.motivo_saida, execucao.tipo_custo) == (D("20.80"), "prazo", "leilao")
    assert not conta.posicoes


def test_saida_agendada_sem_negocio_e_adiada():
    conta = Conta.nova(D("0"))
    conta.posicoes["VALE3"] = Posicao("VALE3", 100, D("40"), "acao", "t", P[2], 5)
    saida = Saida("VALE3", "t", "prazo", P[9])
    adiada = executar_saida(saida, b.painel().em(b.SEM_NEGOCIO_VALE3), conta, CFG)
    assert adiada == SaidaAdiada(saida, f"VALE3 sem negócio em {b.SEM_NEGOCIO_VALE3}")
    assert conta.posicoes["VALE3"].quantidade == 100


def test_saida_agendada_sem_posicao_e_no_proprio_pregao():
    assert executar_saida(Saida("PETR4", "t", "prazo", P[15]), b.painel().em(P[16]), Conta.nova(D(0)), CFG) is None
    with pytest.raises(ValueError, match="pregão seguinte"):
        executar_saida(Saida("PETR4", "t", "prazo", P[16]), b.painel().em(P[16]), _com_petr4(), CFG)


def test_liquidacao_de_deslistado_sem_custo():
    conta = _com_petr4()
    execucao = liquidar_deslistado(conta.posicoes["PETR4"], D("4.50"), P[47], conta)
    assert (execucao.preco, execucao.custo, execucao.tipo_custo, execucao.abertura) == (D("4.50"), 0, None, None)
    assert execucao.motivo_saida == "deslistagem" and execucao.resultado == D("2700.00") - 600 * D("20.40")
    assert conta.caixa == D("3700.00") and not conta.posicoes


# --- sem fracionário: o resto abaixo do lote sai junto numa saída da posição inteira -------------------------------
CFG_SEM_FRACIONARIO = CFG.model_copy(update={"lote": CFG.lote.model_copy(update={"fracionario": False})})


def test_sem_fracionario_resto_de_evento_abaixo_do_lote_vende_na_saida():
    """300 → 30 num grupamento 10:1: com lote mínimo 100 o resto nunca venderia; sai inteiro no fracionário."""
    conta = _com_petr4(quantidade=30)
    saida = Saida("PETR4", "tese-p", "prazo", P[15])
    execucao = executar_saida(saida, b.painel().em(P[16]), conta, CFG_SEM_FRACIONARIO)
    assert isinstance(execucao, Execucao) and execucao.quantidade == 30 and execucao.motivo_parcial is None
    assert not conta.posicoes


def test_sem_fracionario_fechamento_de_posicao_abaixo_do_lote_executa():
    conta = _com_petr4(quantidade=30)
    ordem = b.ordem("PETR4", P[15], acao="fechar")
    resultado = executar(Fechamento(ordem, 30), b.painel().em(P[16]), conta, CFG_SEM_FRACIONARIO)
    assert isinstance(resultado, Execucao) and resultado.quantidade == 30 and not conta.posicoes


def test_sem_fracionario_teto_corta_os_lotes_e_o_resto_vai_junto():
    """VALE3 no pregão 20: 5.000 negociadas, teto 500. 550 saem inteiras (500 + 50 no fracionário); de 850 saem
    550 e os 300 lotes inteiros que passam do teto ficam agendados."""
    conta = Conta.nova(D("0"))
    conta.posicoes["VALE3"] = Posicao("VALE3", 550, D("40"), "acao", "t", P[2], 5)
    inteira = executar_saida(Saida("VALE3", "t", "prazo", P[19]), b.painel().em(P[20]), conta, CFG_SEM_FRACIONARIO)
    assert isinstance(inteira, Execucao) and inteira.quantidade == 550 and inteira.motivo_parcial is None
    conta.posicoes["VALE3"] = Posicao("VALE3", 850, D("40"), "acao", "t", P[2], 5)
    parcial = executar_saida(Saida("VALE3", "t", "prazo", P[19]), b.painel().em(P[20]), conta, CFG_SEM_FRACIONARIO)
    assert isinstance(parcial, Execucao) and parcial.quantidade == 550
    assert parcial.motivo_parcial == "participação: até 500 de 5000 negociadas; 300 ficam agendadas"
    assert conta.posicoes["VALE3"].quantidade == 300


def test_sem_fracionario_gatilho_vende_o_resto_junto_e_devolve_os_lotes_cortados():
    conta = Conta.nova(D("0"))
    conta.posicoes["VALE3"] = Posicao("VALE3", 830, D("40"), "acao", "t", P[2], 5, Gatilhos(stop=D("39.10")))
    posicao = conta.posicoes["VALE3"]
    visao = b.painel().em(P[20])
    barra = visao.barra("VALE3")
    assert barra is not None
    disparo = verificar(posicao.gatilhos, barra, alta=True, entrou_no_pregao=False)
    assert disparo is not None
    execucao, resta = executar_gatilho(posicao, disparo, barra, visao, conta, CFG_SEM_FRACIONARIO)
    assert execucao is not None and (execucao.quantidade, resta) == (530, 300)
