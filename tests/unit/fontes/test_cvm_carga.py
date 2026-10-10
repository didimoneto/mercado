"""Cargas da CVM: marca das versões depois de uma indisponível (`revisado`), escala do capital e carga anual."""

import io
import zipfile
from datetime import date
from decimal import Decimal
from pathlib import Path

import polars as pl
from fakes.armazem_falso import armazem_falso
from fakes.cvm_fixtures import calendario, respostas

from mercado.fontes.cvm import carregar_anual, marcar_revisado, versoes_sem_original
from mercado.fontes.cvm_cadastro import CvmCadastroFonte
from mercado.fontes.cvm_comum import SCHEMA_INDICE
from mercado.fontes.cvm_ipe import CvmIpeFonte
from mercado.tabelas.escrita import anos_gravados, caminho_particao
from mercado.tabelas.registro import REGISTRO
from mercado.tabelas.schemas import validar_schema

CAL = calendario()
DOC = {"cnpj": "11111111000111", "tipo": "DFP", "dt_refer": date(2024, 12, 31)}
TABELA = REGISTRO["demonstracoes"]


def _indice(versoes: list[tuple[int, int, date]]) -> pl.DataFrame:
    return pl.DataFrame(
        [{**DOC, "versao": v, "id_doc": i, "dt_receb": r, "denominacao": "X"} for v, i, r in versoes],
        schema=SCHEMA_INDICE,
    )


def _linhas(versao: int, id_doc: int, publicado: date, valor: str, fonte: str) -> pl.DataFrame:
    linha = {
        **DOC, "versao": versao, "demonstracao": "DRE", "consolidado": True, "cd_conta": "3.01", "periodo": "acumulado",
        "dt_ini_exerc": date(2024, 1, 1), "dt_fim_exerc": date(2024, 12, 31), "ds_conta": "Receita",
        "vl_conta": Decimal(valor), "escala": "MIL", "conta_fixa": True, "id_doc": id_doc, "publicado_em": publicado,
        "liberado_em": CAL.proximo_pregao(publicado), "qualidade": "original", "fonte": fonte, "carga_id": "c1",
    }  # fmt: skip
    return pl.DataFrame([linha], schema=TABELA.schema)


def _marcar(linhas: pl.DataFrame, indice: pl.DataFrame) -> pl.DataFrame:
    return marcar_revisado(linhas, versoes_sem_original(indice, linhas))


def test_versao_depois_de_uma_indisponivel_fica_revisado_sem_antecipar_nada() -> None:
    indice = _indice(
        [(1, 10, date(2025, 3, 3)), (2, 20, date(2025, 3, 10)), (3, 30, date(2025, 4, 1)), (4, 40, date(2025, 5, 2))]
    )
    linhas = pl.concat([
        _linhas(2, 20, date(2025, 3, 10), "200", "cvm_versoes"),  # v1 indisponível; v3 também
        _linhas(4, 40, date(2025, 5, 2), "400", "cvm_demonstracoes"),  # a última, do CSV
    ])  # fmt: skip
    assert versoes_sem_original(indice, linhas).select("versao").to_series().to_list() == [2, 4]
    marcadas = _marcar(linhas, indice)
    validar_schema(marcadas, "demonstracoes", TABELA.schema)
    # Nenhuma linha nova nem data mudada (a v1 e a v3 continuam sem linhas): só a marca das seguintes muda.
    assert marcadas.drop("qualidade").equals(linhas.drop("qualidade"))
    assert marcadas.select("versao", "vl_conta", "liberado_em", "qualidade").rows() == [
        (2, Decimal(200), date(2025, 3, 11), "revisado"),
        (4, Decimal(400), date(2025, 5, 5), "revisado"),
    ]


def test_versoes_completas_ou_faltante_sem_seguinte_nao_marcam_nada() -> None:
    indice = _indice([(1, 10, date(2025, 3, 3)), (2, 20, date(2025, 3, 10))])
    linhas = _linhas(1, 10, date(2025, 3, 3), "100", "cvm_versoes")  # a v2 (do CSV) faltou: nada acima da v1
    assert _marcar(linhas, indice).equals(linhas)
    completas = pl.concat([linhas, _linhas(2, 20, date(2025, 3, 10), "200", "cvm_demonstracoes")])
    assert _marcar(completas, indice).equals(completas)
    vazio = pl.DataFrame(schema=TABELA.schema)
    assert versoes_sem_original(indice, vazio).is_empty() and _marcar(vazio, indice).is_empty()


def test_versao_disponivel_em_qualquer_tabela_conta_como_recuperada() -> None:
    """O documento da v1 foi lido, mas sem composição do capital: o capital da v2 não fica `revisado` por isso."""
    indice = _indice([(1, 10, date(2025, 3, 3)), (2, 20, date(2025, 3, 10))])
    demonstracoes = pl.concat([
        _linhas(1, 10, date(2025, 3, 3), "100", "cvm_versoes"),
        _linhas(2, 20, date(2025, 3, 10), "200", "cvm_demonstracoes"),
    ])  # fmt: skip
    capital_v2 = demonstracoes.filter(pl.col("versao") == 2).select("cnpj", "tipo", "dt_refer", "versao")
    assert versoes_sem_original(indice, demonstracoes, capital_v2).is_empty()


def test_carga_anual_regrava_os_anos_disponiveis(tmp_path: Path) -> None:
    with armazem_falso(tmp_path, respostas(anuais=(("FCA", 2025), ("FCA", 2026)))) as m:
        fonte = CvmCadastroFonte(m.armazem, CAL, desde=2025)
        resumo = carregar_anual(fonte, m.cfg.parquet_dir, date(2026, 10, 10))
    assert resumo.anos_gravados == [2025, 2026] and not resumo.falhas and not resumo.erros and resumo.linhas > 0
    assert anos_gravados(m.cfg.parquet_dir, "empresas") == [2025, 2026]
    gravado = pl.read_parquet(caminho_particao(m.cfg.parquet_dir, "empresas", 2026))
    assert set(gravado["dt_refer"]) == {date(2026, 1, 1)}


def _zip_sem_colunas(nome: str) -> bytes:
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as z:
        z.writestr(nome, b"CNPJ_Companhia;Outra\r\n1;2\r\n")
    return buf.getvalue()


def test_carga_anual_com_ano_fora_do_formato_registra_o_erro_e_segue(tmp_path: Path) -> None:
    corpo = respostas(anuais=(("IPE", 2025),))
    corpo["https://dados.cvm.gov.br/dados/CIA_ABERTA/DOC/IPE/DADOS/ipe_cia_aberta_2024.zip"] = _zip_sem_colunas(
        "ipe_cia_aberta_2024.csv"
    )
    with armazem_falso(tmp_path, corpo) as m:
        resumo = carregar_anual(CvmIpeFonte(m.armazem, CAL, desde=2024), m.cfg.parquet_dir, date(2025, 12, 31))
    assert list(resumo.erros) == [2024] and "faltam as colunas" in resumo.erros[2024]
    assert resumo.anos_gravados == [2025]
    assert anos_gravados(m.cfg.parquet_dir, "eventos") == [2025]
