"""Marcação das opções (RF-13): negócio do pregão, modelo com a vol implícita do último negócio (reuso do PRD #1:
Black-Scholes e QuantLib), intrínseco no vencimento e o último negócio quando não há vol implícita."""

from __future__ import annotations

from datetime import date
from decimal import ROUND_HALF_UP, Decimal

import polars as pl
from fixtures import mercado_brinquedo as b

from mercado.backtest.config import cfg_backtest_padrao
from mercado.backtest.marcacao import marcar
from mercado.backtest.painel import chave_opcao
from mercado.derivados.precificacao import Americana, Provento, Serie, preco_europeia
from mercado.regras.custos import CENTAVO
from mercado.regras.opcoes import taxa_do_cdi

D = Decimal
P = b.PREGOES
CFG = cfg_backtest_padrao().opcoes


def _ao_centavo(x: float) -> Decimal:
    return D(repr(x)).quantize(CENTAVO, rounding=ROUND_HALF_UP)


def _serie(visao, ticker: str):  # type: ignore[no-untyped-def]
    serie = visao.serie_opcao(ticker)
    assert serie is not None
    return serie


def test_serie_com_negocio_e_marcada_pelo_fechamento():
    visao = b.painel().em(P[4])
    marcacao = marcar(_serie(visao, "PETRC21"), visao, CFG)
    assert (marcacao.preco, marcacao.origem) == (b.SERIE["PETRC21"].premio(4), "negocio")


def test_serie_sem_negocio_e_marcada_pelo_modelo_com_a_iv_do_ultimo_negocio():
    quadros = b.quadros()
    visao = b.painel(quadros).em(P[5])  # PETRC21 só negocia nos pregões pares
    serie = _serie(visao, "PETRC21")
    marcacao = marcar(serie, visao, CFG)
    iv = quadros["opcoes_gregas"].filter((pl.col("data") == P[4]) & (pl.col("ticker") == "PETRC21"))["iv"].item()
    esperado = preco_europeia(
        Serie(
            "call",
            float(b.fechamento("PETR4", 5)),
            21.0,
            b.CALENDARIO.dias_uteis(P[5], b.VENCIMENTO),
            taxa_do_cdi(b.cdi(4)),
        ),
        iv,
    )
    assert marcacao.origem == "modelo"
    assert marcacao.iv == iv
    assert marcacao.preco == _ao_centavo(esperado)
    assert marcacao.preco != b.SERIE["PETRC21"].premio(4)  # não é o preço velho


def test_sem_vol_implicita_em_nenhum_negocio_usa_o_ultimo_negocio():
    visao = b.painel().em(P[1])  # o negócio do pregão 0 não tem iv (sem CDI liberado: `sem_taxa`)
    marcacao = marcar(_serie(visao, "PETRC21"), visao, CFG)
    assert (marcacao.preco, marcacao.origem) == (b.SERIE["PETRC21"].premio(0), "ultimo_negocio")


def test_no_vencimento_sem_negocio_vale_o_intrinseco():
    painel = b.painel()
    serie = _serie(painel.em(P[52]), "PETRC21")
    visao = painel.em(P[b.PREGAO_VENCIMENTO])  # pregão 53, ímpar: PETRC21 não negocia
    marcacao = marcar(serie, visao, CFG)
    assert (marcacao.preco, marcacao.origem) == (b.fechamento("PETR4", 53) - D("21.00"), "intrinseco")
    depois = painel.em(P[55])
    assert marcar(serie, depois, CFG).preco == b.fechamento("PETR4", 55) - D("21.00")


def test_americana_com_provento_ate_o_vencimento_usa_o_quantlib():
    quadros = b.quadros()
    dividendo = b.EventoBrinquedo("dividendo", aprovacao=20, data_com=40, pagamento=45, valor=D("0.50"))
    quadros["proventos"] = pl.concat(
        [quadros["proventos"], b._quadro("proventos", [b._linha_provento("PETR4", dividendo)])]
    )
    t = 31  # ímpar: PETRC21 sem negócio; dividendo anunciado (liberado no 21) com data-ex no 41
    visao = b.painel(quadros).em(P[t])
    marcacao = marcar(_serie(visao, "PETRC21"), visao, CFG)
    iv = quadros["opcoes_gregas"].filter((pl.col("data") == P[t - 1]) & (pl.col("ticker") == "PETRC21"))["iv"].item()
    insumos = Serie(
        "call",
        float(b.fechamento("PETR4", t)),
        21.0,
        b.CALENDARIO.dias_uteis(P[t], b.VENCIMENTO),
        taxa_do_cdi(b.cdi(t - 1)),
        (Provento(b.CALENDARIO.dias_uteis(P[t], P[41]), 0.5),),
    )
    esperado = Americana(insumos, passos_tempo=CFG.passos_tempo, passos_preco=CFG.passos_preco).preco(iv)
    assert marcacao.origem == "modelo"
    assert marcacao.preco == _ao_centavo(esperado)
    sem_dividendo = marcar(_serie(b.painel().em(P[t]), "PETRC21"), b.painel().em(P[t]), CFG)
    assert marcacao.preco < sem_dividendo.preco  # o dividendo derruba a call


def test_marcacao_nao_enxerga_o_futuro():
    t = P[33]
    limpa = b.painel().em(t)
    suja = b.painel(b.adulterar(b.quadros(), depois_de=t)).em(t)
    for ticker in ("PETRC21", "PETRC22", "PETRO19", "PETRO23"):
        assert marcar(_serie(limpa, ticker), limpa, CFG) == marcar(_serie(suja, ticker), suja, CFG)


def test_ticker_repetido_em_outro_vencimento_e_outra_serie():
    quadros = b.quadros()
    outra = (
        quadros["opcoes"]
        .filter(pl.col("ticker") == "PETRC22")
        .with_columns(pl.lit(b.PREGOES[-1]).alias("vencimento"), pl.lit(D("30.00")).alias("strike"))
    )
    # A mesma série "relistada" depois do vencimento de março, com outro strike (a B3 reaproveita o ticker).
    depois = outra.filter(pl.col("data") <= b.PREGOES[5]).with_columns(
        (pl.col("data").map_elements(lambda d: b.PREGOES[b.PREGOES.index(d) + 54], return_dtype=pl.Date)).alias("data"),
        pl.col("liberado_em").map_elements(lambda d: b.PREGOES[b.PREGOES.index(d) + 54], return_dtype=pl.Date),
        pl.col("publicado_em").map_elements(lambda d: b.PREGOES[b.PREGOES.index(d) + 54], return_dtype=pl.Date),
    )
    quadros["opcoes"] = pl.concat([quadros["opcoes"], depois.cast(quadros["opcoes"].schema)])
    painel = b.painel(quadros)
    marco = painel.em(P[50]).serie_opcao("PETRC22")
    assert marco is not None and marco.vencimento == b.VENCIMENTO and marco.strike == D("22.00")
    abril = painel.em(P[55]).serie_opcao("PETRC22")
    assert abril is not None and abril.vencimento == P[-1] and abril.strike == D("30.00")
    assert abril.chave == chave_opcao("PETRC22", P[-1]) != marco.chave


def test_vencimento_alem_do_calendario_usa_o_ultimo_negocio():
    quadros = b.quadros()
    longe = date(2030, 1, 18)  # o calendário do brinquedo não projeta 2030 (sem feriados cadastrados)
    quadros["opcoes"] = quadros["opcoes"].with_columns(
        pl.when(pl.col("ticker") == "PETRC21").then(pl.lit(longe)).otherwise(pl.col("vencimento")).alias("vencimento")
    )
    visao = b.painel(quadros).em(P[5])
    marcacao = marcar(_serie(visao, "PETRC21"), visao, CFG)
    assert (marcacao.preco, marcacao.origem) == (b.SERIE["PETRC21"].premio(4), "ultimo_negocio")
