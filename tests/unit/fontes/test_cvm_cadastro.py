"""Fonte `cvm_cadastro`: FCA -> `empresas` (ticker <-> CNPJ por versão do FCA)."""

from datetime import date
from pathlib import Path

import polars as pl
import pytest
from fakes.armazem_falso import armazem_falso
from fakes.cvm_fixtures import AXIA, ENERGISA, calendario, respostas

from mercado.fontes.cvm_cadastro import CvmCadastroFonte, ler_empresas
from mercado.fontes.cvm_comum import ErroFormatoCvm
from mercado.tabelas.registro import REGISTRO
from mercado.tabelas.schemas import validar_schema


@pytest.fixture(scope="module")
def empresas(tmp_path_factory: pytest.TempPathFactory) -> pl.DataFrame:
    with armazem_falso(tmp_path_factory.mktemp("fca"), respostas(anuais=(("FCA", 2025), ("FCA", 2026)))) as m:
        fonte = CvmCadastroFonte(m.armazem, calendario(), desde=2025)
        for item in fonte.pendentes(date(2026, 10, 10)):
            assert fonte.baixar(item).ok
        return fonte.normalizar(fonte.disponiveis())["empresas"]


def test_troca_de_ticker_aparece_no_fca_que_a_registra(empresas: pl.DataFrame) -> None:
    validar_schema(empresas, "empresas", REGISTRO["empresas"].schema)
    axia = empresas.filter(pl.col("cnpj") == AXIA).sort("id_documento", "ticker")
    assert axia.select("ticker", "id_documento", "dt_refer", "publicado_em", "liberado_em", "classe_pn").rows() == [
        ("ELET3", 150856, date(2025, 1, 1), date(2025, 8, 11), date(2025, 8, 12), None),
        ("ELET5", 150856, date(2025, 1, 1), date(2025, 8, 11), date(2025, 8, 12), "PNA"),
        ("ELET6", 150856, date(2025, 1, 1), date(2025, 8, 11), date(2025, 8, 12), "PNB"),
        ("AXIA3", 159987, date(2026, 1, 1), date(2026, 7, 31), date(2026, 8, 3), None),  # sexta -> segunda
        ("AXIA7", 159987, date(2026, 1, 1), date(2026, 7, 31), date(2026, 8, 3), "PNC"),
    ]
    assert axia.filter(pl.col("ticker") == "AXIA3")["inicio"].to_list() == [date(1971, 9, 7)]
    assert set(empresas["qualidade"]) == {"original"} and set(empresas["fonte"]) == {"cvm_cadastro"}


def test_so_acoes_e_units_negociadas_em_bolsa(empresas: pl.DataFrame) -> None:
    energisa = empresas.filter((pl.col("cnpj") == ENERGISA) & (pl.col("dt_refer") == date(2026, 1, 1)))
    assert energisa.sort("ticker").select("ticker", "valor_mobiliario", "segmento").rows() == [
        ("ENGI11", "Units", "Nível 2 de Governança Corporativa"),
        ("ENGI3", "Ações Ordinárias", "Nível 2 de Governança Corporativa"),
        ("ENGI4", "Ações Preferenciais", "Nível 2 de Governança Corporativa"),
    ]  # debêntures e nota comercial ficam de fora
    assert energisa["setor"].unique().to_list() == ["Emp. Adm. Part. - Energia Elétrica"]


def _txt(colunas: tuple[str, ...], linhas: list[tuple[str | None, ...]]) -> pl.DataFrame:
    return pl.DataFrame(linhas, schema=dict.fromkeys(colunas, pl.String()), orient="row")


COLUNAS_VM = (
    "CNPJ_Companhia", "Data_Referencia", "Versao", "ID_Documento", "Nome_Empresarial", "Valor_Mobiliario",
    "Sigla_Classe_Acao_Preferencial", "Codigo_Negociacao", "Mercado", "Data_Inicio_Negociacao",
    "Data_Fim_Negociacao", "Segmento",
)  # fmt: skip


def _vm(
    ticker: str | None, mercado: str, inicio: str | None, fim: str | None, segmento: str, vm: str = "Ações Ordinárias"
):
    return (
        "08.402.943/0001-52",
        "2025-01-01",
        "1",
        "148223",
        "GUARARAPES",
        vm,
        None,
        ticker,
        mercado,
        inicio,
        fim,
        segmento,
    )


INDICE = _txt(
    ("CNPJ_CIA", "DT_REFER", "VERSAO", "ID_DOC", "DT_RECEB"),
    [("08.402.943/0001-52", "2025-01-01", "1", "148223", "2025-05-30")],
)
GERAL = _txt(("CNPJ_Companhia", "ID_Documento", "Setor_Atividade"), [("08.402.943/0001-52", "148223", "Têxtil")])


def test_ticker_repetido_no_mesmo_fca_vira_uma_linha_e_codigos_fora_do_padrao_saem() -> None:
    valores = _txt(COLUNAS_VM, [
        _vm("GUAR3", "Bolsa", "1973-05-14", None, "Básico"),
        _vm("GUAR3", "Bolsa", "2022-04-05", None, "Novo Mercado"),
        _vm("MEND3", "Bolsa", "1977-07-20", "2020-01-11", "Básico"),
        _vm("MEND3", "Balcão Não-Organizado", None, None, ""),  # outro mercado: fora
        _vm("XPTO3", "Bolsa", "2000-01-01", "2010-01-01", "Básico"),
        _vm("XPTO3", "Bolsa", "2011-01-01", "2015-06-30", "Básico"),
        _vm("NÃO HÁ", "Bolsa", None, None, "Básico"),
        _vm("SPRT3B", "Bolsa", None, None, "Básico"),
        _vm(None, "Bolsa", None, None, "Básico"),
        _vm("GUAR3", "Bolsa", "2001-01-01", None, "Básico", vm="Debêntures"),
    ])  # fmt: skip
    linhas = ler_empresas(INDICE, valores, GERAL, 2025, "t").sort("ticker")
    assert linhas.select("ticker", "inicio", "fim", "segmento", "setor", "publicado_em").rows() == [
        ("GUAR3", date(1973, 5, 14), None, "Novo Mercado", "Têxtil", date(2025, 5, 30)),
        ("MEND3", date(1977, 7, 20), date(2020, 1, 11), "Básico", "Têxtil", date(2025, 5, 30)),
        ("XPTO3", date(2000, 1, 1), date(2015, 6, 30), "Básico", "Têxtil", date(2025, 5, 30)),
    ]


def test_fca_sem_linha_no_indice_ou_de_outro_ano_e_recusado() -> None:
    valores = _txt(COLUNAS_VM, [_vm("GUAR3", "Bolsa", "1973-05-14", None, "Básico")])
    with pytest.raises(ErroFormatoCvm, match="sem linha no índice"):
        ler_empresas(INDICE.with_columns(pl.lit("1").alias("ID_DOC")), valores, GERAL, 2025, "t")
    with pytest.raises(ErroFormatoCvm, match="fora de 2024"):
        ler_empresas(INDICE, valores, GERAL, 2024, "t")
    with pytest.raises(ErroFormatoCvm, match="ID_Documento"):
        ler_empresas(INDICE, valores.with_columns(pl.lit("x").alias("ID_Documento")), GERAL, 2025, "t")


def test_disponiveis_e_pendentes_seguem_os_zips_anuais(tmp_path: Path) -> None:
    with armazem_falso(tmp_path, respostas(anuais=(("FCA", 2025),))) as m:
        fonte = CvmCadastroFonte(m.armazem, calendario(), desde=2025)
        itens = fonte.pendentes(date(2026, 10, 10))
        assert [(i.nome, i.datado) for i in itens] == [
            ("FCA/fca_cia_aberta_2025.zip", True),
            ("FCA/fca_cia_aberta_2026.zip", True),
        ]
        assert [fonte.baixar(i).ok for i in itens] == [True, False]  # 2026 sem fixture: falha, sem levantar
        assert [a.ano for a in fonte.disponiveis()] == [2025]
