"""Regras de risco das estruturas de opções (RF-09 a RF-11): resolução das séries em D, desenho das pernas,
gatilhos pelo objeto ou pelo prêmio, dimensionamento (risco, prêmio ≤ 2%, teto de prêmios, caixa livre e reserva,
teto por ativo da put coberta, ações livres da venda coberta) e as recusas com motivo."""

from __future__ import annotations

from decimal import Decimal

import pytest
from fixtures import mercado_brinquedo as b

from mercado.backtest.config import cfg_backtest_padrao
from mercado.backtest.conta import Conta
from mercado.backtest.ordens import Gatilhos
from mercado.backtest.risco import (
    AberturaEstrutura,
    AjusteEstrutura,
    Comprometido,
    FechamentoEstrutura,
    Recusada,
    avaliar_ordem,
)

D = Decimal
P = b.PREGOES
CFG = cfg_backtest_padrao()


def _avaliar(ordem, conta=None, comprometido=None):  # type: ignore[no-untyped-def]
    conta = conta or Conta.nova(D("100000"))
    visao = b.painel().em(ordem.data_decisao)
    precos = {a: visao.ultima_barra(a).fechamento for a in conta.posicoes}  # type: ignore[union-attr]
    for e in conta.estruturas.values():
        for p in e.pernas:
            precos[p.chave] = visao.ultima_barra(p.chave).fechamento  # type: ignore[union-attr]
    return avaliar_ordem(ordem, visao, conta, CFG, precos=precos, comprometido=comprometido or Comprometido())


def _opcao(instrumento: str, series: list[str], d: int = 10, **campos):  # type: ignore[no-untyped-def]
    return b.ordem("PETR4", P[d], instrumento=instrumento, series=series, id_tese=f"t-{instrumento}", **campos)


def _conta_com_petr4(quantidade: int) -> Conta:
    conta = Conta.nova(D("100000"))
    conta.comprar(
        "PETR4",
        quantidade,
        D("20.00"),
        D("0"),
        classe="acao",
        id_tese="acoes",
        aberta_em=P[1],
        conviccao=5,
        gatilhos=Gatilhos(stop=D("18.00")),
    )
    return conta


def test_call_pelo_premio_dimensionada_pelo_premio_maximo_por_operacao():
    # PETRC22 no pregão 10: 0,48. Risco 1.000 / (0,48 − 0,30) = 5.555; prêmio ≤ 2%: 2.000 / 0,48 = 4.166 → 4.100.
    avaliacao = _avaliar(_opcao("call", ["PETRC22"], stop=D("0.30"), referencia_gatilho="premio"))
    assert isinstance(avaliacao, AberturaEstrutura)
    assert avaliacao.quantidade == 4100
    assert avaliacao.referencias == (D("0.48"),)
    assert avaliacao.ajustes == ("reduzida pelo prêmio máximo por operação: de 5500 para 4100",)
    ((serie, sinal),) = avaliacao.pernas
    assert (serie.ticker, serie.strike, sinal) == ("PETRC22", D("22.00"), 1)


def test_call_pelo_objeto_usa_o_premio_inteiro_como_perda():
    # Risco 600 (convicção 3) / 0,48 = 1.250 → 1.200 (o prêmio máximo deixaria 4.166).
    avaliacao = _avaliar(_opcao("call", ["PETRC22"], stop=D("19.00"), conviccao=3))
    assert isinstance(avaliacao, AberturaEstrutura) and avaliacao.quantidade == 1200 and avaliacao.ajustes == ()


def test_trava_de_debito_pela_perda_maxima():
    # PETRO23 2,65 − PETRO20 0,75 = débito 1,90 por unidade: risco 1.000 / 1,90 = 526 → 500.
    avaliacao = _avaliar(_opcao("trava_baixa", ["PETRO20", "PETRO23"], stop=D("23.50")))
    assert isinstance(avaliacao, AberturaEstrutura) and avaliacao.quantidade == 500
    assert [(s.ticker, sinal) for s, sinal in avaliacao.pernas] == [("PETRO23", 1), ("PETRO20", -1)]
    assert avaliacao.reserva_unitaria == 0


def test_trava_de_credito_reserva_a_diferenca_dos_strikes():
    # Trava de alta com puts: compra PETRO20 (0,75), vende PETRO23 (2,65): crédito 1,90; perda máxima 3 − 1,90 = 1,10.
    avaliacao = _avaliar(_opcao("trava_alta", ["PETRO23", "PETRO20"], stop=D("19.00")))
    assert isinstance(avaliacao, AberturaEstrutura)
    assert avaliacao.reserva_unitaria == D(3) and avaliacao.quantidade == 900  # 1.000 / 1,10 = 909


def test_put_coberta_limitada_pelo_teto_por_ativo():
    # PETRO23 a 2,65; stop pelo prêmio 3,00: perda 0,35 → 2.857; teto por ativo 20.000 / 23 = 869 → 800.
    avaliacao = _avaliar(_opcao("put_coberta", ["PETRO23"], stop=D("3.00"), referencia_gatilho="premio"))
    assert isinstance(avaliacao, AberturaEstrutura)
    assert (avaliacao.quantidade, avaliacao.reserva_unitaria) == (800, D(23))


def test_venda_coberta_pelas_acoes_livres_divididas_entre_as_ordens_do_dia():
    conta = _conta_com_petr4(950)
    comprometido = Comprometido()
    primeira = _avaliar(_opcao("venda_coberta", ["PETRC22"], stop=D("19.00")), conta, comprometido)
    assert isinstance(primeira, AberturaEstrutura) and primeira.quantidade == 900
    segunda = _avaliar(
        b.ordem("PETR4", P[10], instrumento="venda_coberta", series=["PETRC21"], stop=D("19.00"), id_tese="outra"),
        conta,
        comprometido,
    )
    assert isinstance(segunda, Recusada) and "ações livres" in segunda.motivo


@pytest.mark.parametrize(
    ("ordem", "trecho"),
    [
        (b.ordem("VALE3", P[10], instrumento="call", series=["PETRC22"], stop=D("1")), "não é objeto de opções"),
        (_opcao("call", ["PETRX99"], stop=D("19")), "série PETRX99 sem negócio"),
        (_opcao("call", ["PETRC22"], d=55, stop=D("19")), "sem negócio até 2012-03-21 (ou já vencida)"),
        (_opcao("call", ["PETRO19"], stop=D("19")), "call precisa de uma call"),
        (_opcao("call", ["PETRC22"]), "sem stop"),
        (_opcao("put", ["PETRO20"], stop=D("19.00")), "stop 19.00 não fica acima"),  # put ganha com a queda
        (_opcao("venda_coberta", ["PETRC22"], stop=D("19")), "limitada pelo ações livres"),
        (_opcao("trava_alta", ["PETRC22", "PETRO20"], stop=D("19")), "tipos diferentes"),
        (_opcao("call", ["PETRC22"], acao="fechar"), "sem estrutura call em PETR4 da Tese t-call para fechar"),
    ],
)
def test_recusas_de_opcoes(ordem, trecho: str):  # type: ignore[no-untyped-def]
    avaliacao = _avaliar(ordem)
    assert isinstance(avaliacao, Recusada)
    assert trecho in avaliacao.motivo


def test_put_coberta_sem_caixa_para_a_reserva_e_recusada():
    conta = Conta.nova(D("100000"))
    conta.comprar(
        "BOVA11", 1600, D("61.00"), D("0"), classe="etf", id_tese="b", aberta_em=P[1], conviccao=5, gatilhos=Gatilhos()
    )  # caixa 2.400: 2.400 / 23 = 104 → 100; com 1.600 de caixa, menos de um lote
    conta.debitar(D("800"))
    avaliacao = _avaliar(_opcao("put_coberta", ["PETRO23"], stop=D("3.00"), referencia_gatilho="premio"), conta)
    assert isinstance(avaliacao, Recusada) and "limitada pelo caixa livre" in avaliacao.motivo


def test_fechar_acoes_que_cobrem_venda_coberta_e_recusado():
    from mercado.backtest.execucao_opcoes import abrir_estrutura

    conta = _conta_com_petr4(300)
    aceita = _avaliar(_opcao("venda_coberta", ["PETRC22"], stop=D("19.00")), conta)
    assert isinstance(aceita, AberturaEstrutura)
    abrir_estrutura(aceita, b.painel().em(P[11]), conta, CFG)
    fechar = _avaliar(b.ordem("PETR4", P[12], acao="fechar", id_tese="acoes"), conta)
    assert isinstance(fechar, Recusada) and "cobrem venda coberta" in fechar.motivo
    estrutura = _avaliar(_opcao("venda_coberta", ["PETRC22"], d=12, acao="fechar"), conta)
    assert isinstance(estrutura, FechamentoEstrutura) and estrutura.quantidade == 300
    ajuste = _avaliar(_opcao("venda_coberta", ["PETRC22"], d=12, acao="ajustar", stop=D("19.50")), conta)
    assert isinstance(ajuste, AjusteEstrutura) and ajuste.gatilhos.stop == D("19.50")
    errado = _avaliar(_opcao("venda_coberta", ["PETRC22"], d=12, acao="ajustar", stop=D("21.50")), conta)
    assert isinstance(errado, Recusada) and "não fica abaixo" in errado.motivo


def test_trava_com_premio_liquido_zero_e_recusada_sem_quebrar(monkeypatch: pytest.MonkeyPatch):
    from mercado.backtest import risco_opcoes
    from mercado.backtest.marcacao import Marcacao

    monkeypatch.setattr(risco_opcoes, "marcar", lambda serie, visao, cfg: Marcacao(D("0.50"), "negocio"))
    avaliacao = _avaliar(_opcao("trava_alta", ["PETRC21", "PETRC22"], stop=D("19.00")))
    assert isinstance(avaliacao, Recusada) and "nada a dimensionar" in avaliacao.motivo


def test_trava_de_credito_pelo_premio_usa_o_custo_de_recompra_e_ganha_com_a_queda():
    # Trava de alta com puts no pregão 10: recompra = PETRO23 2,65 − PETRO20 0,75 = 1,90 (positiva). O stop fica
    # acima (perda até ele 0,10 < perda máxima 1,10): risco 1.000 / 0,10 = 10.000; caixa 100.000 / reserva 3 = 33.333.
    ordem = _opcao("trava_alta", ["PETRO23", "PETRO20"], stop=D("2.00"), alvo=D("1.50"), referencia_gatilho="premio")
    avaliacao = _avaliar(ordem)
    assert isinstance(avaliacao, AberturaEstrutura)
    assert (avaliacao.quantidade, avaliacao.reserva_unitaria, avaliacao.ajustes) == (10000, D(3), ())


@pytest.mark.parametrize(
    ("stop", "alvo", "trecho"),
    [
        (D("1.80"), None, "stop 1.80 não fica acima do preço de referência 1.90"),
        (D("2.00"), D("1.95"), "alvo 1.95 não fica abaixo do preço de referência 1.90"),
    ],
)
def test_trava_de_credito_pelo_premio_confere_o_sentido_na_referencia(stop, alvo, trecho):  # type: ignore[no-untyped-def]
    ordem = _opcao("trava_alta", ["PETRO23", "PETRO20"], stop=stop, alvo=alvo, referencia_gatilho="premio")
    avaliacao = _avaliar(ordem)
    assert isinstance(avaliacao, Recusada) and trecho in avaliacao.motivo


def test_trava_de_debito_pelo_premio_continua_ganhando_com_a_alta():
    # Trava de baixa com puts: débito 1,90 no pregão 10; stop abaixo: perda 0,40 → 2.500 (prêmio ≤ 2%: 1.052 → 1.000).
    ordem = _opcao("trava_baixa", ["PETRO23", "PETRO20"], stop=D("1.50"), alvo=D("2.50"), referencia_gatilho="premio")
    avaliacao = _avaliar(ordem)
    assert isinstance(avaliacao, AberturaEstrutura) and avaliacao.quantidade == 1000


def test_teto_de_premios_conta_o_debito_liquido_das_travas_ja_abertas():
    # Trava de baixa de débito aberta: compra PETRO23 (2,65), vende PETRO20 (0,75) × 4.500 → investido = débito
    # líquido 1,90 × 4.500 = 8.550 (não os 2,65 da comprada: 11.925, que passaria do teto e recusaria). Patrimônio
    # 100.000: teto 10.000 − 8.550 = 1.450 / 0,48 (PETRC22) = 3.020 → 3.000.
    from mercado.backtest.estruturas import Estrutura, Perna, premio_investido

    visao = b.painel().em(P[10])
    p23, p20 = visao.serie_opcao("PETRO23"), visao.serie_opcao("PETRO20")
    assert p23 is not None and p20 is not None
    trava = Estrutura(
        "tb", "trava_baixa", "PETR4", (Perna(p23, 1, D("2.65")), Perna(p20, -1, D("0.75"))), 4500, P[5], 5
    )
    conta = Conta.nova(D("100000"))
    conta.abrir_estrutura(trava, D("-8550"))
    assert premio_investido(trava, {p23.chave: D("2.65"), p20.chave: D("0.75")}) == D("8550")
    avaliacao = _avaliar(_opcao("call", ["PETRC22"], stop=D("0.30"), referencia_gatilho="premio"), conta)
    assert isinstance(avaliacao, AberturaEstrutura) and avaliacao.quantidade == 3000
    assert avaliacao.ajustes == ("reduzida pelo teto de prêmios em opções: de 5500 para 3000",)
