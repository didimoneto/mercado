"""Rodada de opções no mercado de brinquedo (Tarefa 5.0): uma estrutura de cada tipo até o vencimento, contra os
valores calculados à mão em `fixtures/mercado_brinquedo/esperado.py` (contas no LEIAME, "Opções"), com as invariantes
conferidas em todo pregão: nenhuma opção vendida sem cobertura, opção sem negócio nunca negociada fora do
vencimento, caixa e patrimônio fechando."""

from __future__ import annotations

from collections import defaultdict
from decimal import Decimal
from pathlib import Path

import pytest
from fixtures import mercado_brinquedo as b
from fixtures.mercado_brinquedo import esperado as e

from mercado.backtest.config import cfg_backtest_padrao
from mercado.backtest.estruturas import verificar_cobertura
from mercado.backtest.motor import Motor
from mercado.backtest.painel import chave_opcao
from mercado.backtest.resultado import ResultadoRodada
from mercado.backtest.rodada import PedidoRodada, executar_rodada

P = b.PREGOES
CFG = cfg_backtest_padrao()


@pytest.fixture(scope="module")
def rodada() -> ResultadoRodada:
    return Motor.novo(b.painel(), CFG).rodar(b.ordens_opcoes())


def test_nenhuma_ordem_recusada_nem_perdida(rodada: ResultadoRodada):
    assert not rodada.recusadas and not rodada.nao_executadas


def test_execucoes_calculadas_a_mao(rodada: ResultadoRodada):
    obtidas = [(P.index(x.data), x.id_tese, x.ativo, x.lado, x.quantidade, x.preco, x.custo) for x in rodada.execucoes]
    assert obtidas == e.OPCOES_EXECUCOES


def test_desfechos_no_vencimento(rodada: ResultadoRodada):
    desfechos = {f.estrutura.id_tese: [d for _, _, d in f.desfechos] for f in rodada.fatos_opcoes}
    assert desfechos == e.OPCOES_DESFECHOS
    assert all(P.index(f.estrutura.vencimento) == e.V for f in rodada.fatos_opcoes)
    assert rodada.conta.estruturas == {}
    assert rodada.conta.posicoes["PETR4"].quantidade == e.OPCOES_PETR4_FINAL


def test_caixa_em_todo_pregao_fecha_com_as_execucoes_o_cdi_e_o_ir(rodada: ResultadoRodada):
    debitos: dict[int, Decimal] = defaultdict(Decimal)
    for pagamento in rodada.pagamentos_ir:
        debitos[P.index(pagamento.data)] += pagamento.pago
    assert [dia.caixa for dia in rodada.patrimonio] == e.caixa_opcoes(debitos)
    for dia in rodada.patrimonio:
        assert dia.patrimonio == dia.caixa + dia.valor_posicoes


def test_premio_no_objeto_no_exercicio(rodada: ResultadoRodada):
    """Venda coberta exercida: o resultado da venda das ações leva o prêmio recebido; a perna sai com resultado zero."""
    perna, entrega = [x for x in rodada.execucoes if x.id_tese == "vc" and P.index(x.data) == e.V]
    (venda_da_call,) = [x for x in rodada.execucoes if x.id_tese == "vc" and P.index(x.data) == 5]
    assert perna.resultado == 0 and perna.motivo_saida == "exercicio"
    premio = venda_da_call.financeiro - venda_da_call.custo
    custo_medio_na_venda = (entrega.financeiro - entrega.custo + premio - entrega.resultado) / entrega.quantidade
    assert premio == Decimal("351.00") - Decimal("0.47")
    assert custo_medio_na_venda > 0 and entrega.motivo_saida == "exercicio"


def test_invariantes_em_todo_pregao():
    """Avançando pregão a pregão: cobertura (ações e caixa reservado), nenhuma perna vendida fora de estrutura
    coberta e nenhuma opção negociada em pregão sem negócio na série (só o vencimento resolve sem negócio)."""
    painel = b.painel()
    motor = Motor.novo(painel, CFG)
    ordens = b.ordens_opcoes()
    vistas = 0
    for t in P:
        motor.processar_ate_fechamento(t)
        verificar_cobertura(motor.conta)
        for estrutura in motor.conta.estruturas.values():
            vendidas = [p for p in estrutura.pernas if not p.comprada]
            if vendidas:
                assert estrutura.instrumento in ("venda_coberta", "put_coberta", "trava_alta", "trava_baixa")
            if estrutura.instrumento == "venda_coberta":
                assert motor.conta.posicoes["PETR4"].quantidade >= estrutura.quantidade
            if estrutura.instrumento == "put_coberta":
                assert motor.conta.caixa >= estrutura.quantidade * estrutura.pernas[0].serie.strike
            vistas += 1
        motor.receber_ordens(t, [o for o in ordens if o.data_decisao == t])
    assert vistas > 0
    for x in motor.execucoes:
        if x.classe != "opcao":
            continue
        if x.abertura is None:  # fora do leilão: só no vencimento
            assert P.index(x.data) == e.V
            continue
        barra = b.painel().em(x.data).barra(chave_opcao(x.ativo, b.VENCIMENTO))
        assert barra is not None and barra.negocios > 0


def test_rodada_pela_base_em_disco_da_o_mesmo_resultado(tmp_path: Path, rodada: ResultadoRodada):
    """O caminho de produção (`BaseEm` → `painel_da_base`, opções e vol implícita lidas da base) dá a mesma Rodada."""
    pela_base = executar_rodada(
        b.ordens_opcoes(), PedidoRodada("treino"), CFG, cfg_dados=b.gravar_base(tmp_path), calendario=b.CALENDARIO
    )
    assert pela_base.execucoes == rodada.execucoes
    assert pela_base.patrimonio == rodada.patrimonio
    assert pela_base.fatos_opcoes == rodada.fatos_opcoes
    assert pela_base.marcacoes_por_modelo == rodada.marcacoes_por_modelo > 0


def test_reprodutivel(rodada: ResultadoRodada):
    de_novo = Motor.novo(b.painel(), CFG).rodar(b.ordens_opcoes())
    assert (de_novo.execucoes, de_novo.patrimonio, de_novo.eventos) == (
        rodada.execucoes,
        rodada.patrimonio,
        rodada.eventos,
    )


@pytest.mark.parametrize("corte", [12, 40, 53])
def test_futuro_adulterado_nao_muda_o_passado(corte: int, rodada: ResultadoRodada):
    t = P[corte]
    suja = Motor.novo(b.painel(b.adulterar(b.quadros(), depois_de=t)), CFG).rodar(b.ordens_opcoes(), fim=t)
    assert suja.patrimonio == rodada.patrimonio[: corte + 1]
    assert suja.execucoes == tuple(x for x in rodada.execucoes if x.data <= t)
