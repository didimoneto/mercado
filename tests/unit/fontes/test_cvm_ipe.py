"""Fonte `cvm_ipe`: IPE -> `eventos`, liberados no pregão seguinte à entrega."""

from datetime import date

import polars as pl
import pytest
from fakes.armazem_falso import armazem_falso
from fakes.cvm_fixtures import BRADESCO, ENERGISA, calendario, respostas

from mercado.fontes.cvm_comum import ErroFormatoCvm
from mercado.fontes.cvm_ipe import CATEGORIA_CALENDARIO, COLUNAS, CvmIpeFonte, ler_eventos
from mercado.tabelas.registro import REGISTRO
from mercado.tabelas.schemas import validar_schema


@pytest.fixture(scope="module")
def eventos(tmp_path_factory: pytest.TempPathFactory) -> pl.DataFrame:
    with armazem_falso(tmp_path_factory.mktemp("ipe"), respostas(anuais=(("IPE", 2025),))) as m:
        fonte = CvmIpeFonte(m.armazem, calendario(), desde=2025)
        for item in fonte.pendentes(date(2025, 12, 31)):
            fonte.baixar(item)
        return fonte.normalizar(fonte.disponiveis())["eventos"]


def test_eventos_da_fixture(eventos: pl.DataFrame) -> None:
    validar_schema(eventos, "eventos", REGISTRO["eventos"].schema)
    assert eventos.height == 44  # 45 linhas no CSV, uma repetida por inteiro (INTER)
    assert eventos.filter(pl.col("num_protocolo") == 1322636).height == 1  # numSequencia=847362
    sem_protocolo = eventos.filter(pl.col("protocolo").is_null())
    assert sem_protocolo["categoria"].to_list() == ["Relatório Proventos"]
    assert set(eventos.filter(pl.col("cnpj") == BRADESCO)["categoria"]) == {CATEGORIA_CALENDARIO}
    assert eventos.filter(pl.col("cnpj") == ENERGISA).height == 40


def test_evento_liberado_no_pregao_seguinte_a_entrega(eventos: pl.DataFrame) -> None:
    assert (eventos["publicado_em"] == eventos["data_entrega"]).all()
    cal = calendario()
    for entrega, liberado in eventos.select("data_entrega", "liberado_em").unique().iter_rows():
        assert liberado == cal.proximo_pregao(entrega) and liberado > entrega


def _linha(**muda: str | None) -> dict[str, str | None]:
    base = dict.fromkeys(COLUNAS, "x") | {
        "CNPJ_Companhia": "00.864.214/0001-06", "Data_Referencia": "2025-03-31", "Data_Entrega": "2025-04-04",
        "Versao": "1", "Link_Download": "https://www.rad.cvm.gov.br/ENET/frm?Tela=ext&numProtocolo=77&numSequencia=5&numVersao=1",
    }  # fmt: skip
    return base | muda


@pytest.mark.parametrize(
    ("linhas", "mensagem"),
    [
        ([_linha(Link_Download="https://www.rad.cvm.gov.br/ENET/frm?numSequencia=1")], "numProtocolo"),
        ([_linha(Data_Entrega="2024-12-31")], "fora de 2025"),
        ([_linha(), _linha(Assunto="outro")], "conteúdos diferentes"),
        ([_linha(Versao="v1")], "inválido"),
    ],
)
def test_ipe_fora_do_formato_e_recusado(linhas: list[dict[str, str | None]], mensagem: str) -> None:
    with pytest.raises(ErroFormatoCvm, match=mensagem):
        ler_eventos(pl.DataFrame(linhas), 2025, "t")


def test_entrega_de_sexta_libera_na_segunda() -> None:
    eventos = ler_eventos(pl.DataFrame([_linha()]), 2025, "t")
    assert eventos.select("num_protocolo", "data_entrega", "publicado_em").row(0) == (
        77,
        date(2025, 4, 4),
        date(2025, 4, 4),
    )


def test_entregas_ate_2015_sem_versao_nem_sequencia_sao_identificadas_pelo_protocolo() -> None:
    """Até 2015 o link traz numSequencia=0 e numVersao=0 em todas as entregas e a coluna Versao vem vazia."""
    antigas = [
        _linha(Versao=None, Protocolo_Entrega=None, Assunto="a",
               Link_Download="https://www.rad.cvm.gov.br/ENET/frm?Tela=ext&numProtocolo=226439&numSequencia=0&numVersao=0"),
        _linha(Versao=None, Protocolo_Entrega=None, Assunto="b",
               Link_Download="https://www.rad.cvm.gov.br/ENET/frm?Tela=ext&numProtocolo=226442&numSequencia=0&numVersao=0"),
    ]  # fmt: skip
    eventos = ler_eventos(pl.DataFrame(antigas, schema=dict.fromkeys(COLUNAS, pl.String())), 2025, "t")
    assert eventos.select("num_protocolo", "versao", "assunto").rows() == [(226439, None, "a"), (226442, None, "b")]
