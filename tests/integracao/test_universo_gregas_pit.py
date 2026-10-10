"""Do COTAHIST de fixture (2024) até `BaseEm(D).universo()` e `BaseEm(D).opcoes(com_gregas=True)`.

A fixture tem poucas séries, todas com poucos negócios e presença baixa nas opções: o Universo usa uma janela de 20
pregões e presença mínima de 5%, e as gregas aceitam séries com 1 negócio, para exercitar o caminho inteiro. O CDI é
sintético (constante, liberado no pregão seguinte) e há um dividendo sintético de PETR3 aprovado em 01/03/2024
(liberado em 04/03, data-ex 12/03).
"""

import time
from datetime import date
from pathlib import Path

import polars as pl
import pytest
from fakes import linhas_canonicas as lc

from mercado.config import Config, GregasConfig, UniversoConfig
from mercado.derivados.opcoes_gregas import carregar_gregas
from mercado.derivados.universo import carregar_universo
from mercado.fontes.cotahist import normalizar_registros
from mercado.fontes.cotahist_layout import ler_cotahist
from mercado.pit.base_em import BaseEm
from mercado.regras.calendario import Calendario, carregar_feriados
from mercado.regras.classes import carregar_etfs

FIXTURE = Path(__file__).parents[1] / "fixtures" / "cotahist" / "COTAHIST_A2024.TXT"
LIMITE_UM_ANO_S = 60.0  # registrado no MEMORY da Tarefa 7.0 (um ano de gregas dos objetos de fixture)


@pytest.fixture(scope="module")
def base_fixture(tmp_path_factory: pytest.TempPathFactory) -> tuple[Config, Calendario, float]:
    registros = ler_cotahist(FIXTURE).registros.with_columns(carga_id=pl.lit("c1"))
    tabelas = normalizar_registros(registros, carregar_etfs())
    pregoes = tabelas["pregoes"]["data"].to_list()
    seguinte = dict(zip(pregoes, pregoes[1:], strict=False))
    tabelas["macro"] = lc.macro([lc.cdi(d, seguinte[d]) for d in pregoes[:-1]])
    isin_petr3 = tabelas["precos"].filter(pl.col("ticker") == "PETR3")["isin"][0]
    dividendo = lc.dividendo(
        "PETR3", date(2024, 3, 1), date(2024, 3, 11), date(2024, 3, 12), "0.80", liberado=date(2024, 3, 4)
    )
    tabelas["proventos"] = lc.proventos([dividendo | {"isin": isin_petr3}])
    cfg = lc.base(tmp_path_factory.mktemp("fixture_2024"), tabelas)
    cfg = cfg.model_copy(
        update={
            "universo": UniversoConfig(janela_pregoes=20, presenca_minima=0.05, acoes_etfs=40, objetos_opcoes=6),
            "gregas": GregasConfig(negocios_minimos=1, processos=1),
        }
    )
    cal = Calendario(pregoes, carregar_feriados())
    carregar_universo(cfg, cal, date(2024, 1, 1), date(2024, 12, 31))
    inicio = time.perf_counter()
    carregar_gregas(cfg, cal, date(2024, 1, 1), date(2024, 12, 31))
    return cfg, cal, time.perf_counter() - inicio


def test_universo_de_junho_tem_o_deslistado_e_some_depois_que_ele_para_de_negociar(base_fixture) -> None:
    cfg, _, _ = base_fixture
    with BaseEm(date(2024, 6, 14), cfg=cfg) as b:
        junho = b.universo()
    assert junho["mes"].unique().to_list() == [date(2024, 6, 1)]
    assert set(junho["ticker"]) == {"PETR3", "PETR4", "SOMA3"}  # BOVA11 só negociou 3 dias; BDR/FII/fundos fora
    assert junho.filter(pl.col("ticker") == "SOMA3")["presenca"].item() == 1.0
    with BaseEm(date(2024, 9, 2), cfg=cfg) as b:
        setembro = b.universo()
    assert "SOMA3" not in setembro["ticker"].to_list()  # deslistada em 31/07: fora da janela de setembro


def test_opcoes_com_gregas_pela_base(base_fixture) -> None:
    cfg, _, _ = base_fixture
    with BaseEm(date(2024, 3, 28), cfg=cfg) as b:
        cadeia = b.opcoes("PETR3")
        sem = b.opcoes("PETR3", com_gregas=False)
    assert cadeia.height == sem.height > 0
    assert cadeia["data"].max() <= date(2024, 3, 28)
    calculadas = cadeia.filter(pl.col("situacao") == "calculada")
    assert calculadas.height > 0
    assert calculadas["iv"].null_count() == 0 and (calculadas["iv"] > 0).all()
    # PETRC385 (americana, vence 15/03) negociou em 04/03, 11/03 e 14/03. O dividendo (liberado em 04/03, data-ex
    # 12/03) cai antes do vencimento em 04/03 e 11/03 (QuantLib); em 14/03 a data-ex já passou (Black-Scholes).
    petrc = cadeia.filter((pl.col("ticker") == "PETRC385") & (pl.col("data") >= date(2024, 3, 1)))
    petrc = petrc.select("data", "modelo", "vp_dividendos").rows()  # em 28/02 PETR3 não era objeto do Universo
    assert [(d, m) for d, m, _ in petrc] == [
        (date(2024, 3, 4), "quantlib_fd_dividendos"),
        (date(2024, 3, 11), "quantlib_fd_dividendos"),
        (date(2024, 3, 14), "black_scholes"),
    ]
    assert petrc[0][2] > 0 and petrc[2][2] == 0.0


def test_vol_implicita_na_maior_parte_das_series_calculaveis_da_fixture(base_fixture) -> None:
    cfg, _, _ = base_fixture
    with BaseEm(date(2024, 12, 31), cfg=cfg) as b:
        gregas = b.sql("SELECT situacao, count(*) AS n FROM opcoes_gregas GROUP BY situacao")
    contagem = dict(gregas.iter_rows())
    calculaveis = contagem.get("calculada", 0) + contagem.get("sem_solucao", 0)
    assert calculaveis > 0
    assert contagem.get("calculada", 0) / calculaveis >= 0.95, contagem
    assert contagem.get("sem_taxa", 0) == 0  # o CDI sintético cobre todos os pregões com Universo


def test_um_ano_de_gregas_da_fixture_dentro_do_limite(base_fixture) -> None:
    _, _, segundos = base_fixture
    assert segundos < LIMITE_UM_ANO_S


def test_nenhuma_iv_em_serie_sem_negocio_nem_em_pregao_sem_a_serie(base_fixture) -> None:
    cfg, _, _ = base_fixture
    with BaseEm(date(2024, 12, 31), cfg=cfg) as b:
        orfas = b.sql(
            "SELECT count(*) AS n FROM opcoes_gregas g ANTI JOIN opcoes o ON o.data = g.data AND o.ticker = g.ticker"
        )["n"].item()
        sem_negocio = b.sql(
            "SELECT count(*) AS n FROM opcoes_gregas g JOIN opcoes o USING (data, ticker) "
            "WHERE o.negocios < 1 AND g.iv IS NOT NULL"
        )["n"].item()
    assert orfas == 0 and sem_negocio == 0
