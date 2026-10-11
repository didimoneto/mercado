"""Pontos a validar do PRD `dados-b3` sobre a base real carregada em `data/` (`uv run pytest -m rede`).

Rodar depois de `mercado dados carregar` (ou `atualizar`). Só leem os Parquets por `BaseEm` (não disputam o lock do
manifesto); a conferência com o Yahoo acessa a rede. Cada teste pula se a tabela de que precisa ainda não está na
base. `permitir_nao_apta=True` em todos: eles conferem os dados, não o veredito do relatório (que a qualidade dá).
"""

from __future__ import annotations

from datetime import date, datetime, timedelta

import polars as pl
import pytest

from mercado.config import Config, carregar_config
from mercado.orquestrador import pregao_esperado
from mercado.pit.base_em import BaseEm
from mercado.qualidade.conferencia_yahoo import conferir_com_yahoo
from mercado.regras import FUSO_B3
from mercado.regras.calendario import Calendario, calendario_da_base, carregar_feriados
from mercado.tabelas.escrita import anos_gravados
from mercado.tabelas.registro import REGISTRO

pytestmark = pytest.mark.rede

BRADESCO = "60746948000112"
INICIO = date(2010, 1, 4)  # primeiro pregão de 2010
# Payoff no vencimento: a faixa de preços negociados da série no dia do vencimento tem de cruzar a faixa do valor
# intrínseco dada pela mínima e pela máxima do objeto no dia (a série para de negociar antes do fechamento do objeto,
# ex.: BOVA11 em 05/12/2025 caiu ~3% à tarde), com folga de max(R$ 0,05; 2% do objeto). Medido em 10/10/2026 sobre
# 2010–2026: 100% das séries de objetos líquidos com 10+ negócios; com o fechamento da série em vez da faixa, 99,996%.
FOLGA_ABSOLUTA = 0.05
FOLGA_RELATIVA = 0.02
NEGOCIOS_MINIMOS = 10


@pytest.fixture(scope="module")
def cfg() -> Config:
    return carregar_config()


@pytest.fixture(scope="module")
def cal(cfg: Config) -> Calendario:
    cal = calendario_da_base(cfg.parquet_dir)
    if cal is None:
        pytest.skip("base real sem pregões (rode `mercado dados carregar`)")
    return cal


def _exigir(cfg: Config, *tabelas: str) -> None:
    faltam = [t for t in tabelas if not anos_gravados(cfg.parquet_dir, t)]
    if faltam:
        pytest.skip(f"base real sem {faltam} (rode `mercado dados carregar`)")


def _ultimo(cal: Calendario) -> date:
    ultimo = cal.ultimo_pregao_conhecido
    assert ultimo is not None
    return ultimo


def test_pregoes_de_2010_ate_o_ultimo_publicado_sem_buracos(cfg: Config, cal: Calendario) -> None:
    ultimo = _ultimo(cal)
    assert cal.primeiro_pregao_conhecido == INICIO
    hoje = datetime.now(FUSO_B3).date()
    esperado = pregao_esperado(Calendario([], carregar_feriados()), hoje)
    # o COTAHIST do dia sai entre ~20h15 e ~21h45: até lá, o último publicado é o pregão anterior
    assert ultimo in (esperado, cal.pregao_anterior(esperado)), (ultimo, esperado)
    with BaseEm(ultimo, cfg=cfg, permitir_nao_apta=True) as base:
        pregoes = sorted(base.sql("SELECT data FROM pregoes")["data"].to_list())
    por_ano: dict[int, int] = {}
    for d in pregoes:
        por_ano[d.year] = por_ano.get(d.year, 0) + 1
    completos = {ano: n for ano, n in por_ano.items() if ano < ultimo.year}
    assert set(completos) == set(range(2010, ultimo.year))
    assert all(245 <= n <= 252 for n in completos.values()), completos
    buracos = [(a, b) for a, b in zip(pregoes, pregoes[1:], strict=False) if len(_dias_de_semana(a, b)) >= 3]
    assert buracos == []
    feriados, conjunto = carregar_feriados(), set(pregoes)
    faltando = [
        d
        for ano in sorted(feriados.anos)
        for d in _dias_de_semana(
            date(ano, 1, 1) - timedelta(days=1), min(date(ano, 12, 31), ultimo) + timedelta(days=1)
        )
        if d not in conjunto and d not in feriados.do_ano(ano)
    ]
    assert faltando == []


def _dias_de_semana(a: date, b: date) -> list[date]:
    """Dias de semana estritamente entre `a` e `b`."""
    return [a + timedelta(days=i) for i in range(1, (b - a).days) if (a + timedelta(days=i)).weekday() < 5]


@pytest.mark.parametrize("d", [date(2011, 6, 15), date(2015, 3, 2), date(2020, 3, 18), date(2026, 3, 20)])
def test_consulta_em_d_nao_ve_nada_publicado_depois_de_d(cfg: Config, cal: Calendario, d: date) -> None:
    with BaseEm(d, cfg=cfg, permitir_nao_apta=True) as base:
        for nome in sorted(REGISTRO):
            if not anos_gravados(cfg.parquet_dir, nome):
                continue
            maximo = base.sql(f"SELECT max(liberado_em) AS m FROM {nome}")["m"].item()
            assert maximo is None or maximo <= d, (nome, maximo)


def test_bradesco_dfp_2025_original_em_20_03_e_reapresentada_em_26_03(cfg: Config, cal: Calendario) -> None:
    """DFP 2025 do Bradesco: v1 entregue em 05/02/2026, v2 (reapresentação) em 25/03/2026 (liberada em 26/03)."""
    _exigir(cfg, "demonstracoes")

    def versoes(d: date) -> pl.DataFrame:
        with BaseEm(d, cfg=cfg, permitir_nao_apta=True) as base:
            df = base.demonstracoes(BRADESCO)
        return df.filter((pl.col("tipo") == "DFP") & (pl.col("dt_refer") == date(2025, 12, 31)))

    original, reapresentada = versoes(date(2026, 3, 20)), versoes(date(2026, 3, 26))
    assert original["versao"].unique().to_list() == [1], "a v1 (ENET id_doc 154611) não está na base"
    assert reapresentada["versao"].unique().to_list() == [2]
    assert original["publicado_em"].unique().to_list() == [date(2026, 2, 5)]
    assert reapresentada["publicado_em"].unique().to_list() == [date(2026, 3, 25)]
    assert original.filter(pl.col("demonstracao") == "DRE").height > 10
    assert (original["qualidade"] == "original").all()


def test_divergencia_do_ajustado_frente_ao_yahoo_dentro_da_tolerancia(cfg: Config, cal: Calendario) -> None:
    pytest.importorskip("yfinance")
    _exigir(cfg, "precos", "proventos")
    with BaseEm(_ultimo(cal), cfg=cfg, permitir_nao_apta=True) as base:
        resultado = conferir_com_yahoo(base, cfg.qualidade.conferencia)
    assert resultado.erro is None, resultado.erro
    assert len(resultado.tickers) == cfg.qualidade.conferencia.tickers
    piores = resultado.piores().head(10).rows()
    assert resultado.aprovada, (resultado.fracao_dentro, piores)


def test_payoff_no_vencimento_coerente_com_o_objeto(cfg: Config, cal: Calendario) -> None:
    _exigir(cfg, "opcoes", "precos", "universo")
    with BaseEm(_ultimo(cal), cfg=cfg, permitir_nao_apta=True) as base:
        df = base.sql(
            """
            SELECT o.data, o.ticker, o.tipo, o.strike, o.fechamento, o.minima AS omin, o.maxima AS omax, o.negocios,
                   p.fechamento AS spot, p.minima AS smin, p.maxima AS smax
            FROM opcoes o
            JOIN precos p ON p.data = o.data AND p.ticker = o.objeto_ticker AND p.tpmerc = '010'
            JOIN universo u ON u.mes = date_trunc('month', o.data) AND u.ticker = o.objeto_ticker AND u.objeto_opcoes
            WHERE o.data = o.vencimento AND o.negocios >= $negocios
            """,
            {"negocios": NEGOCIOS_MINIMOS},
        ).with_columns(pl.selectors.decimal().cast(pl.Float64))
    assert df.height > 10_000  # séries vencidas de 2010 em diante
    call, k = pl.col("tipo") == "call", pl.col("strike")
    intrinseco_min = (
        pl.when(call).then(pl.max_horizontal(pl.col("smin") - k, 0)).otherwise(pl.max_horizontal(k - pl.col("smax"), 0))
    )
    intrinseco_max = (
        pl.when(call).then(pl.max_horizontal(pl.col("smax") - k, 0)).otherwise(pl.max_horizontal(k - pl.col("smin"), 0))
    )
    folga = pl.max_horizontal(pl.lit(FOLGA_ABSOLUTA), FOLGA_RELATIVA * pl.col("spot"))
    coerente = (pl.col("omax") >= intrinseco_min - folga) & (pl.col("omin") <= intrinseco_max + folga)
    incoerentes = df.filter(~coerente)
    assert incoerentes.is_empty(), incoerentes.head(10)


def test_cadeia_de_opcoes_da_petr4_com_vol_implicita_e_gregas(cfg: Config, cal: Calendario) -> None:
    _exigir(cfg, "opcoes", "opcoes_gregas", "universo")
    d = cal.pregao_anterior(date(2025, 6, 17))  # um pregão de 2025 com PETR4 entre os objetos do Universo
    with BaseEm(d, cfg=cfg, permitir_nao_apta=True) as base:
        assert "PETR4" in base.universo().filter(pl.col("objeto_opcoes"))["ticker"].to_list()
        cadeia = base.opcoes("PETR4").filter(pl.col("data") == d)
    calculadas = cadeia.filter(pl.col("situacao") == "calculada")
    assert calculadas.height >= 20, cadeia.group_by("situacao").len()
    colunas = ["strike", "vencimento", "tipo", "iv", "delta", "gama", "theta", "vega", "du_venc", "moneyness"]
    assert calculadas.select(pl.col(colunas).null_count()).sum_horizontal().item() == 0
    assert calculadas["iv"].is_between(0.05, 3.0).all()
    calls = calculadas.filter(pl.col("tipo") == "call")
    assert calls["delta"].is_between(0, 1).all() and (calculadas["gama"] >= 0).all()
    assert calculadas["vencimento"].min() > d  # só séries ainda vivas em D têm vol implícita


def test_universo_de_2015_tem_um_ativo_hoje_deslistado(cfg: Config, cal: Calendario) -> None:
    _exigir(cfg, "universo", "precos")
    ultimo = _ultimo(cal)
    with BaseEm(date(2015, 6, 30), cfg=cfg, permitir_nao_apta=True) as base:
        universo_2015 = base.universo()
    assert universo_2015["mes"].unique().to_list() == [date(2015, 6, 1)]
    with BaseEm(ultimo, cfg=cfg, permitir_nao_apta=True) as base:
        recentes = base.sql(
            "SELECT DISTINCT ticker FROM precos WHERE tpmerc = '010' AND data >= "
            "(SELECT min(data) FROM (SELECT data FROM pregoes ORDER BY data DESC LIMIT 63))"
        )["ticker"].to_list()
    deslistados = sorted(set(universo_2015["ticker"]) - set(recentes))
    assert deslistados, "nenhum ativo do Universo de jun/2015 deixou de negociar"
