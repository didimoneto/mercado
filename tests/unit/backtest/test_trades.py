"""Trades e qualidade da Tese a partir de execuções e posições sintéticas, com o valor calculado à mão
(`backtest.trades`)."""

from __future__ import annotations

import copy
from dataclasses import replace
from datetime import date, timedelta
from decimal import Decimal

import pytest
from fixtures import mercado_brinquedo as b

from mercado.backtest.conta import Fracionamento
from mercado.backtest.eventos import AjusteCorporativo, Credito
from mercado.backtest.execucao import EntregaExercicio, Execucao, MotivoSaida
from mercado.backtest.ordens import Gatilhos
from mercado.backtest.resultado import PosicaoDia
from mercado.backtest.trades import MOTIVO_EVENTO_CORPORATIVO, montar_trades

P = [date(2012, 1, 2) + timedelta(days=i) for i in range(10)]


def _x(
    i: int,
    lado: str,
    quantidade: int,
    preco: str,
    *,
    ativo: str = "PETR4",
    id_tese: str = "t1",
    custo: str = "1",
    motivo: MotivoSaida | None = None,
    classe: str = "acao",
    resultado: str | None = None,
    day_trade: bool = False,
    com_ordem: bool = True,
) -> Execucao:
    financeiro = quantidade * Decimal(preco)
    if resultado is None and lado == "venda" and classe != "opcao":
        resultado = "0"
    ordem = (
        b.ordem(ativo, P[i - 1] if i > 0 else P[0], id_tese=id_tese, tese=f"tese {id_tese}", stop=Decimal("9"))
        if com_ordem and lado == "compra" and classe != "opcao"
        else None
    )
    return Execucao(
        data=P[i],
        ativo=ativo,
        id_tese=id_tese,
        lado=lado,  # type: ignore[arg-type]
        quantidade_pedida=quantidade,
        quantidade=quantidade,
        preco=Decimal(preco),
        abertura=Decimal(preco),
        slippage_bps=Decimal(0),
        financeiro=financeiro,
        custo=Decimal(custo),
        tipo_custo="leilao",
        classe=classe,  # type: ignore[arg-type]
        ordem=ordem,
        resultado=None if resultado is None else Decimal(resultado),
        motivo_saida=motivo,
        day_trade=day_trade,
    )


def _pos(i: int, quantidade: int, minima: str, maxima: str, fechamento: str, ativo: str = "PETR4") -> PosicaoDia:
    return PosicaoDia(
        P[i], ativo, "t1", "acao", None, quantidade, Decimal(10), Decimal(fechamento), Decimal(minima), Decimal(maxima)
    )


def test_trade_de_acao_pelo_alvo_com_mfe_e_mae_a_mao():
    execucoes = [_x(1, "compra", 100, "10"), _x(3, "venda", 100, "11", motivo="alvo")]
    posicoes = [_pos(1, 100, "9", "12", "10.5"), _pos(2, 100, "8", "11", "10")]
    (t,) = montar_trades(execucoes=execucoes, posicoes=posicoes, pregoes=P)
    assert (t.id_tese, t.tese, t.instrumento, t.ativo, t.pernas) == ("t1", "tese t1", "acao", "PETR4", "")
    assert (t.data_entrada, t.data_saida, t.pregoes) == (P[1], P[3], 3)
    assert (t.quantidade, t.preco_entrada, t.preco_saida) == (100, Decimal(10), Decimal(11))
    assert (t.motivo_saida, t.aberto, t.day_trade, t.alvo_antes_do_stop) == ("alvo", False, False, True)
    assert (t.pnl_bruto, t.custos, t.proventos, t.pnl_liquido) == (Decimal(100), Decimal(2), 0, Decimal(98))
    assert t.valor_entrada == Decimal(1001) and t.retorno == pytest.approx(98 / 1001)
    assert t.conviccao == 5 and t.stop == Decimal(9)  # da Ordem de abertura (convicção padrão de `b.ordem`)
    # Caminho: fluxo −1001 + 100 × máxima/mínima de cada pregão (1200/900, 1100/800) e o resultado final 98.
    assert t.mfe == pytest.approx(199 / 1001)
    assert t.mae == pytest.approx(-201 / 1001)


@pytest.mark.parametrize(
    ("motivo", "esperado"), [("stop", False), ("alvo", True), ("prazo", None), ("fechamento", None)]
)
def test_alvo_antes_do_stop_pelo_motivo_de_saida(motivo: MotivoSaida, esperado: bool | None):
    execucoes = [_x(1, "compra", 100, "10"), _x(2, "venda", 100, "9", motivo=motivo)]
    (t,) = montar_trades(execucoes=execucoes, posicoes=[_pos(1, 100, "9.5", "10.5", "10")], pregoes=P)
    assert t.alvo_antes_do_stop is esperado


def test_day_trade_so_tem_o_resultado_final():
    execucoes = [_x(1, "compra", 100, "10"), _x(1, "venda", 100, "9.50", motivo="stop", day_trade=True)]
    (t,) = montar_trades(execucoes=execucoes, posicoes=[], pregoes=P)
    assert t.day_trade and t.pregoes == 1 and t.data_saida == P[1]
    assert t.pnl_liquido == Decimal(-52)
    assert t.mfe == t.mae == pytest.approx(-52 / 1001)


def test_trade_aberto_no_fim_vale_a_marcacao_do_ultimo_fechamento():
    pregoes = P[:3]
    execucoes = [_x(1, "compra", 100, "10")]
    posicoes = [_pos(1, 100, "9", "11", "10"), _pos(2, 100, "10", "13", "12")]
    (t,) = montar_trades(execucoes=execucoes, posicoes=posicoes, pregoes=pregoes)
    assert t.aberto and t.data_saida is None and t.preco_saida is None and t.motivo_saida is None
    assert t.pnl_bruto == Decimal(200)  # 100 × 12 − 1000
    assert t.pnl_liquido == Decimal(199) and t.pregoes == 2
    assert t.mfe == pytest.approx(299 / 1001) and t.mae == pytest.approx(-101 / 1001)
    assert t.alvo_antes_do_stop is None


def test_reentrada_depois_da_saida_e_outro_trade():
    execucoes = [
        _x(1, "compra", 100, "10"),
        _x(2, "venda", 100, "11", motivo="fechamento"),
        _x(4, "compra", 100, "12", id_tese="t2"),
        _x(5, "venda", 100, "11", motivo="stop"),
    ]
    posicoes = [_pos(1, 100, "10", "11", "10"), _pos(4, 100, "11", "12", "12")]
    t1, t2 = montar_trades(execucoes=execucoes, posicoes=posicoes, pregoes=P)
    assert (t1.id_tese, t1.data_saida, t1.motivo_saida) == ("t1", P[2], "fechamento")
    assert (t2.id_tese, t2.data_entrada, t2.data_saida, t2.motivo_saida) == ("t2", P[4], P[5], "stop")


def test_saida_parcial_junta_as_execucoes_no_mesmo_trade():
    execucoes = [
        _x(1, "compra", 200, "10"),
        _x(2, "venda", 100, "11", motivo="stop"),  # cortada pela participação: o resto sai no leilão seguinte
        _x(3, "venda", 100, "12", motivo="stop"),
    ]
    posicoes = [_pos(1, 200, "10", "10", "10"), _pos(2, 100, "11", "11", "11")]
    (t,) = montar_trades(execucoes=execucoes, posicoes=posicoes, pregoes=P)
    assert (t.data_saida, t.preco_saida, t.motivo_saida) == (P[3], Decimal("11.5"), "stop")
    assert t.pnl_bruto == Decimal(300)


def test_proventos_com_data_com_na_vida_da_posicao():
    execucoes = [_x(1, "compra", 100, "10"), _x(4, "venda", 100, "10", motivo="prazo")]
    posicoes = [_pos(i, 100, "10", "10", "10") for i in (1, 2, 3)]

    def credito(data_com: date, liquido: str, ativo: str = "PETR4") -> Credito:
        return Credito(
            P[5],
            ativo,
            "dividendo",
            data_com,
            100,
            Decimal("0.1"),
            Decimal(liquido),
            Decimal(0),
            Decimal(liquido),
            False,
        )

    creditos = [
        credito(P[3], "10"),  # data-com antes da saída (vendida na abertura do pregão 4): é do trade
        credito(P[4], "20"),  # data-com no pregão da saída: a posição já tinha saído no fechamento
        credito(P[2], "40", ativo="VALE3"),
    ]
    (t,) = montar_trades(execucoes=execucoes, posicoes=posicoes, pregoes=P, creditos=creditos)
    assert t.proventos == Decimal(10)
    assert t.pnl_liquido == Decimal(-2) + Decimal(10)


def _ajuste(i: int, antes: int, depois: int, valor_fracao: str) -> AjusteCorporativo:
    frac = Fracionamento("PETR4", Decimal(2), antes, depois, Decimal("0.5"), Decimal(valor_fracao), Decimal(0))
    return AjusteCorporativo(P[i], P[i], ("desdobramento",), Gatilhos(), Gatilhos(), frac, "acao")


def test_desdobramento_com_fracao_continua_o_mesmo_trade():
    execucoes = [_x(1, "compra", 100, "10"), _x(4, "venda", 200, "5.10", motivo="fechamento")]
    posicoes = [_pos(1, 100, "10", "10", "10"), _pos(2, 100, "10", "10", "10"), _pos(3, 200, "5", "5.2", "5.1")]
    (t,) = montar_trades(execucoes=execucoes, posicoes=posicoes, pregoes=P, ajustes=[_ajuste(3, 100, 200, "2.55")])
    assert (t.quantidade, t.preco_saida, t.motivo_saida) == (100, Decimal("5.1"), "fechamento")
    assert t.pnl_bruto == Decimal(20) + Decimal("2.55")  # 200 × 5,10 − 1000 + a fração em dinheiro


def test_posicao_que_some_num_evento_sem_venda_fecha_por_evento_corporativo():
    execucoes = [_x(1, "compra", 1, "10")]
    posicoes = [_pos(1, 1, "10", "10", "10"), _pos(2, 1, "10", "10", "10")]
    (t,) = montar_trades(execucoes=execucoes, posicoes=posicoes, pregoes=P, ajustes=[_ajuste(3, 1, 0, "9.80")])
    assert (t.aberto, t.data_saida, t.motivo_saida, t.preco_saida) == (False, P[3], MOTIVO_EVENTO_CORPORATIVO, None)
    assert t.pnl_bruto == Decimal("-0.20")


def test_estrutura_com_duas_pernas_e_um_trade_pela_tese():
    def perna(i: int, ticker: str, lado: str, preco: str, resultado: str | None) -> Execucao:
        return _x(
            i,
            lado,
            100,
            preco,
            ativo=ticker,
            id_tese="trava",
            classe="opcao",
            resultado=resultado,
            custo="0.5",
            motivo=None if resultado is None else "fechamento",
        )

    execucoes = [
        perna(1, "PETRC21", "compra", "1.00", None),
        perna(1, "PETRC22", "venda", "0.40", None),
        perna(3, "PETRC21", "venda", "1.50", "49.5"),
        perna(3, "PETRC22", "compra", "0.60", "-20.5"),
    ]

    def linha(i: int, chave: str, q: int, preco: str) -> PosicaoDia:
        return PosicaoDia(
            P[i], chave, "trava", "opcao", "PETR4", q, Decimal(1), Decimal(preco), Decimal(preco), Decimal(preco)
        )

    posicoes = [
        linha(1, "PETRC21@x", 100, "1.2"),
        linha(1, "PETRC22@x", -100, "0.5"),
        linha(2, "PETRC21@x", 100, "0.8"),
        linha(2, "PETRC22@x", -100, "0.3"),
    ]
    (t,) = montar_trades(execucoes=execucoes, posicoes=posicoes, pregoes=P)
    assert (t.id_tese, t.ativo, t.pernas, t.quantidade) == ("trava", "PETR4", "PETRC21:+1;PETRC22:-1", 100)
    assert t.instrumento == "estrutura"  # sem Ordem na abertura (o teste não a passa)
    # Entrada: −(100 + 0,5) + (40 − 0,5) = −61 (débito de 0,61 por unidade); saída: 149,5 − 60,5 = 89.
    assert (t.preco_entrada, t.preco_saida, t.valor_entrada) == (Decimal("0.61"), Decimal("0.89"), Decimal(61))
    assert (t.pnl_bruto, t.custos, t.pnl_liquido) == (Decimal(30), Decimal(2), Decimal(28))
    # Caminho: −61 + (120 − 50) = 9; −61 + (80 − 30) = −11; final 28.
    assert t.mfe == pytest.approx(28 / 61) and t.mae == pytest.approx(-11 / 61)


def test_sem_pregoes_nao_ha_trades():
    assert montar_trades(execucoes=[], posicoes=[], pregoes=[]) == []


def _exercicio_da_call() -> tuple[list[Execucao], list[PosicaoDia]]:
    """Call comprada a 1,00 (×100), exercida no pregão 3 com o objeto a 23 e strike 20; ação vendida a 24 no 5."""
    execucoes = [
        _x(1, "compra", 100, "1.00", ativo="PETRC20", id_tese="call", classe="opcao", custo="0.5"),
        _x(
            3,
            "venda",
            100,
            "0",
            ativo="PETRC20",
            id_tese="call",
            classe="opcao",
            custo="0",
            resultado="0",
            motivo="exercicio",
        ),
        replace(
            _x(3, "compra", 100, "20", id_tese="call", com_ordem=False),
            entrega_exercicio=EntregaExercicio("call", Decimal(23)),
        ),
        _x(5, "venda", 100, "24", id_tese="call", motivo="fechamento"),
    ]

    def perna(i: int) -> PosicaoDia:
        return PosicaoDia(
            P[i], "PETRC20@x", "call", "opcao", "PETR4", 100, Decimal(1), Decimal(2), Decimal(2), Decimal(2)
        )

    posicoes = [perna(1), perna(2), _pos(3, 100, "23", "23", "23"), _pos(4, 100, "23", "23", "23")]
    return execucoes, posicoes


def test_entrega_de_exercicio_a_valor_economico():
    """A estrutura recebe (S − K) × q = 300 pela entrega; a ação entra a S = 23 no lugar do strike 20."""
    execucoes, posicoes = _exercicio_da_call()
    call, acao = montar_trades(execucoes=execucoes, posicoes=posicoes, pregoes=P)
    assert (call.id_tese, call.motivo_saida, call.preco_saida) == ("call", "exercicio", Decimal(3))
    assert (call.valor_entrada, call.pnl_bruto, call.pnl_liquido) == (Decimal("100.5"), Decimal(200), Decimal("199.5"))
    assert (acao.ativo, acao.instrumento, acao.tese) == ("PETR4", "acao", None)
    assert (acao.preco_entrada, acao.valor_entrada) == (Decimal(23), Decimal(2301))
    assert (acao.pnl_bruto, acao.pnl_liquido) == (Decimal(100), Decimal(98))
    caixa = sum((x.fluxo for x in execucoes), Decimal(0))
    assert call.pnl_liquido + acao.pnl_liquido == caixa  # a soma dos dois trades é o fluxo de caixa real


def test_trades_de_execucoes_copiadas_sao_iguais():
    """O valor da entrega está na execução: um resultado remontado (cópia, disco) dá os mesmos trades."""
    execucoes, posicoes = _exercicio_da_call()
    originais = montar_trades(execucoes=execucoes, posicoes=posicoes, pregoes=P)
    assert montar_trades(execucoes=copy.deepcopy(execucoes), posicoes=copy.deepcopy(posicoes), pregoes=P) == originais


def test_regras_de_trade_incompletas_nao_instanciam():
    """`_Regras` é abstrata: uma regra nova sem os métodos obrigatórios falha ao ser criada, não no meio da Rodada."""
    from mercado.backtest import trades as tr

    class _SoChave(tr._Regras):
        tipo = "teste"

        def chave(self, item):  # type: ignore[no-untyped-def]
            return "x"

    with pytest.raises(TypeError, match="abstract"):
        _SoChave()  # type: ignore[abstract]
    assert isinstance(tr._RegrasAcao(), tr._Regras)
