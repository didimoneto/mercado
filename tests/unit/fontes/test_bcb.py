"""Fonte `bcb`: SGS (blocos anuais, liberação, meta Selic futura, IPCA pelo calendário do IBGE) e Focus."""

import json
from datetime import UTC, date, datetime, timedelta
from decimal import Decimal
from pathlib import Path

import pytest
from fakes.armazem_falso import armazem_falso
from fakes.macro_fixtures import calendario_2024, ler, recorte_sgs

from mercado.fontes.bcb import (
    SERIES_SGS,
    BcbFocusFonte,
    BcbSgsFonte,
    RegraSgs,
    SerieSgs,
    ler_focus,
    ler_sgs,
    url_focus,
    url_sgs,
)
from mercado.fontes.copias import AnoDaConsulta, Copia
from mercado.fontes.formato_macro import ErroFormatoMacro
from mercado.fontes.ibge import SERIES_SIDRA, DivulgacoesIbge
from mercado.regras.calendario import Calendario, Feriados
from mercado.regras.liberacao import ProdutoIbge
from mercado.tabelas.registro import REGISTRO
from mercado.tabelas.schemas import SERIES_MACRO, validar_schema

CDI = SerieSgs("cdi", 12, RegraSgs.FIM_DO_DIA)
META = SerieSgs("selic_meta", 432, RegraSgs.META_SELIC)
IPCA = SerieSgs("ipca", 433, RegraSgs.IPCA)
DIVULGACOES = DivulgacoesIbge.do_calendario(ler("ibge_calendario.json"), "fixture")


def _sem_ipca() -> DivulgacoesIbge:
    raise AssertionError("as divulgações do IBGE só são pedidas quando há IPCA nos brutos")


def _dias_uteis(inicio: date, fim: date) -> list[date]:
    return [inicio + timedelta(n) for n in range((fim - inicio).days + 1) if (inicio + timedelta(n)).weekday() < 5]


def _quando(m, dia: date) -> None:  # type: ignore[no-untyped-def]
    m.relogio.atual = datetime(dia.year, dia.month, dia.day, 22, tzinfo=UTC)  # 19h em Brasília


# --- SGS: URL e parse ----------------------------------------------------------------------------


def test_url_sgs_vem_do_python_bcb() -> None:
    """O construtor é o mesmo de `bcb.sgs.get`; se o python-bcb mudar a URL, este teste quebra."""
    assert url_sgs(12, date(2024, 1, 1), date(2024, 12, 31)) == (
        "https://api.bcb.gov.br/dados/serie/bcdata.sgs.12/dados?formato=json"
        "&dataInicial=01%2F01%2F2024&dataFinal=31%2F12%2F2024"
    )


def test_series_de_macro_vem_todas_de_uma_fonte_e_nome_desconhecido_e_recusado() -> None:
    assert {s.serie for s in SERIES_SGS} | {s.serie for s in SERIES_SIDRA} == set(SERIES_MACRO)
    with pytest.raises(ValueError, match="SERIES_MACRO"):
        SerieSgs("cdi_errado", 12, RegraSgs.FIM_DO_DIA)


def test_series_sgs_da_techspec() -> None:
    assert {(s.serie, s.codigo) for s in SERIES_SGS} == {
        ("cdi", 12),
        ("selic", 11),
        ("selic_meta", 432),
        ("ptax_venda", 1),
        ("ipca", 433),
    }


def test_ler_sgs_da_fixture_real() -> None:
    valores = ler_sgs(ler("sgs_12_2024T1.json"), Copia("sgs/12", 2024, 2024), "fixture")
    assert valores[0] == (date(2024, 1, 2), Decimal("0.043739"))
    assert len(valores) == 61  # pregões do 1º trimestre de 2024 com CDI
    ptax = ler_sgs(ler("sgs_1_2024_01.json"), Copia("sgs/1", 2024, 2024), "fixture")
    assert ptax[0] == (date(2024, 1, 2), Decimal("4.8916"))


@pytest.mark.parametrize(
    ("conteudo", "mensagem"),
    [
        (b'{"erro": "x"}', "lista"),
        (b'[{"data": "02/01/2023", "valor": "1.0"}]', "fora de 2024"),
        (b'[{"data": "02/01/2024", "valor": "1.0"}, {"data": "02/01/2024", "valor": "1.0"}]', "repetida"),
        (b'[{"data": "02/01/2024", "valor": "1,0"}]', "formato"),
        (b'[{"data": "02/01/2024", "valor": "0.12345678901"}]', "casas"),
        (b'[{"data": "02/01/2024"}]', "data/valor"),
        (b'[{"erro": "x"}]', "data/valor"),  # sem nenhuma das duas chaves: antes passava e virava KeyError
        (b'[{"data": "02/01/2024", "x": "1"}]', "data/valor"),
    ],
)
def test_ler_sgs_recusa_resposta_fora_do_formato(conteudo: bytes, mensagem: str) -> None:
    with pytest.raises(ErroFormatoMacro, match=mensagem):
        ler_sgs(conteudo, Copia("sgs/12", 2024, 2024), "t")


# --- SGS: pendentes e blocos ---------------------------------------------------------------------


def test_pendentes_em_blocos_anuais_e_janela_aberta_datada(tmp_path: Path) -> None:
    with armazem_falso(tmp_path) as m:
        fonte = BcbSgsFonte(
            m.armazem, calendario=calendario_2024(), divulgacoes=_sem_ipca, desde=date(2010, 1, 1), series=(CDI,)
        )
        itens = fonte.pendentes(date(2026, 10, 10))
    assert [i.nome for i in itens] == [f"sgs/12/{ano}.json" for ano in range(2010, 2026)] + ["sgs/12/2026-2026.json"]
    assert [i.datado for i in itens] == [False] * 16 + [True]
    assert itens[0].url == url_sgs(12, date(2010, 1, 1), date(2010, 12, 31))
    # cada bloco respeita o limite de 10 anos do SGS para séries diárias
    assert all("dataInicial=01%2F01%2F" in i.url and "dataFinal=31%2F12%2F" in i.url for i in itens)


def test_ano_fechado_baixado_uma_vez_e_janela_aberta_relida_a_cada_dia(tmp_path: Path) -> None:
    respostas = {
        url_sgs(12, date(2024, 1, 1), date(2024, 12, 31)): recorte_sgs("sgs_12_2024T1.json", 2024),
        url_sgs(12, date(2025, 1, 1), date(2025, 12, 31)): b"[]",
    }
    with armazem_falso(tmp_path, respostas) as m:
        fonte = BcbSgsFonte(
            m.armazem, calendario=calendario_2024(), divulgacoes=_sem_ipca, desde=date(2024, 1, 1), series=(CDI,)
        )
        _quando(m, date(2025, 6, 1))
        for item in fonte.pendentes(date(2025, 6, 1)):
            assert fonte.baixar(item).ok
        assert fonte.pendentes(date(2025, 6, 1)) == []
        _quando(m, date(2025, 6, 2))
        assert [i.nome for i in fonte.pendentes(date(2025, 6, 2))] == ["sgs/12/2025-2025.json"]
    assert [p.count("dataInicial=01%2F01%2F2024") for p in m.servidor.pedidos] == [1, 0]


def test_pendentes_com_mock_de_dez_anos_sem_internet(tmp_path: Path) -> None:
    """Carga de 2010 a 2019 inteira: 10 blocos fechados, todos baixados pelo servidor falso."""
    respostas = {url_sgs(12, date(a, 1, 1), date(a, 12, 31)): b"[]" for a in range(2010, 2021)}
    with armazem_falso(tmp_path, respostas) as m:
        _quando(m, date(2020, 6, 1))
        fonte = BcbSgsFonte(
            m.armazem, calendario=calendario_2024(), divulgacoes=_sem_ipca, desde=date(2010, 1, 1), series=(CDI,)
        )
        resultados = [fonte.baixar(item) for item in fonte.pendentes(date(2020, 6, 1))]
    assert len(resultados) == 11 and all(r.ok for r in resultados)
    assert len(m.servidor.pedidos) == 11


# --- SGS: normalização e liberação ---------------------------------------------------------------


def _normalizar(  # type: ignore[no-untyped-def]
    tmp_path: Path, serie: SerieSgs, corpo: bytes, dia: date, cal: Calendario, divulgacoes=_sem_ipca
):
    ano = dia.year
    url = url_sgs(serie.codigo, date(ano, 1, 1), date(ano, 12, 31))
    with armazem_falso(tmp_path, {url: corpo}) as m:
        _quando(m, dia)
        fonte = BcbSgsFonte(m.armazem, calendario=cal, divulgacoes=divulgacoes, desde=date(ano, 1, 1), series=(serie,))
        for item in fonte.pendentes(dia):
            fonte.baixar(item)
        return fonte.normalizar(fonte.disponiveis())["macro"]


def test_cdi_liberado_no_pregao_seguinte(tmp_path: Path) -> None:
    df = _normalizar(tmp_path, CDI, recorte_sgs("sgs_12_2024T1.json", 2024), date(2024, 4, 1), calendario_2024())
    validar_schema(df, "macro", REGISTRO["macro"].schema)
    primeira = df.row(0, named=True)
    assert (primeira["serie"], primeira["data_ref"], primeira["valor"]) == (
        "cdi",
        date(2024, 1, 2),
        Decimal("0.043739"),
    )
    assert primeira["publicado_em"] == date(2024, 1, 2) and primeira["liberado_em"] == date(2024, 1, 3)
    sexta = df.filter(df["data_ref"] == date(2024, 2, 9)).row(0, named=True)
    assert sexta["liberado_em"] == date(2024, 2, 14)  # sexta antes do Carnaval -> quarta-feira de cinzas
    assert set(df["qualidade"]) == {"original"} and set(df["fonte"]) == {"bcb"} and set(df["carga_id"]) == {"c1"}


def test_meta_selic_descarta_vigencia_futura_pelo_dia_da_copia(tmp_path: Path) -> None:
    """Fixture real baixada em 2026-10-10: a série 432 vai até 04/11/2026 (próximo Copom)."""
    assert json.loads(ler("sgs_432_2026.json"))[-1]["data"] == "04/11/2026"
    cal = Calendario(_dias_uteis(date(2026, 1, 2), date(2026, 10, 9)), Feriados({}))
    df = _normalizar(tmp_path, META, ler("sgs_432_2026.json"), date(2026, 10, 10), cal)
    assert df["data_ref"].max() == date(2026, 10, 10)
    assert df.filter(df["data_ref"] > date(2026, 10, 10)).is_empty()
    assert (df["liberado_em"] == df["data_ref"]).all()  # vale a própria data (inclusive fim de semana)
    assert df.row(0, named=True)["valor"] == Decimal("15.00")


def test_corte_da_meta_selic_segue_o_dia_da_copia_e_nao_o_relogio(tmp_path: Path) -> None:
    """Uma cópia de 01/09/2026 corta em 01/09, mesmo normalizada depois (o corte nunca é `date.today()`)."""
    cal = Calendario(_dias_uteis(date(2026, 1, 2), date(2026, 10, 9)), Feriados({}))
    uma = _normalizar(tmp_path / "a", META, ler("sgs_432_2026.json"), date(2026, 9, 1), cal)
    assert uma["data_ref"].max() == date(2026, 9, 1)


def test_ipca_usa_a_data_de_divulgacao_do_calendario_do_ibge(tmp_path: Path) -> None:
    df = _normalizar(
        tmp_path, IPCA, recorte_sgs("sgs_433_2023_2024.json", 2024), date(2024, 4, 1), calendario_2024(),
        divulgacoes=lambda: DIVULGACOES,
    )  # fmt: skip
    janeiro = df.filter(df["data_ref"] == date(2024, 1, 1)).row(0, named=True)
    assert janeiro["valor"] == Decimal("0.42")
    assert janeiro["publicado_em"] == janeiro["liberado_em"] == date(2024, 2, 8)  # 9h, antes do fechamento
    assert janeiro["qualidade"] == "original"
    fevereiro = df.filter(df["data_ref"] == date(2024, 2, 1)).row(0, named=True)
    assert fevereiro["liberado_em"] == date(2024, 3, 12)


def test_ipca_sem_divulgacao_no_calendario_usa_a_defasagem_fixa(tmp_path: Path) -> None:
    df = _normalizar(
        tmp_path, IPCA, recorte_sgs("sgs_433_2023_2024.json", 2024), date(2024, 4, 1), calendario_2024(),
        divulgacoes=lambda: DivulgacoesIbge({}),
    )  # fmt: skip
    janeiro = df.filter(df["data_ref"] == date(2024, 1, 1)).row(0, named=True)
    # 15º pregão de fevereiro/2024 (Carnaval 12–13): 1–2, 5–9, 14–16, 19–23 -> 23/02; liberado no seguinte.
    assert janeiro["publicado_em"] == date(2024, 2, 23)
    assert janeiro["liberado_em"] == date(2024, 2, 26)
    assert janeiro["qualidade"] == "aproximado"


def test_disponiveis_uma_copia_por_serie_e_ano_e_a_aberta_vale_para_os_dois_anos(tmp_path: Path) -> None:
    """Indexado por (série, ano): a janela aberta 2025–2026 de 01/02/2026 é o bruto dos dois anos."""
    respostas = {url_sgs(12, date(2025, 1, 1), date(2026, 12, 31)): b"[]"}
    with armazem_falso(tmp_path, respostas) as m:
        fonte = BcbSgsFonte(
            m.armazem, calendario=calendario_2024(), divulgacoes=_sem_ipca, desde=date(2025, 1, 1), series=(CDI,)
        )
        _quando(m, date(2026, 2, 1))
        for item in fonte.pendentes(date(2026, 2, 1)):
            assert fonte.baixar(item).ok
        brutos = fonte.disponiveis()
        aberta = Copia("sgs/12", 2025, 2026, date(2026, 2, 1))
        assert sorted(brutos) == [AnoDaConsulta("sgs/12", 2025, aberta), AnoDaConsulta("sgs/12", 2026, aberta)]
        assert {consulta.copia for consulta in brutos} == {aberta}  # a chave leva a cópia que vale
        assert fonte.normalizar(brutos)["macro"].is_empty()


@pytest.mark.parametrize("ruim", [b'[{"erro": "x"}]', b'[{"data": "02/01/2026", "x": "1"}]'])
def test_copia_aberta_com_linha_sem_data_valor_cai_para_a_anterior(tmp_path: Path, ruim: bytes) -> None:
    """A linha fora do formato é `ErroFormatoMacro` (não KeyError): a cópia é pulada e vale a do dia anterior."""
    corpos = iter([b'[{"data": "02/01/2026", "valor": "0.05"}]', ruim])
    respostas = {url_sgs(12, date(2026, 1, 1), date(2026, 12, 31)): lambda: next(corpos)}
    with armazem_falso(tmp_path, respostas) as m:
        fonte = BcbSgsFonte(
            m.armazem, calendario=calendario_2024(), divulgacoes=_sem_ipca, desde=date(2026, 1, 1), series=(CDI,)
        )
        for dia in (date(2026, 5, 4), date(2026, 5, 5)):
            _quando(m, dia)
            for item in fonte.pendentes(dia):
                assert fonte.baixar(item).ok
        brutos = fonte.disponiveis()
    assert [c.copia for c in brutos] == [Copia("sgs/12", 2026, 2026, date(2026, 5, 4))]


def test_divulgacoes_do_calendario_por_fim_de_periodo() -> None:
    assert DIVULGACOES.datas.get((ProdutoIbge.IPCA, date(2024, 1, 31))) == date(2024, 2, 8)
    assert DIVULGACOES.datas.get((ProdutoIbge.PIB, date(2024, 3, 31))) == date(2024, 6, 4)


# --- Focus ---------------------------------------------------------------------------------------


def test_url_focus_filtra_indicadores_base_e_coleta() -> None:
    url = url_focus(2024, 2025)
    base = "https://olinda.bcb.gov.br/olinda/servico/Expectativas/versao/v1/odata/ExpectativasMercadoAnuais?"
    assert url.startswith(base)
    assert "+" not in url  # o Olinda recusa `+` como espaço (HTTP 400)
    for trecho in (
        "Indicador%20eq%20%27PIB%20Total%27",
        "Indicador%20eq%20%27C%C3%A2mbio%27",
        "baseCalculo%20eq%200",
        "Data%20ge%20%272024-01-01%27",
        "Data%20le%20%272025-12-31%27",
    ):
        assert trecho in url


def test_ler_focus_da_fixture_real() -> None:
    expectativas = ler_focus(ler("focus_anuais_2024_02.json"), Copia("focus/x", 2024, 2024), "fixture")
    assert len(expectativas) == 104
    assert {e.indicador for e in expectativas} == {"ipca", "selic", "pib", "cambio"}
    primeira = expectativas[0]
    assert (primeira.indicador, primeira.data_coleta, primeira.data_referencia) == ("cambio", date(2024, 2, 5), "2024")
    assert primeira.estatisticas["mediana"] == Decimal("4.92") and primeira.respondentes == 127


@pytest.mark.parametrize(
    ("troca", "mensagem"),
    [
        ({"baseCalculo": 1}, "fora da consulta"),
        ({"Indicador": "IGP-M"}, "fora da consulta"),
        ({"Data": "2023-12-29"}, "coleta fora"),
        ({"Mediana": "4,92"}, "não numérico"),
        ({"numeroRespondentes": 1.5}, "não inteiro"),
    ],
)
def test_ler_focus_recusa_linha_fora_da_consulta(troca: dict, mensagem: str) -> None:
    dados = json.loads(ler("focus_anuais_2024_02.json"))
    dados["value"][0].update(troca)
    with pytest.raises(ErroFormatoMacro, match=mensagem):
        ler_focus(json.dumps(dados).encode(), Copia("focus/x", 2024, 2024), "t")


def test_focus_liberado_no_primeiro_pregao_da_semana_seguinte_inclusive_segunda_de_carnaval(tmp_path: Path) -> None:
    with armazem_falso(tmp_path, {url_focus(2024, 2024): ler("focus_anuais_2024_02.json")}) as m:
        _quando(m, date(2024, 3, 1))
        fonte = BcbFocusFonte(m.armazem, calendario=calendario_2024(), desde=date(2024, 1, 1))
        for item in fonte.pendentes(date(2024, 3, 1)):
            assert fonte.baixar(item).ok
        df = fonte.normalizar(fonte.disponiveis())["focus"]
    validar_schema(df, "focus", REGISTRO["focus"].schema)
    liberacao = dict(df.select("data_coleta", "liberado_em").unique().iter_rows())
    assert liberacao[date(2024, 2, 5)] == liberacao[date(2024, 2, 9)] == date(2024, 2, 14)  # 12–13: Carnaval
    assert liberacao[date(2024, 2, 14)] == liberacao[date(2024, 2, 16)] == date(2024, 2, 19)
    assert liberacao[date(2024, 2, 23)] == date(2024, 2, 26)
    assert (df["publicado_em"] == df["liberado_em"]).all()  # 8h30, antes do fechamento
    assert df.select("indicador", "data_coleta", "data_referencia").is_unique().all()
