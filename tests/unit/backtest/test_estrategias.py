"""Estratégias de referência: as Ordens que cada uma decide no mercado de brinquedo (Tarefa 7)."""

from __future__ import annotations

from datetime import date
from decimal import Decimal

import polars as pl
import pytest
from fixtures import mercado_brinquedo as b

from mercado.backtest.conta import ZERO, Conta
from mercado.backtest.estrategias import (
    Aleatoria,
    BuyHold,
    Cdi,
    EstrategiaDesconhecida,
    Momentum,
    VendaCoberta,
    criar_estrategia,
    nome_estrategia,
)
from mercado.backtest.estrategias.base import abaixo, acima
from mercado.backtest.estrategias.config import cfg_do_motor, cfg_estrategias_padrao
from mercado.backtest.estrategias.momentum import FOLGA_INICIO_PREGOES
from mercado.backtest.estruturas import Estrutura, Perna
from mercado.backtest.ordens import Gatilhos, Ordem
from mercado.backtest.painel import SerieOpcao

P = b.PREGOES
CFG = cfg_estrategias_padrao()


def _conta(*posicoes: tuple[str, int]) -> Conta:
    conta = Conta.nova(b.CAPITAL)
    for ativo, quantidade in posicoes:
        conta.comprar(
            ativo,
            quantidade,
            Decimal("1.00"),
            ZERO,
            classe="acao",
            id_tese=f"tese-{ativo}",
            aberta_em=P[0],
            conviccao=5,
            gatilhos=Gatilhos(),
        )
    return conta


def _momentum(janela: int = 10, n: int = 2) -> Momentum:
    return Momentum(CFG.momentum.model_copy(update={"janela_pregoes": janela, "n": n}))


def _venda_coberta(**campos: object) -> VendaCoberta:
    return VendaCoberta(
        CFG.venda_coberta.model_copy(update={"objeto": "PETR4", "pregoes_minimos": 5, **campos}),
        lote_opcoes=cfg_do_motor(CFG.venda_coberta).opcoes.lote,
    )


def _resumo(ordens: list[Ordem]) -> list[tuple[str, str, str, tuple[str, ...]]]:
    return [(o.acao, o.instrumento, o.ativo, o.series) for o in ordens]


# --- buy & hold e CDI -------------------------------------------------------------------------------------------------


def test_buy_and_hold_compra_o_etf_sem_stop_enquanto_nao_tem_a_posicao():
    estrategia = BuyHold(CFG.bh_bova11)
    painel = b.painel()
    (ordem,) = estrategia.decidir(painel.em(P[0]), _conta())
    assert _resumo([ordem]) == [("abrir", "acao", "BOVA11", ())]
    assert (ordem.data_decisao, ordem.stop, ordem.alvo, ordem.prazo_pregoes, ordem.conviccao) == (
        P[0],
        None,
        None,
        None,
        5,
    )
    assert estrategia.decidir(painel.em(P[1]), _conta()) != []  # a compra não executou: repete
    assert estrategia.decidir(painel.em(P[2]), _conta(("BOVA11", 100))) == []


def test_cdi_nunca_decide_nada():
    estrategia, cfg = criar_estrategia("cdi", CFG)
    assert isinstance(estrategia, Cdi) and cfg.risco.exigir_stop is False  # configuração de benchmark
    painel = b.painel()
    assert all(estrategia.decidir(painel.em(t), _conta()) == [] for t in P[:5])


# --- momentum ---------------------------------------------------------------------------------------------------------


def test_momentum_sem_historico_para_a_janela_nao_rebalanceia():
    assert _momentum(janela=10).decidir(b.painel().em(P[0]), _conta()) == []


def test_momentum_compra_o_top_n_no_primeiro_pregao_do_mes_com_stop():
    fevereiro = P.index(date(2012, 2, 1))
    estrategia = _momentum(janela=10, n=2)
    painel = b.painel()
    assert estrategia.decidir(painel.em(P[0]), _conta()) == []  # janeiro: sem histórico
    assert estrategia.decidir(painel.em(P[fevereiro - 1]), _conta()) == []  # janeiro já foi decidido
    ordens = estrategia.decidir(painel.em(P[fevereiro]), _conta())
    inicio = fevereiro - 10

    def retorno(ticker: str) -> Decimal:
        return b.fechamento(ticker, fevereiro) / b.fechamento(ticker, inicio) - 1

    # BBDC4 (+3,2%) e PETR4 (+2,4%); VALE3 e OGXP3 caem; BOVA11 (ETF) fica de fora.
    assert retorno("BBDC4") > retorno("PETR4") > 0 > retorno("VALE3")
    assert _resumo(ordens) == [("abrir", "acao", "BBDC4", ()), ("abrir", "acao", "PETR4", ())]
    assert [o.stop for o in ordens] == [
        abaixo(b.fechamento("BBDC4", fevereiro), Decimal("0.10")),
        abaixo(b.fechamento("PETR4", fevereiro), Decimal("0.10")),
    ]
    assert all(o.conviccao == CFG.momentum.conviccao for o in ordens)
    assert estrategia.decidir(painel.em(P[fevereiro + 1]), _conta()) == []  # um rebalanceamento por mês


def test_momentum_ajusta_o_desdobramento_e_fecha_o_que_saiu_do_top():
    marco = P.index(date(2012, 3, 1))
    assert marco - 10 < b.DATA_EX_DESDOBRAMENTO <= marco  # o desdobramento 1:2 de BBDC4 cai na janela
    estrategia = _momentum(janela=10, n=1)
    painel = b.painel()
    ranking = estrategia.ranking(painel.em(P[marco]))
    assert ranking is not None
    retornos = {ticker: retorno for retorno, ticker in ranking}
    # Sem o ajuste, BBDC4 cairia ~48% (33,10 -> 17,05); com a razão 2, sobe.
    esperado = b.fechamento("BBDC4", marco) * 2 / b.fechamento("BBDC4", marco - 10) - 1
    assert retornos["BBDC4"] == esperado and esperado > 0
    assert set(retornos) == {"BBDC4", "PETR4"}  # Universo de março sem VALE3/OGXP3; BOVA11 é ETF
    ordens = estrategia.decidir(painel.em(P[marco]), _conta(("PETR4", 100), ("BBDC4", 100)))
    assert _resumo(ordens) == [("fechar", "acao", "PETR4", ())]
    assert ordens[0].id_tese == "tese-PETR4"  # fecha a Tese que está na Conta


# --- venda coberta ----------------------------------------------------------------------------------------------------


def test_venda_coberta_compra_o_objeto_sem_ele_na_carteira():
    (ordem,) = _venda_coberta().decidir(b.painel().em(P[0]), _conta())
    assert _resumo([ordem]) == [("abrir", "acao", "PETR4", ())]
    assert ordem.stop is None


def test_venda_coberta_vende_a_call_fora_do_dinheiro_de_menor_strike_com_negocio():
    painel = b.painel()
    estrategia = _venda_coberta()
    # Pregão 0: PETR4 a 20,00, piso 20,40: PETRC21 negocia nos pares -> strike 21.
    (ordem,) = estrategia.decidir(painel.em(P[0]), _conta(("PETR4", 1000)))
    assert _resumo([ordem]) == [("abrir", "venda_coberta", "PETR4", ("PETRC21",))]
    assert ordem.id_tese == f"venda_coberta-{P[0].isoformat()}"
    # Pregão 1: PETRC21 sem negócio -> PETRC22.
    (ordem,) = estrategia.decidir(painel.em(P[1]), _conta(("PETR4", 1000)))
    assert ordem.series == ("PETRC22",)


def test_venda_coberta_respeita_o_otm_minimo_e_os_pregoes_ate_o_vencimento():
    painel = b.painel()
    # Com 8% fora do dinheiro (piso 21,60), sobra só a PETRC22.
    assert _venda_coberta(otm_min=Decimal("0.08")).escolher_call(painel.em(P[0])).ticker == "PETRC22"  # type: ignore[union-attr]
    # Perto do vencimento (pregão 50, 3 pregões antes do 53) não há vencimento seguinte no brinquedo.
    assert _venda_coberta().decidir(painel.em(P[50]), _conta(("PETR4", 1000))) == []


def test_venda_coberta_nada_com_a_estrutura_aberta_e_fecha_a_sobra_abaixo_do_lote():
    painel = b.painel()
    conta = _conta(("PETR4", 1000))
    serie = SerieOpcao("PETRC22", b.VENCIMENTO, "PETR4", "call", "americana", Decimal(22))
    conta.estruturas["vc"] = Estrutura(
        id_tese="vc",
        instrumento="venda_coberta",
        objeto="PETR4",
        pernas=(Perna(serie, -1, Decimal("0.40")),),
        quantidade=1000,
        aberta_em=P[0],
        conviccao=5,
    )
    estrategia = _venda_coberta()
    assert estrategia.decidir(painel.em(P[2]), conta) == []
    (ordem,) = estrategia.decidir(painel.em(P[3]), _conta(("PETR4", 63)))
    assert _resumo([ordem]) == [("fechar", "acao", "PETR4", ())] and ordem.id_tese == "tese-PETR4"


def test_venda_coberta_nao_propoe_call_se_o_objeto_nao_tem_opcoes_no_universo():
    tabelas = b.quadros()
    tabelas["universo"] = tabelas["universo"].with_columns(objeto_opcoes=pl.lit(False))
    painel = b.painel(tabelas)
    visao = painel.em(P[0])
    assert visao.series_negociadas("PETR4") != ()  # as séries estão no painel
    assert _venda_coberta().decidir(visao, _conta(("PETR4", 1000))) == []


# --- aleatória --------------------------------------------------------------------------------------------------------


def _sorteios(semente: int, pregoes: int = 30) -> list[Ordem]:
    estrategia = Aleatoria(CFG.aleatoria, semente)
    painel = b.painel()
    ordens = []
    for t in P[:pregoes]:
        ordens += estrategia.decidir(painel.em(t), _conta())
    return ordens


def test_aleatoria_e_deterministica_pela_semente():
    assert _sorteios(7) == _sorteios(7)
    assert _sorteios(7) != _sorteios(8)


def test_aleatoria_sorteia_ordens_validas():
    cfg = CFG.aleatoria
    ordens = _sorteios(3, pregoes=60)
    assert len(ordens) > 5
    for o in ordens:
        i = P.index(o.data_decisao)
        fechamento = b.fechamento(o.ativo, i)
        assert o.acao == "abrir" and o.instrumento == "acao"
        assert o.ativo in b.UNIVERSO_POR_MES[date(2012, o.data_decisao.month, 1)]
        assert o.stop is not None and o.alvo is not None and o.prazo_pregoes is not None
        assert abaixo(fechamento, cfg.stop_max) <= o.stop <= abaixo(fechamento, cfg.stop_min)
        assert acima(fechamento, cfg.alvo_min) <= o.alvo <= acima(fechamento, cfg.alvo_max)
        assert cfg.prazo_min_pregoes <= o.prazo_pregoes <= cfg.prazo_max_pregoes
        assert o.id_tese.startswith("aleatoria-3-")


def test_aleatoria_nao_abre_alem_do_maximo_de_posicoes_nem_repete_ativo():
    cfg = CFG.aleatoria.model_copy(update={"abrir": Decimal("1"), "max_posicoes": 2})
    estrategia = Aleatoria(cfg, 1)
    painel = b.painel()
    assert estrategia.decidir(painel.em(P[0]), _conta(("PETR4", 100), ("VALE3", 100))) == []
    (ordem,) = estrategia.decidir(painel.em(P[1]), _conta(("PETR4", 100)))
    assert ordem.ativo != "PETR4"


def test_criar_estrategia_valida_nome_e_semente():
    with pytest.raises(EstrategiaDesconhecida):
        nome_estrategia("martingale")
    assert nome_estrategia("cdi") == "cdi"
    with pytest.raises(ValueError, match="semente"):
        criar_estrategia("aleatoria", CFG)
    with pytest.raises(ValueError, match="semente"):
        criar_estrategia("bh_bova11", CFG, semente=1)
    estrategia, cfg = criar_estrategia("aleatoria", CFG, semente=4)
    assert isinstance(estrategia, Aleatoria) and estrategia.semente == 4
    assert cfg.risco.exigir_stop is True  # Regras de risco do analista (RF-30)
    momentum, _ = criar_estrategia("momentum", CFG)
    assert momentum.historico_dias == CFG.momentum.historico_dias and momentum.opcoes_de == ()
    vc, _ = criar_estrategia("venda_coberta", CFG)
    assert vc.opcoes_de == ("BOVA11",)


def test_momentum_aceita_fechamento_pouco_antes_do_inicio_mas_nao_o_velho():
    """Sem negócio no início da janela vale o último fechamento até ele, só se no máximo `FOLGA_INICIO_PREGOES`
    pregões antes (um ativo ilíquido não ganha uma janela mais longa)."""
    fevereiro = P.index(date(2012, 2, 1))
    inicio = fevereiro - 10

    def ranking_sem_petr4(de: int, ate: int) -> set[str]:
        tabelas = b.quadros()
        fora = (pl.col("ticker") == "PETR4") & pl.col("data").is_between(P[de], P[ate])
        tabelas["precos"] = tabelas["precos"].filter(~fora)
        ranking = _momentum(janela=10).ranking(b.painel(tabelas).em(P[fevereiro]))
        assert ranking is not None
        return {ticker for _, ticker in ranking}

    assert "PETR4" in ranking_sem_petr4(inicio - FOLGA_INICIO_PREGOES + 1, inicio)  # o fechamento da folga vale
    assert "PETR4" not in ranking_sem_petr4(inicio - FOLGA_INICIO_PREGOES, inicio)  # mais velho que a folga


def test_sanidade_recusa_mais_sementes_na_sensibilidade_que_nas_vigentes():
    """As sementes da sensibilidade são um prefixo das vigentes: cada uma precisa do par com os custos vigentes."""
    from mercado.backtest.estrategias.config import CfgSanidade

    bruto = CFG.sanidade.model_dump(by_alias=True)
    assert (
        CfgSanidade.model_validate({**bruto, "sementes_sensibilidade": bruto["sementes"]}).sementes == bruto["sementes"]
    )
    with pytest.raises(ValueError, match="sementes_sensibilidade"):
        CfgSanidade.model_validate({**bruto, "sementes_sensibilidade": bruto["sementes"] + 1})
