"""Fonte `cvm_demonstracoes`: índice e CSVs DFP/ITR (última versão) -> `demonstracoes` e `capital`."""

import io
import zipfile
from datetime import date
from decimal import Decimal
from pathlib import Path

import polars as pl
import pytest
from fakes.armazem_falso import armazem_falso
from fakes.cvm_fixtures import BRADESCO, ENERGISA, bytes_anual, calendario

from mercado.fontes.cvm_comum import ArquivoAnual, ErroFormatoCvm, uma_linha_por_conta
from mercado.fontes.cvm_demonstracoes import (
    CvmDemonstracoesFonte,
    inferir_escala_qtd,
    ler_capital,
    ler_contas,
    ler_indice,
    lucros_do_periodo,
)
from mercado.raw.armazem import ResultadoDownload
from mercado.tabelas.registro import REGISTRO
from mercado.tabelas.schemas import validar_schema

CAL = calendario()


def _ano(tmp_path: Path, conjunto: str, ano: int, conteudo: bytes | None = None):
    arquivo = ArquivoAnual(conjunto, ano)
    m = armazem_falso(tmp_path, {arquivo.url: conteudo or bytes_anual(conjunto, ano)})
    montado = m.__enter__()
    fonte = CvmDemonstracoesFonte(montado.armazem, CAL)
    bruto: ResultadoDownload = montado.armazem.obter("cvm_demonstracoes", arquivo.url, arquivo.nome)
    return m, fonte, arquivo, bruto


@pytest.fixture
def dfp_2025(tmp_path: Path):
    m, fonte, arquivo, bruto = _ano(tmp_path, "DFP", 2025)
    yield fonte.ler_ano(arquivo, bruto)
    m.__exit__(None, None, None)


@pytest.fixture
def itr_2011(tmp_path: Path):
    m, fonte, arquivo, bruto = _ano(tmp_path, "ITR", 2011)
    yield fonte.ler_ano(arquivo, bruto)
    m.__exit__(None, None, None)


def _conta(df: pl.DataFrame, **filtros: object) -> pl.DataFrame:
    return df.filter(pl.all_horizontal(pl.col(c) == v for c, v in filtros.items()))


# --- DFP 2025 (Energisa reapresentada 3 vezes, Bradesco 2) -------------------------------------------------


def test_indice_tem_todas_as_versoes_e_os_csvs_so_a_ultima(dfp_2025) -> None:
    indice = dfp_2025.indice
    assert _conta(indice, cnpj=ENERGISA).select("versao", "id_doc", "dt_receb").rows() == [
        (1, 155325, date(2026, 3, 12)),
        (2, 155355, date(2026, 3, 13)),
        (3, 155361, date(2026, 3, 13)),
    ]
    assert _conta(indice, cnpj=BRADESCO)["versao"].to_list() == [1, 2]
    contas = dfp_2025.demonstracoes
    validar_schema(contas, "demonstracoes", REGISTRO["demonstracoes"].schema)
    assert contas.group_by("cnpj").agg(pl.col("versao").unique()).sort("cnpj").rows() == [
        (ENERGISA, [3]),
        (BRADESCO, [2]),
    ]
    energisa = _conta(contas, cnpj=ENERGISA)
    assert set(energisa["id_doc"]) == {155361}
    assert set(energisa["publicado_em"]) == {date(2026, 3, 13)}  # sexta
    assert set(energisa["liberado_em"]) == {date(2026, 3, 16)}  # o pregão seguinte
    assert set(contas["qualidade"]) == {"original"} and set(contas["fonte"]) == {"cvm_demonstracoes"}
    assert dfp_2025.sem_indice == 0


def test_so_o_periodo_do_proprio_documento_com_valor_e_escala(dfp_2025) -> None:
    energisa = _conta(dfp_2025.demonstracoes, cnpj=ENERGISA)
    assert set(energisa.select("demonstracao", "periodo").unique().rows()) == {
        ("BPA", "saldo"), ("BPP", "saldo"), ("DRE", "acumulado"), ("DFC_MI", "acumulado"), ("DVA", "acumulado"),
    }  # fmt: skip
    receita = _conta(energisa, demonstracao="DRE", consolidado=True, cd_conta="3.01").row(0, named=True)
    assert receita["vl_conta"] == Decimal("35441353") and receita["escala"] == "MIL"  # o ÚLTIMO; o PENÚLTIMO fica fora
    assert (receita["dt_ini_exerc"], receita["dt_fim_exerc"]) == (date(2025, 1, 1), date(2025, 12, 31))
    assert receita["conta_fixa"] and receita["ds_conta"] == "Receita de Venda de Bens e/ou Serviços"
    ativo = _conta(energisa, demonstracao="BPA", consolidado=True, cd_conta="1").row(0, named=True)
    assert ativo["dt_ini_exerc"] is None and ativo["dt_fim_exerc"] == date(2025, 12, 31)


def test_capital_com_escala_inferida_do_lucro_por_acao(dfp_2025) -> None:
    capital = dfp_2025.capital
    validar_schema(capital, "capital", REGISTRO["capital"].schema)
    energisa = _conta(capital, cnpj=ENERGISA).row(0, named=True)
    assert (energisa["versao"], energisa["qtd_on"], energisa["qtd_pn"], energisa["tesouraria_total"]) == (
        3, 975954372, 1542412758, 4149610,
    )  # fmt: skip
    assert energisa["escala_qtd"] == "UNIDADE"  # confere com o EscalaQtdAcoes=1 do XML da mesma DFP


# --- ITR 2011 (formato antigo nos documentos; CSV com trimestre e acumulado) ---------------------------------


def test_itr_traz_trimestre_e_acumulado_na_dre_e_so_acumulado_no_1o_trimestre(itr_2011) -> None:
    dre = _conta(itr_2011.demonstracoes, cnpj=ENERGISA, demonstracao="DRE", consolidado=True, cd_conta="3.01")
    assert dre.sort("dt_refer", "periodo").select(
        "dt_refer", "versao", "periodo", "dt_ini_exerc", "vl_conta"
    ).rows() == [
        (date(2011, 3, 31), 2, "acumulado", date(2011, 1, 1), Decimal("575918")),
        (date(2011, 6, 30), 3, "acumulado", date(2011, 1, 1), Decimal("1163264")),
        (date(2011, 6, 30), 3, "trimestre", date(2011, 4, 1), Decimal("587346")),
        (date(2011, 9, 30), 2, "acumulado", date(2011, 1, 1), Decimal("1747876")),
        (date(2011, 9, 30), 2, "trimestre", date(2011, 7, 1), Decimal("584612")),
    ]
    dfc = _conta(itr_2011.demonstracoes, demonstracao="DFC_MI")
    assert set(dfc["periodo"]) == {"acumulado"}
    assert itr_2011.capital.is_empty()  # composição do capital só nos ZIPs de 2020 em diante


# --- validações ---------------------------------------------------------------------------------------------


def _indice_txt(linhas: list[list[str]]) -> pl.DataFrame:
    colunas = ["CNPJ_CIA", "DT_REFER", "VERSAO", "DENOM_CIA", "CATEG_DOC", "ID_DOC", "DT_RECEB"]
    return pl.DataFrame(linhas, schema=colunas, orient="row")


def test_indice_recusa_categoria_ano_versao_e_repeticao() -> None:
    ok = ["00.864.214/0001-06", "2025-12-31", "1", "X", "DFP", "10", "2026-03-12"]
    assert ler_indice(_indice_txt([ok]), "DFP", 2025, "t").row(0) == (
        ENERGISA, "DFP", date(2025, 12, 31), 1, 10, date(2026, 3, 12), "X",
    )  # fmt: skip
    with pytest.raises(ErroFormatoCvm, match="CATEG_DOC"):
        ler_indice(_indice_txt([ok]), "ITR", 2025, "t")
    with pytest.raises(ErroFormatoCvm, match="fora de 2024"):
        ler_indice(_indice_txt([ok]), "DFP", 2024, "t")
    with pytest.raises(ErroFormatoCvm, match="VERSAO"):
        ler_indice(_indice_txt([[*ok[:2], "v1", *ok[3:]]]), "DFP", 2025, "t")


def test_versao_entregue_duas_vezes_fica_a_entrega_mais_recente(caplog: pytest.LogCaptureFixture) -> None:
    """INTER DFP 2021: a v1 entregue em 20/04 (ID 113859) e de novo em 26/04/2022 (ID 113966)."""
    primeira = ["42.737.954/0001-21", "2021-12-31", "1", "INTER", "DFP", "113859", "2022-04-20"]
    segunda = [*primeira[:5], "113966", "2022-04-26"]
    indice = ler_indice(_indice_txt([segunda, primeira]), "DFP", 2021, "t")
    assert indice.select("versao", "id_doc", "dt_receb").rows() == [(1, 113966, date(2022, 4, 26))]
    assert "113859" in caplog.text


def _contas_txt(linhas: list[tuple[str, ...]], com_inicio: bool = True) -> pl.DataFrame:
    colunas = ["CNPJ_CIA", "DT_REFER", "VERSAO", "ESCALA_MOEDA", "ORDEM_EXERC", "DT_FIM_EXERC",
               "CD_CONTA", "DS_CONTA", "VL_CONTA", "ST_CONTA_FIXA"]  # fmt: skip
    if com_inicio:
        colunas.append("DT_INI_EXERC")
    return pl.DataFrame(linhas, schema=colunas, orient="row")


def _linha(conta: str, desc: str, valor: str, *, inicio: str = "2025-01-01", ordem: str = "ÚLTIMO") -> tuple[str, ...]:
    return ("00.864.214/0001-06", "2025-09-30", "1", "MIL", ordem, "2025-09-30", conta, desc, valor, "N", inicio)


def test_conta_repetida_no_documento_fica_uma_vez_e_e_contada() -> None:
    contas = ler_contas(
        _contas_txt([
            _linha("6.03.02", "Efeito caixa - cessão de quotas", "0.0000000000"),
            _linha("6.03.02", "Efeito caixa - cessão de cotas", "0.0000000000"),
            _linha("6.03.03", "Outros", "-1.5000000000"),
            _linha("6.03.03", "Outros", "-9.0000000000", ordem="PENÚLTIMO"),
        ]),
        "ITR", "DFC_MI", False, "t",
    )  # fmt: skip
    unicas, repetidas = uma_linha_por_conta(contas.with_columns(pl.lit(1, pl.Int64).alias("id_doc")))
    assert repetidas == 1
    assert unicas.sort("cd_conta").select("cd_conta", "ds_conta", "vl_conta").rows() == [
        ("6.03.02", "Efeito caixa - cessão de cotas", Decimal(0)),
        ("6.03.03", "Outros", Decimal("-1.5")),
    ]


@pytest.mark.parametrize(
    ("linha", "mensagem"),
    [
        (_linha("3.01", "R", "1,5"), "VL_CONTA"),
        (_linha("3.01", "R", "1.12345678901"), "VL_CONTA"),  # mais casas que o tipo: recusado, nunca arredondado
        (
            (
                "00.864.214/0001-06",
                "2025-09-30",
                "1",
                "BILHAO",
                "ÚLTIMO",
                "2025-09-30",
                "3",
                "R",
                "1",
                "N",
                "2025-01-01",
            ),
            "ESCALA",
        ),
        (
            ("00.864.214/0001-06", "2025-09-30", "1", "MIL", "ÚLTIMO", "2025-09-30", "3", "R", "1", "X", "2025-01-01"),
            "ST_CONTA_FIXA",
        ),
    ],
)
def test_contas_fora_do_formato_sao_recusadas(linha: tuple[str, ...], mensagem: str) -> None:
    with pytest.raises(ErroFormatoCvm, match=mensagem):
        ler_contas(_contas_txt([linha]), "ITR", "DRE", False, "t")


def test_dt_ini_exerc_so_nas_demonstracoes_de_fluxo() -> None:
    with pytest.raises(ErroFormatoCvm, match="DT_INI_EXERC inesperada"):
        ler_contas(_contas_txt([_linha("1", "Ativo", "1")]), "ITR", "BPA", False, "t")
    with pytest.raises(ErroFormatoCvm, match="DT_INI_EXERC ausente"):
        ler_contas(_contas_txt([_linha("3", "R", "1")[:-1]], com_inicio=False), "ITR", "DRE", False, "t")


def _capital_e_contas(qtd_total: int, lucro_mil: str, lpa: str | None) -> tuple[pl.DataFrame, pl.DataFrame]:
    doc = {"cnpj": ENERGISA, "tipo": "DFP", "dt_refer": date(2025, 12, 31), "versao": 1}
    capital = pl.DataFrame([{**doc, "qtd_on": qtd_total, "qtd_pn": 0, "qtd_total": qtd_total,
                             "tesouraria_on": 0, "tesouraria_pn": 0, "tesouraria_total": 0}])  # fmt: skip
    linhas = [{**doc, "demonstracao": "DRE", "periodo": "acumulado", "consolidado": True, "cd_conta": "3.11",
               "ds_conta": "Lucro/Prejuízo Consolidado do Período", "vl_conta": Decimal(lucro_mil),
               "escala": "MIL"}]  # fmt: skip
    if lpa is not None:
        linhas.append({**linhas[0], "cd_conta": "3.99.01.01", "ds_conta": "ON", "vl_conta": Decimal(lpa)})
    return capital, pl.DataFrame(linhas)


@pytest.mark.parametrize(
    ("qtd_total", "lpa", "escala"),
    [
        (1_000_000_000, "1.00", "UNIDADE"),  # lucro R$ 1 bi ÷ R$ 1,00 por ação = 1 bi de ações
        (1_000_000, "1.00", "MIL"),  # a companhia informou em milhares
        (10_000_000, "1.00", None),  # razão 100: nem unidade nem milhar
        (1_000_000_000, None, None),  # sem lucro por ação
    ],
)
def test_escala_das_quantidades_inferida_do_lucro_por_acao(qtd_total: int, lpa: str | None, escala: str | None) -> None:
    capital, contas = _capital_e_contas(qtd_total, "1000000", lpa)
    assert inferir_escala_qtd(capital, contas)["escala_qtd"].to_list() == [escala]


def test_linha_sem_a_versao_no_indice_e_descartada_e_contada(tmp_path: Path) -> None:
    original = zipfile.ZipFile(io.BytesIO(bytes_anual("DFP", 2025)))
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as novo:
        for nome in original.namelist():
            conteudo = original.read(nome)
            if nome == "dfp_cia_aberta_2025.csv":  # tira a v2 do Bradesco (a versão dos CSVs) do índice
                conteudo = b"\r\n".join(
                    linha
                    for linha in conteudo.split(b"\r\n")
                    if not linha.startswith(b"60.746.948/0001-12;2025-12-31;2;")
                )
            novo.writestr(nome, conteudo)
    m, fonte, arquivo, bruto = _ano(tmp_path, "DFP", 2025, buf.getvalue())
    try:
        ano = fonte.ler_ano(arquivo, bruto)
    finally:
        m.__exit__(None, None, None)
    assert ano.sem_indice > 0
    assert set(ano.demonstracoes["cnpj"]) == {ENERGISA}


def test_ler_ano_devolve_as_duas_tabelas_no_schema(tmp_path: Path) -> None:
    m, fonte, arquivo, bruto = _ano(tmp_path, "DFP", 2025)
    try:
        assert list(fonte.disponiveis()) == [arquivo]
        ano = fonte.ler_ano(arquivo, fonte.disponiveis()[arquivo])
    finally:
        m.__exit__(None, None, None)
    validar_schema(ano.demonstracoes, "demonstracoes", REGISTRO["demonstracoes"].schema)
    validar_schema(ano.capital, "capital", REGISTRO["capital"].schema)
    assert not ano.demonstracoes.is_empty() and not ano.capital.is_empty()


def test_indice_de_um_ano_fora_do_formato_nao_impede_os_outros(tmp_path: Path) -> None:
    ruim = io.BytesIO()
    with zipfile.ZipFile(ruim, "w") as z:
        z.writestr("dfp_cia_aberta_2010.csv", b"CNPJ_CIA;DT_REFER\r\n1;2\r\n")
    corpo = {ArquivoAnual("DFP", 2010).url: ruim.getvalue(), ArquivoAnual("DFP", 2025).url: bytes_anual("DFP", 2025)}
    with armazem_falso(tmp_path, corpo) as m:
        fonte = CvmDemonstracoesFonte(m.armazem, CAL)
        for ano in (2010, 2025):
            m.armazem.obter("cvm_demonstracoes", ArquivoAnual("DFP", ano).url, ArquivoAnual("DFP", ano).nome)
        indice = fonte.indice(fonte.disponiveis())
    assert set(indice["dt_refer"].dt.year()) == {2025}


def test_capital_aceita_tesouraria_negativa_como_informada() -> None:
    colunas = ["CNPJ_CIA", "DT_REFER", "VERSAO", "QT_ACAO_ORDIN_CAP_INTEGR", "QT_ACAO_PREF_CAP_INTEGR",
               "QT_ACAO_TOTAL_CAP_INTEGR", "QT_ACAO_ORDIN_TESOURO", "QT_ACAO_PREF_TESOURO",
               "QT_ACAO_TOTAL_TESOURO"]  # fmt: skip
    linha = ["16.590.234/0001-76", "2020-06-30", "1", "90954", "0", "90954", "-65", "0", "-65"]
    capital = ler_capital(pl.DataFrame([linha], schema=colunas, orient="row"), "ITR", "t")
    assert capital.select("qtd_on", "tesouraria_on", "tesouraria_total").row(0) == (90954, -65, -65)
    with pytest.raises(ErroFormatoCvm, match="não inteira"):
        ler_capital(pl.DataFrame([[*linha[:3], "1.5", *linha[4:]]], schema=colunas, orient="row"), "ITR", "t")


def test_lucro_do_periodo_pelo_plano_de_contas() -> None:
    doc = {"cnpj": "1", "tipo": "ITR", "dt_refer": date(2025, 9, 30), "versao": 1, "consolidado": True}
    contas = pl.DataFrame([
        {**doc, "cd_conta": "3.09", "ds_conta": "Lucro ou Prejuízo antes das Participações", "vl_conta": 1},
        {**doc, "cd_conta": "3.11", "ds_conta": "Lucro ou Prejuízo Líquido Consolidado do Período", "vl_conta": 2},
        {**doc, "cd_conta": "3.11.01", "ds_conta": "Atribuído aos Sócios da Empresa Controladora", "vl_conta": 3},
        {**doc, "cnpj": "2", "cd_conta": "3.09", "ds_conta": "Lucro/Prejuízo Consolidado do Período", "vl_conta": 4},
        {**doc, "cnpj": "3", "cd_conta": "3.11", "ds_conta": "Lucro/Prejuízo do Período", "vl_conta": 5},
        {**doc, "cnpj": "3", "cd_conta": "3.99", "ds_conta": "Lucro por Ação - (R$ / Ação)", "vl_conta": 6},
    ])  # fmt: skip
    assert lucros_do_periodo(contas).sort("cnpj").select("cnpj", "cd_conta", "vl_conta").rows() == [
        ("1", "3.11.01", 3),  # a controladora do lucro (o 3.09 "antes de" fica de fora)
        ("2", "3.09", 4),  # plano do Itaú, sem a subconta da controladora
        ("3", "3.11", 5),
    ]
