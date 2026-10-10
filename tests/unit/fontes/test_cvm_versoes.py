"""Fonte `cvm_versoes`: versões anteriores das DFP/ITR pelo ENET (XML novo e antigo), sem o PDF.

As fixtures são documentos reais da Energisa (`tests/fixtures/cvm/LEIAME.md`). A validação cruzada é o teste
central: a última versão lida do XML tem de reproduzir o CSV oficial conta a conta, nos dois formatos.
"""

from dataclasses import replace
from datetime import date
from decimal import Decimal
from pathlib import Path

import polars as pl
import pytest
from fakes.armazem_falso import Montado, armazem_falso
from fakes.cvm_fixtures import ENERGISA, calendario, respostas, url_documento

from mercado.fontes.cvm_comum import SCHEMA_INDICE, ArquivoAnual, ErroFormatoCvm, uma_linha_por_conta
from mercado.fontes.cvm_demonstracoes import CvmDemonstracoesFonte
from mercado.fontes.cvm_versoes import (
    ContextoDocumento,
    CvmVersoesFonte,
    ResumoVersoes,
    VersaoDocumento,
    comparar_com_csv,
    ler_documento,
    numero_br,
    versoes_anteriores,
)
from mercado.raw.armazem import ResultadoDownload
from mercado.tabelas.registro import REGISTRO
from mercado.tabelas.schemas import validar_schema

CAL = calendario()
ANUAIS = (("DFP", 2010), ("DFP", 2025), ("ITR", 2011), ("ITR", 2025))
DOCUMENTOS = (155325, 155361, 152753, 12474, 14440, 5374)


class Base:
    """Armazém falso com os ZIPs DFP/ITR e os documentos das fixtures, e as duas fontes."""

    def __init__(self, m: Montado):
        self.m = m
        self.csv = CvmDemonstracoesFonte(m.armazem, CAL)
        for conjunto, ano in ANUAIS:
            m.armazem.obter("cvm_demonstracoes", ArquivoAnual(conjunto, ano).url, ArquivoAnual(conjunto, ano).nome)
        self.brutos = self.csv.disponiveis()
        self.indice = self.csv.indice(self.brutos)
        self.versoes = CvmVersoesFonte(m.armazem, CAL)

    def contexto(self, id_doc: int) -> ContextoDocumento:
        linha = self.indice.filter(pl.col("id_doc") == id_doc).row(0, named=True)
        return ContextoDocumento(
            linha["cnpj"], linha["tipo"], linha["dt_refer"], linha["versao"], id_doc, linha["dt_receb"]
        )

    def bruto(self, id_doc: int) -> ResultadoDownload:
        contexto = self.contexto(id_doc)
        return self.versoes.baixar(self.versoes.item(VersaoDocumento(contexto.tipo, contexto.dt_refer.year, id_doc)))

    def csv_do_documento(self, id_doc: int) -> pl.DataFrame:
        contexto = self.contexto(id_doc)
        arquivo = next(a for a in self.brutos if a.conjunto == contexto.tipo and a.ano == contexto.dt_refer.year)
        contas = self.csv.ler_ano(arquivo, self.brutos[arquivo]).demonstracoes
        return contas.filter((pl.col("cnpj") == contexto.cnpj) & (pl.col("dt_refer") == contexto.dt_refer))


@pytest.fixture(scope="module")
def base(tmp_path_factory: pytest.TempPathFactory):
    with armazem_falso(tmp_path_factory.mktemp("cvm_versoes"), respostas(anuais=ANUAIS, documentos=DOCUMENTOS)) as m:
        yield Base(m)


def _contas(base: Base, id_doc: int) -> pl.DataFrame:
    documento = ler_documento(base.m.armazem, base.bruto(id_doc), base.contexto(id_doc))
    return uma_linha_por_conta(documento.contas)[0]


# --- validação cruzada: XML x CSV -----------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("id_doc", "formato"),
    [
        (155361, "novo"),  # DFP 2025 v3
        (152753, "novo"),  # ITR 3T2025 v1
        (14440, "antigo"),  # ITR 3T2011 v2
        (5374, "antigo"),  # DFP 2010 v1
    ],
)
def test_ultima_versao_lida_do_xml_bate_com_o_csv_conta_a_conta(base: Base, id_doc: int, formato: str) -> None:
    documento = ler_documento(base.m.armazem, base.bruto(id_doc), base.contexto(id_doc))
    assert documento.formato == formato
    contas, _ = uma_linha_por_conta(documento.contas)
    csv = base.csv_do_documento(id_doc)
    assert csv.height > 400
    assert comparar_com_csv(contas, csv) == []
    # e as linhas são as mesmas (não só os valores): período, datas, descrição e escala
    chave = ["demonstracao", "consolidado", "cd_conta", "periodo"]
    colunas = [*chave, "dt_ini_exerc", "dt_fim_exerc", "ds_conta", "escala"]
    assert contas.select(colunas).sort(chave).equals(csv.select(colunas).sort(chave))
    # conta fixa: só o lucro por ação (3.99...) diverge (fixa no XML, livre no CSV)
    juntas = contas.join(csv, on=chave, suffix="_csv").filter(pl.col("conta_fixa") != pl.col("conta_fixa_csv"))
    assert all(conta.startswith("3.99") for conta in juntas["cd_conta"])


def test_versao_original_difere_do_csv_so_onde_houve_reapresentacao(base: Base) -> None:
    diferencas = comparar_com_csv(_contas(base, 155325), base.csv_do_documento(155325))
    assert diferencas == [
        "DFC_MI individual 6.03.02 (acumulado): XML -269592000.0000000000 x CSV -3019851000.0000000000",
        "DFC_MI individual 6.03.03 (acumulado): XML -3991730000.0000000000 x CSV -1241471000.0000000000",
        "DFC_MI consolidado 6.03.02 (acumulado): XML -5632201000.0000000000 x CSV -8382460000.0000000000",
        "DFC_MI consolidado 6.03.03 (acumulado): XML -6267102000.0000000000 x CSV -3516843000.0000000000",
    ]
    antiga = comparar_com_csv(_contas(base, 12474), base.csv_do_documento(12474))  # ITR 3T2011 v1 x v2
    assert "BPA consolidado 1 (saldo): XML 4067884000.0000000000 x CSV 4081493000.0000000000" in antiga


def test_formato_antigo_valor_conta_n_e_o_periodo_n(base: Base) -> None:
    """ITR 3T2011: períodos 2 (trimestre 07–09/2011) e 4 (acumulado 2011) terminam em 30/09; o balanço está no 2."""
    contas = _contas(base, 14440)
    receita = contas.filter((pl.col("cd_conta") == "3.01") & pl.col("consolidado")).sort("periodo")
    assert receita.select("periodo", "dt_ini_exerc", "vl_conta").rows() == [
        ("acumulado", date(2011, 1, 1), Decimal("1747876")),
        ("trimestre", date(2011, 7, 1), Decimal("584612")),
    ]
    ativo = contas.filter((pl.col("cd_conta") == "1") & pl.col("consolidado") & (pl.col("demonstracao") == "BPA"))
    assert ativo.select("periodo", "vl_conta").rows() == [("saldo", Decimal("4081493"))]


def test_capital_dos_dois_formatos_com_a_escala_do_documento(base: Base) -> None:
    novo = ler_documento(base.m.armazem, base.bruto(155325), base.contexto(155325)).capital
    assert novo is not None and (novo.escala_qtd, novo.qtd_on, novo.tesouraria_pn) == ("UNIDADE", 975954372, 3319688)
    antigo = ler_documento(base.m.armazem, base.bruto(12474), base.contexto(12474)).capital
    assert antigo is not None
    assert (antigo.escala_qtd, antigo.qtd_on, antigo.qtd_pn, antigo.qtd_total) == ("MIL", 522604, 577253, 1099857)


def test_xml_de_outra_versao_que_a_do_indice_e_recusado(base: Base) -> None:
    contexto = replace(base.contexto(155325), versao=2)
    with pytest.raises(ErroFormatoCvm, match="índice diz"):
        ler_documento(base.m.armazem, base.bruto(155325), contexto)


@pytest.mark.parametrize(
    ("texto", "valor"),
    [("33.042.568", Decimal(33042568)), ("-1.234", Decimal(-1234)), ("32399315", Decimal(32399315)),
     ("0,95", Decimal("0.95")), ("-2.121.831", Decimal(-2121831)), ("", Decimal(0))],
)  # fmt: skip
def test_numero_pt_br(texto: str, valor: Decimal) -> None:
    assert numero_br(texto, "t") == valor


@pytest.mark.parametrize("texto", ["1.23", "1,234,5", "12.34.567", "abc", "1e5"])
def test_numero_fora_do_formato_e_recusado(texto: str) -> None:
    with pytest.raises(ErroFormatoCvm, match="pt-BR"):
        numero_br(texto, "t")


# --- fila de downloads ------------------------------------------------------------------------------------


def test_url_vem_do_id_doc_em_https() -> None:
    versao = VersaoDocumento("DFP", 2025, 155325)
    assert versao.url == (
        "https://www.rad.cvm.gov.br/ENETCONSULTA/frmDownloadDocumento.aspx"
        "?CodigoInstituicao=1&NumeroSequencialDocumento=155325"
    )
    assert versao.nome == "DFP/2025/155325.zip"
    assert VersaoDocumento.do_caminho("cvm_versoes/DFP/2025/155325.zip") == versao
    assert VersaoDocumento.do_caminho("cvm_versoes/DFP/2025/155325.pdf") is None


def test_anteriores_sao_as_versoes_menores_que_a_ultima_do_documento(base: Base) -> None:
    anteriores = versoes_anteriores(base.indice)
    energisa_2025 = anteriores.filter((pl.col("cnpj") == ENERGISA) & (pl.col("dt_refer") == date(2025, 12, 31)))
    assert energisa_2025["versao"].to_list() == [1, 2]
    assert anteriores.filter(pl.col("id_doc") == 5374).is_empty()  # DFP 2010: versão única


def _indice_sintetico() -> pl.DataFrame:
    linhas = [
        ("11111111000111", "ITR", date(2020, 3, 31), 1, 101, date(2020, 5, 1)),
        ("11111111000111", "ITR", date(2020, 3, 31), 2, 102, date(2020, 6, 1)),
        ("22222222000122", "DFP", date(2021, 12, 31), 1, 201, date(2022, 3, 1)),
        ("22222222000122", "DFP", date(2021, 12, 31), 2, 202, date(2022, 4, 1)),
        ("33333333000133", "DFP", date(2024, 12, 31), 1, 301, date(2025, 3, 1)),
        ("33333333000133", "DFP", date(2024, 12, 31), 2, 302, date(2025, 3, 2)),
        ("33333333000133", "DFP", date(2024, 12, 31), 3, 303, date(2025, 3, 3)),
    ]
    schema = {c: t for c, t in SCHEMA_INDICE.items() if c != "denominacao"}
    return pl.DataFrame(linhas, schema=schema, orient="row")


def test_pendentes_prioritarios_primeiro_retomavel_e_limitado(tmp_path: Path) -> None:
    with armazem_falso(tmp_path) as m:
        indice = _indice_sintetico()
        fonte = CvmVersoesFonte(m.armazem, CAL, prioritarios={"11111111000111"})
        pendentes = fonte.pendentes(date(2026, 1, 1), indice)
        ids = [VersaoDocumento.do_caminho(f"cvm_versoes/{i.nome}").id_doc for i in pendentes]  # type: ignore[union-attr]
        assert ids == [101, 301, 302, 201]  # prioritária; depois da referência mais recente para a mais antiga
        assert [i.url for i in fonte.pendentes(date(2023, 1, 1), indice)] == [
            VersaoDocumento("ITR", 2020, 101).url,
            VersaoDocumento("DFP", 2021, 201).url,
        ]
        m.servidor.respostas[VersaoDocumento("DFP", 2024, 301).url] = (
            Path(__file__).parents[2] / "fixtures" / "cvm" / "enet_155325.zip"
        ).read_bytes()
        for item in fonte.pendentes(date(2026, 1, 1), indice):
            fonte.baixar(item)  # 301 ok; os outros 404 (falha, voltam na próxima carga)
        assert [i.url for i in fonte.pendentes(date(2026, 1, 1), indice)] == [
            VersaoDocumento(*v).url for v in (("ITR", 2020, 101), ("DFP", 2024, 302), ("DFP", 2021, 201))
        ]
        limitada = CvmVersoesFonte(m.armazem, CAL, maximo=2)
        assert len(limitada.pendentes(date(2026, 1, 1), indice)) == 2


def test_download_descarta_o_pdf_antes_de_registrar(base: Base) -> None:
    bruto = base.bruto(155325)
    nomes = base.m.armazem.listar_zip(bruto)
    assert not [n for n in nomes if n.endswith(".pdf")] and "015253DFP31-12-2025v1.xml" in nomes
    linha = [x for x in base.m.armazem.manifesto("cvm_versoes") if x.caminho.endswith("/155325.zip")][-1]
    assert linha.bytes == bruto.caminho.stat().st_size


def test_normalizar_le_as_versoes_e_um_documento_ruim_nao_interrompe(tmp_path: Path) -> None:
    corpo = respostas(anuais=(("DFP", 2025),), documentos=(155325,))
    corpo[url_documento(155325).replace("155325", "155355")] = corpo[url_documento(155325)]  # v2 com o XML da v1
    with armazem_falso(tmp_path, corpo) as m:
        csv = CvmDemonstracoesFonte(m.armazem, CAL)
        bruto = m.armazem.obter("cvm_demonstracoes", ArquivoAnual("DFP", 2025).url, ArquivoAnual("DFP", 2025).nome)
        indice = csv.indice({ArquivoAnual("DFP", 2025): bruto})
        fonte = CvmVersoesFonte(m.armazem, CAL)
        for item in fonte.pendentes(date(2026, 10, 10), indice):
            fonte.baixar(item)  # Energisa v1 e v2 (a "v2" tem o XML da v1); Bradesco v1 404
        resumo = ResumoVersoes()
        tabelas = fonte.normalizar(fonte.disponiveis(), indice, resumo=resumo)
    assert resumo.lidas == 1 and list(resumo.erros) == [155355] and "índice diz" in resumo.erros[155355]
    contas = tabelas["demonstracoes"]
    validar_schema(contas, "demonstracoes", REGISTRO["demonstracoes"].schema)
    validar_schema(tabelas["capital"], "capital", REGISTRO["capital"].schema)
    assert contas.select(
        "cnpj", "versao", "id_doc", "publicado_em", "liberado_em", "qualidade", "fonte"
    ).unique().rows() == [(ENERGISA, 1, 155325, date(2026, 3, 12), date(2026, 3, 13), "original", "cvm_versoes")]
    assert tabelas["capital"].select("versao", "escala_qtd", "qtd_on").rows() == [(1, "UNIDADE", 975954372)]
