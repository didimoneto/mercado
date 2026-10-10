"""Fonte `cvm_cadastro`: FCA da CVM (2010→) -> tabela `empresas` (ticker <-> CNPJ ao longo do tempo, RF-14).

O ZIP anual do FCA traz o índice (`fca_cia_aberta_<ano>.csv`, uma linha por versão entregue, com ID_DOC e
DT_RECEB) e, entre outros, `valor_mobiliario` (os valores mobiliários da companhia, com código de negociação,
mercado e datas de negociação) e `geral` (setor de atividade). Como nas demonstrações, esses CSVs só trazem a
**última versão** do FCA de cada companhia no ano (`ID_Documento`).

Cada FCA é uma versão da lista de valores mobiliários da companhia: `empresas` é versionada pelo
`id_documento` (a sequência do ENET cresce com a entrega), com documento = CNPJ. Em D, `BaseEm` mostra de cada
companhia a lista do FCA mais recente liberado (o pregão seguinte ao DT_RECEB); uma troca de ticker (ELET3 ->
AXIA3) aparece quando o FCA com o código novo é liberado. As versões anteriores ficam em `empresas_versoes`.

Entram só ações e units negociadas em bolsa (`Mercado = Bolsa`, `Valor_Mobiliario` em
`regras.fundamentos.VALORES_MOBILIARIOS_ACOES`) com código de negociação no formato da B3 (quatro letras ou
dígitos e o número da classe; ficam de fora "NÃO HÁ", "00", códigos de balcão como `SPRT3B`). Um ticker que
aparece em mais de uma linha do mesmo FCA (mudança de segmento, por exemplo) vira uma linha: o menor início de
negociação, o fim só se todas as linhas tiverem fim (o maior), e o segmento da linha que começou por último.
"""

from __future__ import annotations

import logging
from typing import TYPE_CHECKING

import polars as pl

from mercado.fontes.cvm_comum import ArquivoAnual, Conjunto, ErroFormatoCvm, FonteAnualCvm, conferir_cnpjs, data_iso
from mercado.raw.armazem import ResultadoDownload
from mercado.regras.fundamentos import VALORES_MOBILIARIOS_ACOES
from mercado.tabelas.registro import REGISTRO
from mercado.tabelas.schemas import cnpj_sem_pontuacao

if TYPE_CHECKING:
    from mercado.fontes import Fonte

log = logging.getLogger(__name__)

FONTE = "cvm_cadastro"
FCA = Conjunto("FCA", 2010, FONTE)
TABELA = REGISTRO["empresas"]
MERCADO_BOLSA = "Bolsa"
TICKER_B3 = r"^[A-Z0-9]{4}\d{1,2}$"
_INTEIRO = r"^\d{1,18}$"

COLUNAS_INDICE = ("CNPJ_CIA", "DT_REFER", "VERSAO", "ID_DOC", "DT_RECEB")
COLUNAS_VALOR_MOBILIARIO = (
    "CNPJ_Companhia", "Data_Referencia", "Versao", "ID_Documento", "Nome_Empresarial", "Valor_Mobiliario",
    "Sigla_Classe_Acao_Preferencial", "Codigo_Negociacao", "Mercado", "Data_Inicio_Negociacao",
    "Data_Fim_Negociacao", "Segmento",
)  # fmt: skip
COLUNAS_GERAL = ("CNPJ_Companhia", "ID_Documento", "Setor_Atividade")


def ler_empresas(indice: pl.DataFrame, valores: pl.DataFrame, geral: pl.DataFrame, ano: int, onde: str) -> pl.DataFrame:
    """Índice, `valor_mobiliario` e `geral` (texto) -> colunas próprias de `empresas` + `publicado_em`.

    Recusa (`ErroFormatoCvm`) ID que não é inteiro, FCA de outro ano e versão sem linha no índice.
    """
    for df, coluna in ((indice, "ID_DOC"), (valores, "ID_Documento"), (geral, "ID_Documento")):
        if df.filter(~pl.col(coluna).str.contains(_INTEIRO) | pl.col(coluna).is_null()).height:
            raise ErroFormatoCvm(f"{onde}: {coluna} não inteiro")
    try:
        entregas = indice.select(
            pl.col("ID_DOC").cast(pl.Int64).alias("id_documento"), data_iso("DT_RECEB", "publicado_em")
        ).unique()
        acoes = valores.filter(
            (pl.col("Mercado") == MERCADO_BOLSA)
            & pl.col("Valor_Mobiliario").is_in(list(VALORES_MOBILIARIOS_ACOES))
            & pl.col("Codigo_Negociacao").str.contains(TICKER_B3)
        ).select(
            cnpj_sem_pontuacao(pl.col("CNPJ_Companhia")).alias("cnpj"),
            pl.col("Codigo_Negociacao").alias("ticker"),
            pl.col("ID_Documento").cast(pl.Int64).alias("id_documento"),
            data_iso("Data_Referencia", "dt_refer"),
            pl.col("Nome_Empresarial").alias("denominacao"),
            pl.col("Valor_Mobiliario").alias("valor_mobiliario"),
            pl.col("Sigla_Classe_Acao_Preferencial").alias("classe_pn"),
            data_iso("Data_Inicio_Negociacao", "inicio"),
            data_iso("Data_Fim_Negociacao", "fim"),
            pl.col("Segmento").alias("segmento"),
        )
        setores = geral.select(
            pl.col("ID_Documento").cast(pl.Int64).alias("id_documento"), pl.col("Setor_Atividade").alias("setor")
        ).unique("id_documento", keep="first", maintain_order=True)
    except pl.exceptions.PolarsError as erro:
        raise ErroFormatoCvm(f"{onde}: data inválida ({erro})") from erro
    conferir_cnpjs(acoes, "cnpj", onde)
    if acoes.filter(pl.col("dt_refer").dt.year() != ano).height:
        raise ErroFormatoCvm(f"{onde}: FCA com data de referência fora de {ano}")
    linhas = _uma_por_ticker(acoes).join(setores, on="id_documento", how="left")
    linhas = linhas.join(entregas, on="id_documento", how="left")
    sem_entrega = linhas.filter(pl.col("publicado_em").is_null())
    if sem_entrega.height:
        raise ErroFormatoCvm(f"{onde}: FCA sem linha no índice: {sem_entrega['id_documento'].unique().to_list()[:5]}")
    return linhas


def _uma_por_ticker(acoes: pl.DataFrame) -> pl.DataFrame:
    """Uma linha por (cnpj, ticker, FCA): ver o docstring do módulo."""
    chave = ["cnpj", "ticker", "id_documento"]
    return (
        acoes.sort([*chave, "inicio", "segmento"], nulls_last=False)
        .group_by(chave, maintain_order=True)
        .agg(
            pl.col("dt_refer").first(),
            pl.col("denominacao").first(),
            pl.col("valor_mobiliario").first(),
            pl.col("classe_pn").first(),
            pl.col("inicio").min(),
            pl.when(pl.col("fim").null_count() == 0).then(pl.col("fim").max()).otherwise(None).alias("fim"),
            pl.col("segmento").last(),
        )
    )


class CvmCadastroFonte(FonteAnualCvm):
    """FCA da CVM integrado ao armazém: pendentes -> baixar -> disponíveis -> normalizar (`empresas`)."""

    nome = FONTE
    conjuntos = (FCA,)
    tabela = TABELA

    def _linhas(self, arquivo: ArquivoAnual, bruto: ResultadoDownload) -> pl.DataFrame:
        ano = arquivo.ano
        indice = self._zips.ler_csv(bruto, FCA.csv(ano), COLUNAS_INDICE)
        valores = self._zips.ler_csv(bruto, FCA.csv(ano, "valor_mobiliario"), COLUNAS_VALOR_MOBILIARIO)
        geral = self._zips.ler_csv(bruto, FCA.csv(ano, "geral"), COLUNAS_GERAL)
        return self._finalizar(TABELA.schema, ler_empresas(indice, valores, geral, ano, bruto.caminho.name), bruto)


if TYPE_CHECKING:
    _conforme: type[Fonte[ArquivoAnual]] = CvmCadastroFonte
