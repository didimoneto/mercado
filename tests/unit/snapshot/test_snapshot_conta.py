"""`ContaView` (`snapshot.conta`): a Conta em D, somente leitura, com P&L, dias em aberto e margens das Regras."""

from __future__ import annotations

import dataclasses
from datetime import date
from decimal import Decimal

import pytest
from fixtures import mercado_brinquedo as b

from mercado.backtest.config import cfg_backtest_padrao
from mercado.backtest.conta import Conta
from mercado.backtest.estruturas import Estrutura, Perna
from mercado.backtest.ordens import Gatilhos
from mercado.backtest.painel import SerieOpcao
from mercado.backtest.risco import risco_da_operacao
from mercado.snapshot.conta import ContaView, PrecoAusente, conta_view
from mercado.snapshot.isolado import teses_de_abertura

D = Decimal
PREGOES = (date(2012, 3, 1), date(2012, 3, 2), date(2012, 3, 5), date(2012, 3, 6), date(2012, 3, 7))
HOJE = PREGOES[-1]
CALL = SerieOpcao("PETRC21", date(2012, 3, 19), "PETR4", "call", "americana", D("21"))


def _conta() -> Conta:
    conta = Conta.nova(D("100000"))
    conta.comprar(
        "PETR4",
        1000,
        D("20.00"),
        D("10.00"),
        classe="acao",
        id_tese="t-petr",
        aberta_em=PREGOES[1],
        conviccao=4,
        gatilhos=Gatilhos(stop=D("19.00"), alvo=D("23.00"), prazo_pregoes=20),
    )
    conta.debitar(D("500.00"))
    conta.estruturas["t-call"] = Estrutura(
        id_tese="t-call",
        instrumento="call",
        objeto="PETR4",
        pernas=(Perna(CALL, 1, D("0.50")),),
        quantidade=1000,
        aberta_em=PREGOES[3],
        conviccao=3,
        gatilhos=Gatilhos(stop=D("19.50"), referencia_gatilho="objeto"),
    )
    return conta


def test_posicoes_resultado_e_dias():
    precos = {"PETR4": D("21.00"), CALL.chave: D("0.80")}
    v = conta_view(_conta(), HOJE, precos, cfg_backtest_padrao(), pregoes=PREGOES, teses={"t-petr": "alta do petróleo"})
    assert [p.id_posicao for p in v.posicoes] == ["t-call", "t-petr"]
    call, petr = v.posicoes
    assert petr.custo == D("20010.00") and petr.valor == D("21000.00")
    assert petr.resultado == D("990.00")
    assert petr.resultado_pct == pytest.approx(D("990") / D("20010"))
    assert petr.dias_em_aberto == 4  # 02/03 a 07/03, os dois inclusive
    assert (petr.stop, petr.alvo, petr.prazo_pregoes, petr.conviccao) == (D("19.00"), D("23.00"), 20, 4)
    assert petr.tese == "alta do petróleo" and petr.vencimento is None
    assert call.pernas == ("+PETRC21",) and call.custo == D("500.00") and call.valor == D("800.00")
    assert call.preco == D("0.80") and call.dias_em_aberto == 2 and call.vencimento == date(2012, 3, 19)
    assert call.tese is None


def test_quadro_de_risco_pelas_regras():
    cfg = cfg_backtest_padrao()
    precos = {"PETR4": D("21.00"), CALL.chave: D("0.80")}
    r = conta_view(_conta(), HOJE, precos, cfg, pregoes=PREGOES).risco
    caixa = D("100000") - D("20010.00") - D("500.00")
    patrimonio = caixa + D("21000") + D("800")
    assert r.caixa == caixa and r.patrimonio == patrimonio
    assert r.exposicao_bruta == D("21000")
    assert r.margem_exposicao == patrimonio * cfg.risco.exposicao_bruta_max - D("21000")
    assert r.teto_ativo == patrimonio * cfg.risco.teto_ativo
    assert r.premios_investidos == D("800")
    assert r.margem_premios == patrimonio * cfg.risco.teto_premio_opcoes - D("800")
    assert r.risco_por_operacao == patrimonio * cfg.risco.risco_por_operacao
    assert r.instrumentos_permitidos == tuple(cfg.risco.instrumentos_permitidos)
    assert r.exigir_stop is True


def test_risco_por_operacao_usa_o_fator_da_conviccao_maxima():
    cfg = cfg_backtest_padrao()
    cfg = cfg.model_copy(
        update={
            "risco": cfg.risco.model_copy(
                update={"fator_conviccao": (D("0.1"), D("0.2"), D("0.3"), D("0.4"), D("0.6"))}
            )
        }
    )
    precos = {"PETR4": D("21.00"), CALL.chave: D("0.80")}
    r = conta_view(_conta(), HOJE, precos, cfg, pregoes=PREGOES).risco
    assert r.risco_por_operacao == risco_da_operacao(r.patrimonio, 5, cfg)
    assert r.risco_por_operacao == r.patrimonio * cfg.risco.risco_por_operacao * D("0.6")
    assert r.fatores_conviccao[-1] == D("0.6")


def test_conta_vazia_tem_so_o_capital():
    cfg = cfg_backtest_padrao()
    v = ContaView.vazia(HOJE, cfg)
    assert v.posicoes == ()
    assert v.risco.patrimonio == cfg.capital_inicial == v.risco.caixa_livre
    assert v.risco.exposicao_bruta == 0


def test_visao_e_imutavel():
    v = ContaView.vazia(HOJE, cfg_backtest_padrao())
    with pytest.raises(dataclasses.FrozenInstanceError):
        v.d = PREGOES[0]  # type: ignore[misc]


def test_preco_ausente_e_erro_claro():
    with pytest.raises(PrecoAusente, match="PETR4"):
        conta_view(_conta(), HOJE, {CALL.chave: D("0.80")}, cfg_backtest_padrao(), pregoes=PREGOES)


def test_teses_de_abertura_pela_ordem_decidida_antes_da_abertura():
    ordens = [
        b.ordem("PETR4", PREGOES[0], id_tese="t-petr", tese="primeira, recusada"),
        b.ordem("PETR4", PREGOES[0], id_tese="t-petr", tese="a que abriu"),
        b.ordem("PETR4", PREGOES[1], id_tese="t-petr", tese="decidida depois da abertura"),
        b.ordem("PETR4", PREGOES[0], id_tese="t-petr", acao="fechar", tese="fechar não é a Tese"),
        b.ordem("VALE3", PREGOES[0], id_tese="t-vale", tese="Tese sem posição aberta"),
    ]
    assert teses_de_abertura(ordens, _conta()) == {"t-petr": "a que abriu"}
