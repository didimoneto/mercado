"""Carga macro de ponta a ponta (armazém falso + fixtures reais) e consulta ponto-no-tempo por `BaseEm(D)`."""

from datetime import UTC, date, datetime
from decimal import Decimal
from pathlib import Path

import polars as pl
import pytest
from fakes.armazem_falso import armazem_falso
from fakes.macro_fixtures import calendario_2024, ler, recorte_sgs

from mercado.config import Config
from mercado.fontes.bcb import url_focus, url_sgs
from mercado.fontes.formato_macro import ErroFormatoMacro
from mercado.fontes.ibge import SERIES_SIDRA, URL_CALENDARIO, IbgeFonte
from mercado.fontes.macro import FontesMacro, PassoMacro, ResumoMacro, carregar_macro
from mercado.fontes.tesouro import URL as URL_TESOURO
from mercado.pit.base_em import BaseEm
from mercado.tabelas.registro import REGISTRO

ATE = date(2024, 3, 28)
ANO = (date(2024, 1, 1), date(2024, 12, 31))
RESPOSTAS = {
    url_sgs(12, *ANO): recorte_sgs("sgs_12_2024T1.json", 2024),
    url_sgs(11, *ANO): recorte_sgs("sgs_11_2024_01.json", 2024),
    url_sgs(1, *ANO): recorte_sgs("sgs_1_2024_01.json", 2024),
    url_sgs(433, *ANO): recorte_sgs("sgs_433_2023_2024.json", 2024),
    url_focus(2024, 2024): ler("focus_anuais_2024_02.json"),
    URL_CALENDARIO: ler("ibge_calendario.json"),
    URL_TESOURO: ler("tesouro_recorte.csv"),
} | {s.url: ler(f"sidra_{s.tabela}.json") for s in SERIES_SIDRA}


def _carregar(tmp_path: Path, respostas: dict[str, bytes], hora: int = 20) -> tuple[Config, ResumoMacro]:
    """Carga em 28/03/2024 às `hora` UTC (cada carga num horário: o manifesto é chaveado por url + instante)."""
    with armazem_falso(tmp_path, respostas) as m:
        m.relogio.atual = datetime(2024, 3, 28, hora, tzinfo=UTC)
        fontes = FontesMacro.criar(m.armazem, calendario_2024(), desde=date(2024, 1, 1))
        resumo = carregar_macro(fontes, m.cfg.parquet_dir, ATE)
        return m.cfg, resumo


@pytest.fixture(scope="module")
def base(tmp_path_factory: pytest.TempPathFactory) -> tuple[Config, ResumoMacro]:
    return _carregar(tmp_path_factory.mktemp("macro"), RESPOSTAS)


def _em(cfg: Config, d: date) -> BaseEm:
    return BaseEm(d, cfg=cfg, permitir_nao_apta=True)


def test_carga_grava_sgs_e_sidra_juntos_em_macro(base: tuple[Config, ResumoMacro]) -> None:
    cfg, resumo = base
    assert resumo.ok, resumo
    assert set(resumo.anos_gravados) == {"macro", "focus", "curva"}  # ANBIMA fora da janela: nada a gravar
    with _em(cfg, date(2026, 10, 9)) as b:
        series = set(b.sql("SELECT DISTINCT serie FROM macro")["serie"])
    assert series == {"cdi", "selic", "ptax_venda", "ipca", "pib_var_trimestral", "pib_indice_dessaz",
                      "desemprego_trimestral", "desemprego_movel"}  # fmt: skip
    # a meta Selic (432) não tinha resposta no servidor falso: falha registrada, não erro de normalização
    assert any("bcdata.sgs.432" in f.url for f in resumo.falhas)


def test_ipca_so_aparece_a_partir_do_pregao_da_divulgacao(base: tuple[Config, ResumoMacro]) -> None:
    """IPCA de janeiro/2024 divulgado em 08/02/2024 (calendário do IBGE)."""
    cfg, _ = base
    with _em(cfg, date(2024, 2, 7)) as b:
        vespera = b.macro(["ipca"])
    with _em(cfg, date(2024, 2, 8)) as b:
        no_dia = b.macro(["ipca"])
    assert vespera.is_empty()  # dezembro/2023 é anterior a `desde`
    assert no_dia.select("data_ref", "valor", "qualidade").rows() == [(date(2024, 1, 1), Decimal("0.42"), "original")]
    with _em(cfg, date(2024, 3, 12)) as b:
        assert b.macro(["ipca"])["data_ref"].to_list() == [date(2024, 1, 1), date(2024, 2, 1)]


def test_cdi_do_dia_so_no_pregao_seguinte(base: tuple[Config, ResumoMacro]) -> None:
    cfg, _ = base
    with _em(cfg, date(2024, 2, 9)) as b:
        cdi = b.macro(["cdi"])
    assert cdi["data_ref"].max() == date(2024, 2, 8)
    assert (cdi["liberado_em"] > cdi["data_ref"]).all()


def test_focus_coletado_na_semana_so_no_primeiro_pregao_da_seguinte(base: tuple[Config, ResumoMacro]) -> None:
    """Coleta de 05 a 09/02/2024; segunda e terça (12–13) são Carnaval: publicado na quarta 14/02."""
    cfg, _ = base
    with _em(cfg, date(2024, 2, 9)) as b:
        assert b.sql("SELECT count(*) AS n FROM focus")["n"].item() == 0
    with _em(cfg, date(2024, 2, 14)) as b:
        coletas = b.sql("SELECT DISTINCT data_coleta FROM focus ORDER BY 1")["data_coleta"].to_list()
    assert coletas == [date(2024, 2, d) for d in (5, 6, 7, 8, 9)]


def test_curva_do_tesouro_no_pregao_seguinte(base: tuple[Config, ResumoMacro]) -> None:
    cfg, _ = base
    with _em(cfg, date(2024, 1, 3)) as b:
        datas = b.sql("SELECT DISTINCT data FROM curva ORDER BY 1")["data"].to_list()
    assert datas == [date(2024, 1, 2)]


@pytest.mark.parametrize("d", [date(2024, 1, 2), date(2024, 2, 7), date(2024, 2, 14), date(2024, 3, 28)])
def test_anti_lookahead_em_macro_focus_e_curva(base: tuple[Config, ResumoMacro], d: date) -> None:
    cfg, _ = base
    with _em(cfg, d) as b:
        for relacao in ("macro", "focus", "curva", "ettj", "ettj_svensson"):
            maximo = b.sql(f"SELECT max(liberado_em) AS m FROM {relacao}")["m"].item()
            assert maximo is None or maximo <= d, relacao
        assert (b.macro(["cdi", "ipca", "pib_var_trimestral"])["liberado_em"] <= d).all()


def test_fonte_que_falha_nao_apaga_as_linhas_das_outras_na_tabela_compartilhada(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Se o IBGE falha na normalização, `macro` (SGS + SIDRA) não é regravada só com o SGS."""
    cfg, primeira = _carregar(tmp_path, RESPOSTAS)
    assert primeira.ok, primeira
    particao = cfg.parquet_dir / "macro" / "ano=2024" / "dados.parquet"
    antes = particao.read_bytes()

    def quebrado(self: IbgeFonte, brutos: object) -> dict[str, pl.DataFrame]:
        raise ErroFormatoMacro("SIDRA fora do formato")

    monkeypatch.setattr(IbgeFonte, "normalizar", quebrado)
    _, resumo = _carregar(tmp_path, RESPOSTAS, hora=22)
    assert resumo.erros_de_fonte.keys() == {"ibge"}
    assert resumo.tabelas_nao_regravadas.keys() == {"macro"} and "ibge" in resumo.tabelas_nao_regravadas["macro"]
    assert resumo.anos_com_erro == {}
    assert set(resumo.anos_gravados) == {"focus", "curva"}
    assert particao.read_bytes() == antes


def test_carga_repetida_no_mesmo_dia_e_idempotente(tmp_path: Path) -> None:
    cfg, _ = _carregar(tmp_path, RESPOSTAS)
    arquivos = sorted(cfg.parquet_dir.rglob("*.parquet"))
    conteudo = {a: a.read_bytes() for a in arquivos}
    _carregar(tmp_path, RESPOSTAS, hora=22)
    assert sorted(cfg.parquet_dir.rglob("*.parquet")) == arquivos
    assert all(a.read_bytes() == conteudo[a] for a in arquivos)
    assert pl.read_parquet(cfg.parquet_dir / "macro" / "ano=2024" / "dados.parquet").height > 0


def test_cada_passo_devolve_so_as_tabelas_que_declara(tmp_path: Path) -> None:
    """`FontesMacro.passos()` é o registro único: as tabelas de cada fonte são as que a carga deixa de regravar
    quando ela falha, então uma tabela não declarada seria regravada sem as linhas da fonte que falhou."""
    with armazem_falso(tmp_path, RESPOSTAS) as m:
        m.relogio.atual = datetime(2024, 3, 28, 20, tzinfo=UTC)
        fontes = FontesMacro.criar(m.armazem, calendario_2024(), desde=date(2024, 1, 1))
        passos = fontes.passos()
        assert len({p.rotulo for p in passos}) == len(passos)
        for passo in passos:
            assert set(passo.tabelas) <= set(REGISTRO), passo.rotulo
            for item in passo.fonte.pendentes(ATE):
                passo.fonte.baixar(item)
        for passo in passos:  # como na carga: tudo baixado antes (o IPCA do SGS usa o calendário do IBGE)
            assert set(passo.normalizar()) <= set(passo.tabelas), passo.rotulo
        intrusa = PassoMacro("tesouro", fontes.tesouro, ("ettj",))
        with pytest.raises(ValueError, match="não declaradas"):
            intrusa.normalizar()


def test_sem_calendario_do_ibge_macro_nao_e_regravada_toda_aproximada(tmp_path: Path) -> None:
    """Sem cópia do calendário, IBGE e IPCA do SGS falham com aviso em `erros_de_fonte`; `macro` não é regravada."""
    respostas = {url: corpo for url, corpo in RESPOSTAS.items() if url != URL_CALENDARIO}
    cfg, resumo = _carregar(tmp_path, respostas)
    assert resumo.erros_de_fonte.keys() == {"ibge", "bcb_sgs"}
    assert "calendário" in resumo.erros_de_fonte["ibge"]
    assert resumo.tabelas_nao_regravadas.keys() == {"macro"}
    assert set(resumo.anos_gravados) == {"focus", "curva"}
    assert not (cfg.parquet_dir / "macro").exists()
