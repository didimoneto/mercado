"""Regras dos indicadores fundamentalistas: parâmetros entregues ao SQL de `BaseEm.indicadores`."""

import re
from importlib.resources import files

import duckdb
import pytest

from mercado.regras import fundamentos
from mercado.tabelas.schemas import ESCALAS_CVM


def test_multiplicador_de_toda_escala_da_cvm() -> None:
    assert set(fundamentos.MULTIPLICADOR_ESCALA) == set(ESCALAS_CVM)
    assert fundamentos.MULTIPLICADOR_ESCALA == {"UNIDADE": 1, "MIL": 1000}


def test_parametros_sao_exatamente_os_que_o_sql_usa() -> None:
    sql = files("mercado.derivados").joinpath("indicadores.sql").read_text(encoding="utf-8")
    usados = set(re.findall(r"\$([a-z_]+)", sql))
    da_base_em = {"d", "tickers", "tpmerc_lote", "tipos_em_dinheiro"}
    assert usados - da_base_em == set(fundamentos.parametros_indicadores())


def test_padroes_casam_com_as_descricoes_reais_da_cvm() -> None:
    def casa(padrao: str, texto: str) -> bool:
        return re.match(fundamentos.regex_de_padrao(padrao), texto) is not None

    assert casa(fundamentos.PADRAO_EBIT, "Resultado Antes do Resultado Financeiro e dos Tributos")
    assert not casa(fundamentos.PADRAO_EBIT, "Resultado antes dos Tributos sobre o Lucro")  # 3.05 dos bancos
    assert casa(fundamentos.PADRAO_PATRIMONIO, "Patrimônio Líquido Consolidado")
    assert casa(fundamentos.PADRAO_PATRIMONIO, "Patrimonio Liquido")
    assert not casa(fundamentos.PADRAO_PATRIMONIO, "Provisões")  # 2.03 dos bancos
    assert casa(fundamentos.PADRAO_NAO_CONTROLADORES, "Participação dos Acionistas Não Controladores")


@pytest.mark.parametrize(
    ("descricao", "lucro"),
    [
        ("Lucro/Prejuízo Consolidado do Período", True),  # companhias (3.11) e Itaú (3.09)
        ("Lucro/Prejuízo do Período", True),  # individual
        ("Lucro ou Prejuízo Líquido Consolidado do Período", True),  # Bradesco (3.11)
        ("Lucro ou Prejuízo antes das Participações e Contribuições Estatutárias", False),  # Bradesco (3.09)
        ("Resultado Líquido das Operações Continuadas", False),
    ],
)
def test_padrao_do_lucro_do_periodo(descricao: str, lucro: bool) -> None:
    casa = re.match(fundamentos.regex_de_padrao(fundamentos.PADRAO_LUCRO), descricao) is not None
    antes = re.match(fundamentos.regex_de_padrao(fundamentos.PADRAO_LUCRO_ANTES), descricao) is not None
    assert (casa and not antes) is lucro
    controladora = fundamentos.regex_de_padrao(fundamentos.PADRAO_CONTROLADORA)
    assert re.match(controladora, "Atribuído a Sócios da Empresa Controladora")


def test_regex_de_padrao_tem_a_semantica_do_ilike_do_duckdb() -> None:
    textos = ["Patrimônio Líquido", "patrimonio liquido consolidado", "Patrim.nio", "Lucro (x) do Período", "a%b_c"]
    padroes = [fundamentos.PADRAO_PATRIMONIO, fundamentos.PADRAO_LUCRO, "a%b_c", "Patrim.nio"]
    con = duckdb.connect()
    for padrao in padroes:
        for texto in textos:
            esperado = con.execute("SELECT ? ILIKE ?", [texto, padrao]).fetchone()[0]  # type: ignore[index]
            assert (re.match(fundamentos.regex_de_padrao(padrao), texto) is not None) is esperado, (padrao, texto)


def test_sufixos_das_classes_do_valor_de_mercado() -> None:
    assert fundamentos.SUFIXOS_ON == ("3",)
    assert fundamentos.SUFIXOS_PN == ("4", "5", "6", "7", "8")
