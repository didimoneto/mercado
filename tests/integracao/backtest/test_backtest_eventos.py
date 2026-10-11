"""Rodada no mercado de brinquedo com gatilhos, eventos corporativos, proventos e deslistagem (Tarefa 3.0), contra os
valores calculados à mão em `fixtures/mercado_brinquedo/esperado.py` (contas no LEIAME)."""

from __future__ import annotations

from decimal import Decimal
from pathlib import Path

import pytest
from fixtures import mercado_brinquedo as b
from fixtures.mercado_brinquedo import esperado as e

from mercado.backtest.config import cfg_backtest_padrao
from mercado.backtest.conta import financeiro
from mercado.backtest.execucao import Execucao
from mercado.backtest.motor import Motor
from mercado.backtest.resultado import ResultadoRodada
from mercado.backtest.rodada import PedidoRodada, executar_rodada

P = b.PREGOES
CFG = cfg_backtest_padrao()


@pytest.fixture(scope="module")
def rodada() -> ResultadoRodada:
    return Motor.novo(b.painel(), CFG).rodar(b.ordens_eventos())


def _execucoes(resultado: ResultadoRodada, ativo: str) -> list[Execucao]:
    return [x for x in resultado.execucoes if x.ativo == ativo]


def _eventos(resultado: ResultadoRodada, tipo: str, ativo: str) -> list[tuple[int, str]]:
    return [(P.index(ev.data), ev.detalhe) for ev in resultado.eventos if ev.tipo == tipo and ev.ativo == ativo]


def test_nenhuma_ordem_recusada_nem_perdida(rodada: ResultadoRodada):
    assert not rodada.recusadas and not rodada.nao_executadas


def test_contabilidade_em_todo_pregao(rodada: ResultadoRodada):
    for dia in rodada.patrimonio:
        assert dia.caixa >= 0 and dia.valor_posicoes >= 0
        assert dia.patrimonio == dia.caixa + dia.valor_posicoes
    assert all(p.quantidade > 0 for p in rodada.conta.posicoes.values())


def test_proventos_creditados_no_pagamento_para_quem_tinha_a_data_com(rodada: ResultadoRodada):
    (compra,) = _execucoes(rodada, "BBDC4")
    assert (P.index(compra.data), compra.quantidade, compra.preco, compra.custo) == (
        3,
        e.BBDC4_QUANTIDADE,
        e.BBDC4_PRECO,
        e.BBDC4_CUSTO,
    )
    creditos = [(P.index(c.data), c.tipo, c.quantidade, c.bruto, c.ir_retido, c.liquido) for c in rodada.creditos]
    assert creditos == [
        (15, "jcp", e.BBDC4_QUANTIDADE, e.JCP_BRUTO, e.JCP_IR, e.JCP_LIQUIDO),  # sem data de pagamento: no data-ex
        (25, "dividendo", e.BBDC4_QUANTIDADE, e.DIVIDENDO, Decimal(0), e.DIVIDENDO),  # no pagamento informado
        (50, "dividendo", e.BBDC4_DEPOIS_DO_DESDOBRAMENTO, e.DIVIDENDO_TARDIO, Decimal(0), e.DIVIDENDO_TARDIO),
    ]
    # O dividendo de 0,50 nasce no data-ex (pregão 15) e só entra no caixa no pagamento (pregão 25).
    direitos = _eventos(rodada, "provento_direito", "BBDC4")
    assert [dia for dia, _ in direitos] == [15, 15, 45]
    assert "liberado em 2012-03-07, depois do data-ex 2012-03-05" in direitos[2][1]
    antes, no_pagamento = rodada.patrimonio[24], rodada.patrimonio[25]
    assert antes.caixa + e.DIVIDENDO + no_pagamento.rendimento_cdi == no_pagamento.caixa
    assert rodada.conta.direitos == []


def test_subscricao_so_registrada(rodada: ResultadoRodada):
    assert [dia for dia, _ in _eventos(rodada, "subscricao_ignorada", "BBDC4")] == [21]


def test_desdobramento_preserva_patrimonio_e_ajusta_gatilhos(rodada: ResultadoRodada):
    (ajuste,) = rodada.ajustes_corporativos
    frac = ajuste.fracionamento
    assert (P.index(ajuste.data), frac.quantidade_antes, frac.quantidade_depois) == (
        40,
        e.BBDC4_QUANTIDADE,
        e.BBDC4_DEPOIS_DO_DESDOBRAMENTO,
    )
    assert frac.valor_fracao == 0
    assert ajuste.gatilhos_depois.stop == e.BBDC4_STOP_DEPOIS
    # Valor da posição no fechamento da data-com = o mesmo valor ao preço equivalente depois do desdobramento.
    data_com = b.fechamento("BBDC4", 39)
    assert frac.quantidade_antes * data_com == frac.quantidade_depois * (data_com / 2)
    # O preço do data-ex é a metade: o stop antigo (25,00) teria disparado em gap; o ajustado não dispara.
    assert not _eventos(rodada, "gatilho", "BBDC4")
    posicao = rodada.conta.posicoes["BBDC4"]
    assert posicao.quantidade == e.BBDC4_DEPOIS_DO_DESDOBRAMENTO
    assert posicao.quantidade * posicao.custo_medio == financeiro(e.BBDC4_QUANTIDADE, e.BBDC4_PRECO) + e.BBDC4_CUSTO


def test_prazo_vencido_sem_negocio_adia_a_saida(rodada: ResultadoRodada):
    compra, venda = _execucoes(rodada, "VALE3")
    assert (compra.quantidade_pedida, compra.quantidade) == (e.VALE3_DIMENSIONADA, e.VALE3_QUANTIDADE)
    assert [dia for dia, _ in _eventos(rodada, "prazo_vencido", "VALE3")] == [9]
    assert [dia for dia, _ in _eventos(rodada, "saida_adiada", "VALE3")] == [10]
    assert (P.index(venda.data), venda.preco, venda.motivo_saida, venda.tipo_custo) == (
        11,
        e.VALE3_PRECO_SAIDA,
        "prazo",
        "leilao",
    )
    assert venda.quantidade == e.VALE3_QUANTIDADE


def test_alvo_e_stop_no_mesmo_pregao_da_entrada(rodada: ResultadoRodada):
    compra, alvo, compra_dt, stop_dt = _execucoes(rodada, "PETR4")
    assert (P.index(alvo.data), alvo.preco, alvo.motivo_saida, alvo.tipo_custo) == (16, e.PETR4_ALVO, "alvo", "vista")
    assert alvo.quantidade == compra.quantidade and not alvo.day_trade
    assert (P.index(compra_dt.data), compra_dt.preco) == (21, e.PETR4_DT_COMPRA)
    assert (P.index(stop_dt.data), stop_dt.preco, stop_dt.motivo_saida) == (21, e.PETR4_DT_STOP, "stop")
    assert (stop_dt.day_trade, stop_dt.tipo_custo) == (True, "vista_day_trade")
    custo_dt = (stop_dt.financeiro * e.TAXA_DAY_TRADE_2012).quantize(Decimal("0.01"), rounding="ROUND_HALF_UP")
    assert stop_dt.custo == custo_dt


def test_deslistagem_liquida_pelo_ultimo_preco(rodada: ResultadoRodada):
    compra, liquidacao = _execucoes(rodada, "OGXP3")
    assert (P.index(liquidacao.data), liquidacao.preco, liquidacao.custo) == (47, e.OGXP3_PRECO_DESLISTAGEM, 0)
    assert liquidacao.quantidade == compra.quantidade and liquidacao.motivo_saida == "deslistagem"
    (registro,) = _eventos(rodada, "deslistagem", "OGXP3")
    assert registro[0] == 47 and "21 pregões sem negócio desde 2012-02-06" in registro[1]
    assert "OGXP3" not in rodada.conta.posicoes


def test_todo_evento_tem_motivo_na_trilha(rodada: ResultadoRodada):
    tipos = {ev.tipo for ev in rodada.eventos}
    assert {
        "gatilho",
        "prazo_vencido",
        "saida_agendada",
        "saida_adiada",
        "provento_direito",
        "provento_credito",
    } <= tipos
    assert {"evento_corporativo", "subscricao_ignorada", "deslistagem"} <= tipos
    assert all(ev.detalhe for ev in rodada.eventos)
    assert all(x.motivo_saida is not None for x in rodada.execucoes if x.lado == "venda")


def test_rodada_pela_base_em_disco_da_o_mesmo_resultado(tmp_path: Path, rodada: ResultadoRodada):
    """O caminho de produção (`BaseEm` → `painel_da_base`, proventos lidos da base) dá a mesma Rodada, com o mesmo
    calendário (o da base em disco não projeta 2012: ver o LEIAME, "Calendário")."""
    pela_base = executar_rodada(
        b.ordens_eventos(), PedidoRodada("treino"), CFG, cfg_dados=b.gravar_base(tmp_path), calendario=b.CALENDARIO
    )
    assert pela_base.patrimonio == rodada.patrimonio
    assert pela_base.creditos == rodada.creditos
    assert pela_base.ajustes_corporativos == rodada.ajustes_corporativos
    assert pela_base.execucoes == rodada.execucoes
    assert pela_base.pagamentos_ir == rodada.pagamentos_ir


def test_compra_decidida_na_data_com_do_desdobramento_e_cancelada():
    """A Rodada do brinquedo com a compra de BBDC4 decidida na data-com do 1:2 (pregão 39) em vez do pregão 2: a oferta
    é cancelada no data-ex (40), sem compra a preço de antes, sem stop espúrio e sem day trade; o resto segue."""
    extra = b.ordem("BBDC4", P[39], stop=Decimal("30.00"))
    ordens = [o for o in b.ordens_eventos() if o.ativo != "BBDC4"] + [extra]
    resultado = Motor.novo(b.painel(), CFG).rodar(ordens)
    (nao,) = resultado.nao_executadas
    assert (nao.ordem, P.index(nao.data)) == (extra, 40)
    assert nao.motivo.startswith("evento corporativo no pregão de execução: desdobramento com data-ex")
    assert not _execucoes(resultado, "BBDC4") and not _eventos(resultado, "gatilho", "BBDC4")
    assert not any(x.day_trade for x in resultado.execucoes if x.ativo != "PETR4")
    assert {x.ativo for x in resultado.execucoes} == {"VALE3", "OGXP3", "PETR4"} and not resultado.recusadas
