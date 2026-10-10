"""Conferência com o Yahoo sem rede: sorteio dos pontos, razões, seleção dos tickers e veredito (8.3)."""

from __future__ import annotations

from datetime import date
from pathlib import Path

import polars as pl
import pytest
from fakes import base_qualidade as bq
from fakes import linhas_canonicas as lc

from mercado.config import ConferenciaConfig
from mercado.fontes.yahoo_conferencia import SCHEMA_AJUSTADOS, ConferenciaIndisponivel
from mercado.pit.base_em import BaseEm
from mercado.qualidade import conferencia_yahoo as cy

CFG = ConferenciaConfig(datas=3, semente=7)


def _serie(ticker: str, valores: list[float], inicio: int = 2) -> pl.DataFrame:
    datas = [date(2025, 1, d) for d in range(inicio, inicio + len(valores))]
    return pl.DataFrame({"ticker": ticker, "data": datas, "ajustado": valores}, schema=SCHEMA_AJUSTADOS)


def test_pontos_encadeiam_o_sorteio_ate_a_ancora_com_as_duas_razoes() -> None:
    base = _serie("PETR4", [10.0, 11.0, 12.0, 13.0, 14.0, 15.0])
    yahoo = _serie("PETR4", [5.0, 5.5, 6.0, 6.5, 7.0, 7.7])  # metade da escala; último pregão diverge 2,7%
    pontos = cy.pontos_de_conferencia(base, yahoo, CFG)
    assert pontos.height == 3  # `datas` elos, o último termina na âncora
    assert pontos["t2"].to_list()[-1] == date(2025, 1, 7)
    assert pontos["t1"].to_list()[1:] == pontos["t2"].to_list()[:-1]  # cadeia
    assert pontos.filter(pl.col("t2") != date(2025, 1, 7))["divergencia"].max() == pytest.approx(0.0, abs=1e-12)
    ultimo = pontos.filter(pl.col("t2") == date(2025, 1, 7)).row(0, named=True)
    # base 15 contra 7,5 esperado (metade): o elo que chega na âncora diverge 7,7 / 7,5 − 1
    assert ultimo["razao_base"] / ultimo["razao_yahoo"] == pytest.approx(7.7 / 7.5)
    assert ultimo["divergencia"] == pytest.approx(7.7 / 7.5 - 1)
    # mesma semente, mesmo sorteio
    assert cy.pontos_de_conferencia(base, yahoo, CFG).equals(pontos)


def test_pontos_so_nas_datas_comuns_e_sorteio_limitado_ao_que_existe() -> None:
    base = _serie("VALE3", [10.0, 11.0, 12.0])
    yahoo = _serie("VALE3", [20.0, 22.0, 24.0, 26.0], inicio=3)  # começa um dia depois
    pontos = cy.pontos_de_conferencia(base, yahoo, ConferenciaConfig(datas=50))
    assert pontos.height == 1 and pontos.row(0)[1:3] == (date(2025, 1, 3), date(2025, 1, 4))
    assert cy.pontos_de_conferencia(_serie("A", [1.0]), _serie("A", [1.0]), CFG).is_empty()


def test_resultado_aprova_pela_fracao_dentro_da_tolerancia() -> None:
    pontos = pl.DataFrame(
        {
            "ticker": ["A"] * 4,
            "t1": [date(2025, 1, 2)] * 4,
            "t2": [date(2025, 1, 3)] * 4,
            "razao_base": [1.0] * 4,
            "razao_yahoo": [1.0] * 4,
            "divergencia": [0.0, 0.001, 0.005, 0.02],
        },
        schema=cy.SCHEMA_PONTOS,
    )
    resultado = cy.ResultadoConferencia(("A",), ConferenciaConfig(tolerancia=0.005, fracao_minima=0.75), pontos)
    assert (resultado.dentro, resultado.fracao_dentro, resultado.aprovada) == (3, 0.75, True)
    assert (
        cy.ResultadoConferencia(("A",), ConferenciaConfig(tolerancia=0.005, fracao_minima=0.76), pontos).aprovada
        is False
    )
    assert cy.ResultadoConferencia((), ConferenciaConfig()).aprovada is None


def _base(tmp_path: Path) -> BaseEm:
    dias = bq.PREGOES_2025[:5]
    precos = [
        *(lc.preco(d, "PETR4", "30", vol="900") for d in dias),
        *(lc.preco(d, "VALE3", "60", vol="500") for d in dias),
        *({**lc.preco(d, "TAEE11", "35", vol="5000"), "especi": "UNT N2"} for d in dias),  # unit: fora
        *(lc.preco(d, "PETR4F", "30", vol="9000", tpmerc="020") for d in dias),  # fracionário: fora
        *(lc.preco(d, "BOVA11", "100", vol="9000", classe="etf") for d in dias),  # ETF: fora
    ]
    cfg = bq.gravar(tmp_path, {"pregoes": lc.pregoes(dias), "precos": lc.precos(precos)})
    return BaseEm(dias[-1], permitir_nao_apta=True, cfg=cfg)


def test_tickers_liquidos_sao_acoes_on_pn_do_lote_por_volume(tmp_path: Path) -> None:
    with _base(tmp_path) as base:
        assert cy.tickers_liquidos(base, ConferenciaConfig(tickers=5)) == ["PETR4", "VALE3"]
        assert cy.tickers_liquidos(base, ConferenciaConfig(tickers=1)) == ["PETR4"]


def test_conferir_nunca_levanta_por_falha_do_yahoo(tmp_path: Path) -> None:
    def falha(tickers, inicio, fim):  # type: ignore[no-untyped-def]
        raise ConferenciaIndisponivel("sem rede")

    with _base(tmp_path) as base:
        resultado = cy.conferir_com_yahoo(base, ConferenciaConfig(), falha)
        assert (resultado.erro, resultado.tickers, resultado.pontos.height) == ("sem rede", ("PETR4", "VALE3"), 0)
        vazio = cy.conferir_com_yahoo(base, ConferenciaConfig(), lambda t, i, f: pl.DataFrame(schema=SCHEMA_AJUSTADOS))
        assert vazio.sem_dados == ("PETR4", "VALE3") and vazio.erro is None and vazio.aprovada is None


def test_piores_ordena_pela_divergencia_com_desempate_por_ticker_e_t1() -> None:
    d1, d2, d3 = date(2025, 1, 2), date(2025, 1, 3), date(2025, 1, 6)
    pontos = pl.DataFrame(
        {
            "ticker": ["B", "A", "A", "C"],
            "t1": [d1, d2, d1, d1],
            "t2": [d3] * 4,
            "razao_base": [1.0] * 4,
            "razao_yahoo": [1.0] * 4,
            "divergencia": [0.02, 0.02, 0.02, 0.05],
        },
        schema=cy.SCHEMA_PONTOS,
    )
    piores = cy.ResultadoConferencia(("A", "B", "C"), ConferenciaConfig(), pontos).piores()
    assert piores.select("ticker", "t1").rows() == [("C", d1), ("A", d1), ("A", d2), ("B", d1)]
