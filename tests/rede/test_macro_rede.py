"""Fontes macro reais: SGS, Focus, IBGE, Tesouro Direto e ANBIMA (rodar com `uv run pytest -m rede`).

~10 requisições (o CSV do Tesouro tem ~15 MB). O calendário vem dos pregões da base real
(`data/parquet/pregoes`); sem ela, pula.
"""

from datetime import date, timedelta
from decimal import Decimal
from pathlib import Path

import pytest

from mercado.config import carregar_config
from mercado.fontes.anbima_ettj import AnbimaEttjFonte
from mercado.fontes.bcb import SERIES_SGS, BcbFocusFonte, BcbSgsFonte
from mercado.fontes.ibge import IbgeFonte
from mercado.fontes.tesouro import TesouroFonte
from mercado.raw.armazem import Armazem
from mercado.raw.http import Http
from mercado.regras.calendario import Calendario, calendario_da_base

pytestmark = pytest.mark.rede

HOJE = date.today()


@pytest.fixture(scope="module")
def calendario() -> Calendario:
    cal = calendario_da_base(carregar_config().parquet_dir)
    if cal is None:
        pytest.skip("base real sem pregões (rode a carga do COTAHIST)")
    return cal


def test_sgs_real_cdi_e_ipca_de_2024_com_calendario_do_ibge(tmp_path: Path, calendario: Calendario) -> None:
    cfg = carregar_config(data_dir=tmp_path)
    series = tuple(s for s in SERIES_SGS if s.serie in ("cdi", "ipca", "selic_meta"))
    with Http(cfg.http) as http, Armazem(cfg, http, carga_id="rede") as armazem:
        ibge = IbgeFonte(armazem, calendario=calendario, desde=date(2024, 1, 1))
        for item in ibge.pendentes(HOJE):
            if item.nome == "calendario.json":
                assert ibge.baixar(item).ok
        sgs = BcbSgsFonte(
            armazem, calendario=calendario, divulgacoes=ibge.divulgacoes, desde=date(2024, 1, 1), series=series
        )
        for item in sgs.pendentes(HOJE):
            if "/2024" in item.nome or item.datado:
                assert sgs.baixar(item).ok, item
        df = sgs.normalizar(sgs.disponiveis())["macro"]
    ipca = df.filter((df["serie"] == "ipca") & (df["data_ref"] == date(2024, 1, 1))).row(0, named=True)
    assert (ipca["valor"], ipca["liberado_em"], ipca["qualidade"]) == (Decimal("0.42"), date(2024, 2, 8), "original")
    assert df.filter(df["serie"] == "cdi")["data_ref"].min() == date(2024, 1, 2)
    assert df.filter(df["serie"] == "selic_meta")["data_ref"].max() <= HOJE  # nada de vigência futura


def test_focus_real_da_janela_aberta(tmp_path: Path, calendario: Calendario) -> None:
    cfg = carregar_config(data_dir=tmp_path)
    with Http(cfg.http) as http, Armazem(cfg, http, carga_id="rede") as armazem:
        fonte = BcbFocusFonte(armazem, calendario=calendario, desde=date(HOJE.year, 1, 1))
        for item in fonte.pendentes(HOJE):
            assert fonte.baixar(item).ok
        df = fonte.normalizar(fonte.disponiveis())["focus"]
    assert set(df["indicador"]) == {"ipca", "selic", "pib", "cambio"}
    assert df.select("indicador", "data_coleta", "data_referencia").is_unique().all()


def test_ibge_real_sidra_e_calendario(tmp_path: Path, calendario: Calendario) -> None:
    cfg = carregar_config(data_dir=tmp_path)
    with Http(cfg.http) as http, Armazem(cfg, http, carga_id="rede") as armazem:
        fonte = IbgeFonte(armazem, calendario=calendario, desde=date(2015, 1, 1))
        for item in fonte.pendentes(HOJE):
            assert fonte.baixar(item).ok, item
        df = fonte.normalizar(fonte.disponiveis())["macro"]
    assert set(df["qualidade"]) == {"aproximado", "revisado"}
    assert df.filter(df["publicado_em"] < date(2017, 1, 1))["qualidade"].unique().to_list() == ["aproximado"]


def test_tesouro_real(tmp_path: Path, calendario: Calendario) -> None:
    cfg = carregar_config(data_dir=tmp_path)
    with Http(cfg.http) as http, Armazem(cfg, http, carga_id="rede") as armazem:
        fonte = TesouroFonte(armazem, calendario=calendario, desde=date(2024, 1, 1))
        (item,) = fonte.pendentes(HOJE)
        assert fonte.baixar(item).ok
        df = fonte.normalizar(fonte.disponiveis())["curva"]
    assert df["data"].max() >= HOJE - timedelta(days=10)
    assert "Tesouro Prefixado" in set(df["titulo"])


def test_anbima_real_ultimos_pregoes(tmp_path: Path, calendario: Calendario) -> None:
    cfg = carregar_config(data_dir=tmp_path)
    with Http(cfg.http) as http, Armazem(cfg, http, carga_id="rede") as armazem:
        fonte = AnbimaEttjFonte(armazem, calendario=calendario)
        itens = fonte.pendentes(HOJE)[-2:]
        assert itens and all(fonte.baixar(item).ok for item in itens)
        tabelas = fonte.normalizar(fonte.disponiveis())
    assert set(tabelas["ettj_svensson"]["curva"]) == {"pre", "ipca"}
    assert {"pre", "ipca", "inflacao_implicita", "pre_circular_3361"} <= set(tabelas["ettj"]["curva"])
