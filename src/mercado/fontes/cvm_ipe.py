"""Fonte `cvm_ipe`: Eventos da CVM (IPE, 2010→) -> tabela `eventos` (RF-15, RF-16).

O ZIP anual do IPE (`ipe_cia_aberta_<ano>.zip`, agrupado pelo ano de **entrega**) tem um CSV com cada documento
eventual entregue: fatos relevantes, comunicados ao mercado, avisos aos acionistas, atas, calendários de eventos
corporativos etc., com categoria, tipo, espécie, assunto, data de referência, data de entrega, versão e o link
do documento no ENET (o conteúdo fica no documento; não é baixado).

Identificação: o `numProtocolo` do link (a entrega no ENET; único em todos os anos de 2010 a 2026). O
`Protocolo_Entrega` falta nos relatórios de proventos e em todas as entregas até 2015, quando o link também traz
`numSequencia=0` e `numVersao=0` e a coluna `Versao` vem vazia; o CSV repete linhas idênticas, que saem na
leitura. `publicado_em` = Data_Entrega e
`liberado_em` = o pregão seguinte (data sem hora; `regras.liberacao.liberado_entrega_cvm`).

Calendário de divulgação de resultados (RF-16): os calendários anuais entregues pelas companhias são Eventos da
categoria `CATEGORIA_CALENDARIO`, visíveis a partir da entrega; as datas ficam dentro do documento (não há CSV
estruturado com elas nos dados abertos).
"""

from __future__ import annotations

import logging
from typing import TYPE_CHECKING

import polars as pl

from mercado.fontes.cvm_comum import ArquivoAnual, Conjunto, ErroFormatoCvm, FonteAnualCvm, conferir_cnpjs, data_iso
from mercado.raw.armazem import ResultadoDownload
from mercado.tabelas.registro import REGISTRO
from mercado.tabelas.schemas import cnpj_sem_pontuacao

if TYPE_CHECKING:
    from mercado.fontes import Fonte

log = logging.getLogger(__name__)

FONTE = "cvm_ipe"
IPE = Conjunto("IPE", 2010, FONTE)
TABELA = REGISTRO["eventos"]
CATEGORIA_CALENDARIO = "Calendário de Eventos Corporativos"
COLUNAS = (
    "CNPJ_Companhia", "Nome_Companhia", "Codigo_CVM", "Data_Referencia", "Categoria", "Tipo", "Especie",
    "Assunto", "Data_Entrega", "Tipo_Apresentacao", "Protocolo_Entrega", "Versao", "Link_Download",
)  # fmt: skip
_PROTOCOLO = r"[?&]numProtocolo=(\d+)"


def ler_eventos(df: pl.DataFrame, ano: int, onde: str) -> pl.DataFrame:
    """CSV do IPE (texto, sem linhas repetidas) -> colunas próprias de `eventos` + `publicado_em`.

    Recusa (`ErroFormatoCvm`) link sem `numProtocolo`, versão não inteira, entrega fora de `ano` e a mesma
    entrega com conteúdos diferentes.
    """
    try:
        eventos = df.select(
            pl.col("Link_Download").str.extract(_PROTOCOLO, 1).cast(pl.Int64).alias("num_protocolo"),
            pl.col("Protocolo_Entrega").alias("protocolo"),
            pl.col("Versao").str.to_integer(strict=True).cast(pl.Int32).alias("versao"),
            cnpj_sem_pontuacao(pl.col("CNPJ_Companhia")).alias("cnpj"),
            pl.col("Nome_Companhia").alias("denominacao"),
            pl.col("Codigo_CVM").alias("codigo_cvm"),
            pl.col("Categoria").alias("categoria"),
            pl.col("Tipo").alias("tipo"),
            pl.col("Especie").alias("especie"),
            pl.col("Assunto").alias("assunto"),
            data_iso("Data_Referencia", "data_referencia"),
            data_iso("Data_Entrega", "data_entrega"),
            pl.col("Tipo_Apresentacao").alias("apresentacao"),
            pl.col("Link_Download").alias("link"),
        )
    except pl.exceptions.PolarsError as erro:
        raise ErroFormatoCvm(f"{onde}: valor inválido ({erro})") from erro
    if eventos.filter(pl.col("num_protocolo").is_null()).height:
        raise ErroFormatoCvm(f"{onde}: link sem numProtocolo")
    if eventos.filter(pl.col("data_entrega").is_null() | (pl.col("data_entrega").dt.year() != ano)).height:
        raise ErroFormatoCvm(f"{onde}: Data_Entrega vazia ou fora de {ano}")
    conferir_cnpjs(eventos, "cnpj", onde)
    repetidas = eventos.filter(pl.col("num_protocolo").is_duplicated())
    if repetidas.height:
        raise ErroFormatoCvm(f"{onde}: a mesma entrega com conteúdos diferentes: {repetidas.head(2).to_dicts()}")
    return eventos.with_columns(pl.col("data_entrega").alias("publicado_em"))


class CvmIpeFonte(FonteAnualCvm):
    """IPE da CVM integrado ao armazém: pendentes -> baixar -> disponíveis -> normalizar (`eventos`)."""

    nome = FONTE
    conjuntos = (IPE,)
    tabela = TABELA

    def _linhas(self, arquivo: ArquivoAnual, bruto: ResultadoDownload) -> pl.DataFrame:
        df = self._zips.ler_csv(bruto, IPE.csv(arquivo.ano), COLUNAS)
        return self._finalizar(TABELA.schema, ler_eventos(df, arquivo.ano, bruto.caminho.name), bruto)


if TYPE_CHECKING:
    _conforme: type[Fonte[ArquivoAnual]] = CvmIpeFonte
