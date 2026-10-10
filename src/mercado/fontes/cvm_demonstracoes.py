"""Fonte `cvm_demonstracoes`: ZIPs anuais DFP (2010→) e ITR (2011→) da CVM -> `demonstracoes` e `capital`.

Cada ZIP traz o **índice** do ano (`<tipo>_cia_aberta_<ano>.csv`: uma linha por versão entregue de cada
documento, com VERSAO, ID_DOC e DT_RECEB) e as demonstrações em CSV, que têm só a **última** versão de cada
documento (as reapresentações sobrescrevem os números; as anteriores vêm do `cvm_versoes`, ADR 0006).

Linhas de `demonstracoes` (BPA, BPP, DRE, DFC_MI, DFC_MD, DVA; individual e consolidado): só o período do
próprio documento (`ORDEM_EXERC = ÚLTIMO`; o penúltimo é o comparativo, que é de outro documento), com
`periodo` = `saldo` (balanço), `acumulado` (do início do exercício) ou `trimestre` (só a DRE do ITR do 2º trimestre
em diante, que traz os dois). `versao` e `id_doc` = a versão do CSV; `publicado_em` = DT_RECEB dela no índice e
`liberado_em` = o pregão seguinte (`regras.liberacao.liberado_entrega_cvm`). Linha sem a versão no índice é
descartada (contada em `AnoCvm.sem_indice`).

`capital` (composição do capital, `composicao_capital`, só nos ZIPs de 2020 em diante): as quantidades vêm na
escala de quantidade escolhida pela companhia, que o CSV não informa (cerca de 1/3 das companhias informa em
milhares). A escala é inferida do próprio documento (`inferir_escala_qtd`: lucro ÷ lucro por ação ≈ ações em
circulação); sem lucro e LPA para comparar, `escala_qtd` fica nula e as quantidades não entram no valor de
mercado.
"""

from __future__ import annotations

import logging
import math
from collections.abc import Mapping
from dataclasses import dataclass
from datetime import date

import polars as pl

from mercado.fontes.cvm_comum import (
    SALDOS,
    SCHEMA_INDICE,
    ArquivoAnual,
    Conjunto,
    ErroFormatoCvm,
    FonteZipsCvm,
    conferir_cnpjs,
    data_iso,
    juntar,
    uma_linha_por_conta,
)
from mercado.raw.armazem import ResultadoDownload
from mercado.regras.fundamentos import (
    CONTA_LUCRO_NIVEL,
    MULTIPLICADOR_ESCALA,
    PADRAO_CONTROLADORA,
    PADRAO_LUCRO,
    PADRAO_LUCRO_ANTES,
    regex_de_padrao,
)
from mercado.tabelas.registro import REGISTRO
from mercado.tabelas.schemas import DEMONSTRACOES_CVM, ESCALAS_CVM, TIPO_VALOR_CONTA, cnpj_sem_pontuacao

log = logging.getLogger(__name__)

FONTE = "cvm_demonstracoes"
DFP = Conjunto("DFP", 2010, FONTE)
ITR = Conjunto("ITR", 2011, FONTE)
CONJUNTOS = (DFP, ITR)
TABELA_DEMONSTRACOES = REGISTRO["demonstracoes"]
TABELA_CAPITAL = REGISTRO["capital"]

COLUNAS_INDICE = ("CNPJ_CIA", "DT_REFER", "VERSAO", "DENOM_CIA", "CATEG_DOC", "ID_DOC", "DT_RECEB")
_COLUNAS_CONTAS = (
    "CNPJ_CIA", "DT_REFER", "VERSAO", "ESCALA_MOEDA", "ORDEM_EXERC", "DT_FIM_EXERC",
    "CD_CONTA", "DS_CONTA", "VL_CONTA", "ST_CONTA_FIXA",
)  # fmt: skip
_COLUNAS_CAPITAL = (
    "CNPJ_CIA", "DT_REFER", "VERSAO",
    "QT_ACAO_ORDIN_CAP_INTEGR", "QT_ACAO_PREF_CAP_INTEGR", "QT_ACAO_TOTAL_CAP_INTEGR",
    "QT_ACAO_ORDIN_TESOURO", "QT_ACAO_PREF_TESOURO", "QT_ACAO_TOTAL_TESOURO",
)  # fmt: skip
ORDEM_ATUAL = "ÚLTIMO"
_NUMERO_CONTA = r"^-?\d{1,18}(\.\d{1,10})?$"  # VL_CONTA cabe em TIPO_VALOR_CONTA sem arredondar
_INTEIRO = r"^\d{1,18}$"
# Quantidades do capital: há tesourarias negativas informadas (14 valores de 2020 a 2026); ficam como informadas.
_INTEIRO_COM_SINAL = r"^-?\d{1,18}$"

# Lucro por ação básico (ON, PN...) na DRE: só para inferir a escala das quantidades do capital.
_PREFIXO_LPA = "3.99.01."
# log10(ações estimadas ÷ ações informadas): ~0 = quantidades em unidades, ~3 = em milhares.
_TOLERANCIA_ESCALA = 0.5


@dataclass(frozen=True)
class AnoCvm:
    """O que um ano de DFP + ITR rendeu: índice, demonstrações (última versão) e capital (2020→)."""

    indice: pl.DataFrame  # cnpj, tipo, dt_refer, versao, id_doc, dt_receb, denominacao
    demonstracoes: pl.DataFrame  # schema de `demonstracoes`
    capital: pl.DataFrame  # schema de `capital`
    sem_indice: int = 0  # linhas de demonstração cuja versão não está no índice (descartadas)
    contas_repetidas: int = 0  # linhas de conta repetida no mesmo documento (descartadas)


@dataclass
class ResumoCsvCvm:
    """Diagnóstico da leitura dos CSVs (log e, na Tarefa 8.0, relatório)."""

    sem_indice: int = 0  # linhas de demonstração sem a versão no índice (descartadas)
    contas_repetidas: int = 0  # linhas de conta repetida no mesmo documento (descartadas)


def ler_indice(df: pl.DataFrame, tipo: str, ano: int, onde: str) -> pl.DataFrame:
    """O índice do ZIP (colunas de texto do CSV) -> cnpj, tipo, dt_refer, versao, id_doc, dt_receb, denominacao.

    Recusa (`ErroFormatoCvm`) categoria diferente de `tipo`, data de referência fora de `ano` e versão ou ID_DOC
    não inteiros. A mesma versão de um documento entregue duas vezes (ID_DOC diferentes; 7 casos de 2010 a 2026,
    ex.: INTER DFP 2021 v1 em 20/04 e 26/04/2022) fica uma vez só: a entrega mais recente, a que os CSVs refletem
    e a mais conservadora para a liberação (as descartadas vão para o log).
    """
    if df.filter(pl.col("CATEG_DOC") != tipo).height:
        raise ErroFormatoCvm(f"{onde}: CATEG_DOC diferente de {tipo}")
    for coluna in ("VERSAO", "ID_DOC"):
        if df.filter(~pl.col(coluna).str.contains(_INTEIRO) | pl.col(coluna).is_null()).height:
            raise ErroFormatoCvm(f"{onde}: {coluna} não inteiro")
    try:
        indice = df.select(
            cnpj_sem_pontuacao(pl.col("CNPJ_CIA")).alias("cnpj"),
            pl.lit(tipo).alias("tipo"),
            data_iso("DT_REFER", "dt_refer"),
            pl.col("VERSAO").cast(pl.Int32).alias("versao"),
            pl.col("ID_DOC").cast(pl.Int64).alias("id_doc"),
            data_iso("DT_RECEB", "dt_receb"),
            pl.col("DENOM_CIA").alias("denominacao"),
        ).unique(maintain_order=True)
    except pl.exceptions.PolarsError as erro:
        raise ErroFormatoCvm(f"{onde}: data inválida ({erro})") from erro
    conferir_cnpjs(indice, "cnpj", onde)
    if indice.filter(pl.col("dt_refer").dt.year() != ano).height:
        raise ErroFormatoCvm(f"{onde}: data de referência fora de {ano}")
    if indice.filter(pl.col("dt_receb").is_null()).height:
        raise ErroFormatoCvm(f"{onde}: DT_RECEB vazia")
    documento = ["cnpj", "dt_refer", "versao"]
    unico = indice.sort([*documento, "dt_receb", "id_doc"]).unique(documento, keep="last", maintain_order=True)
    if unico.height < indice.height:
        descartadas = indice.join(unico.select("id_doc"), on="id_doc", how="anti")
        log.warning(
            "%s: versão entregue mais de uma vez; ficou a mais recente, saíram %s", onde, descartadas.to_dicts()
        )
    return unico


def ler_contas(df: pl.DataFrame, tipo: str, demonstracao: str, consolidado: bool, onde: str) -> pl.DataFrame:
    """Um CSV de demonstração (texto) -> as contas do período atual com as colunas próprias de
    `demonstracoes`, menos `id_doc` (vem do índice), ainda com contas repetidas (ver `uma_linha_por_conta`).
    `periodo`: ver `com_periodos`."""
    tem_inicio = "DT_INI_EXERC" in df.columns
    if (demonstracao in SALDOS) == tem_inicio:
        raise ErroFormatoCvm(f"{onde}: DT_INI_EXERC {'inesperada' if tem_inicio else 'ausente'}")
    atuais = df.filter(pl.col("ORDEM_EXERC") == ORDEM_ATUAL)
    invalidos = atuais.filter(~pl.col("VL_CONTA").str.contains(_NUMERO_CONTA) | pl.col("VL_CONTA").is_null())
    if invalidos.height:
        raise ErroFormatoCvm(f"{onde}: VL_CONTA fora do formato, ex.: {invalidos['VL_CONTA'].head(3).to_list()}")
    escalas = set(atuais["ESCALA_MOEDA"].unique().to_list()) - set(ESCALAS_CVM)
    if escalas:
        raise ErroFormatoCvm(f"{onde}: ESCALA_MOEDA desconhecida {sorted(escalas, key=str)}")
    fixas = set(atuais["ST_CONTA_FIXA"].unique().to_list()) - {"S", "N"}
    if fixas:
        raise ErroFormatoCvm(f"{onde}: ST_CONTA_FIXA desconhecida {sorted(fixas, key=str)}")
    try:
        contas = atuais.select(
            cnpj_sem_pontuacao(pl.col("CNPJ_CIA")).alias("cnpj"),
            pl.lit(tipo).alias("tipo"),
            data_iso("DT_REFER", "dt_refer"),
            pl.col("VERSAO").str.to_integer(strict=True).cast(pl.Int32).alias("versao"),
            pl.lit(demonstracao).alias("demonstracao"),
            pl.lit(consolidado).alias("consolidado"),
            pl.col("CD_CONTA").alias("cd_conta"),
            (data_iso("DT_INI_EXERC", "dt_ini_exerc") if tem_inicio else pl.lit(None, pl.Date()).alias("dt_ini_exerc")),
            data_iso("DT_FIM_EXERC", "dt_fim_exerc"),
            pl.col("DS_CONTA").alias("ds_conta"),
            pl.col("VL_CONTA").cast(TIPO_VALOR_CONTA, strict=True).alias("vl_conta"),
            pl.col("ESCALA_MOEDA").alias("escala"),
            (pl.col("ST_CONTA_FIXA") == "S").alias("conta_fixa"),
        )
    except pl.exceptions.PolarsError as erro:
        raise ErroFormatoCvm(f"{onde}: valor inválido ({erro})") from erro
    conferir_cnpjs(contas, "cnpj", onde)
    if contas.filter(pl.col("cd_conta").is_null() | pl.col("dt_fim_exerc").is_null()).height:
        raise ErroFormatoCvm(f"{onde}: conta sem código ou sem fim do período")
    return com_periodos(contas, onde)


def com_periodos(contas: pl.DataFrame, onde: str) -> pl.DataFrame:
    """Põe `periodo`: `saldo` no balanço; nas demais, de cada conta do documento o período que começa antes
    (o início do exercício) é `acumulado` e o outro (só a DRE do ITR do 2º trimestre em diante) é `trimestre`.
    Mais de dois inícios diferentes para a mesma conta é erro."""
    conta = ["cnpj", "tipo", "dt_refer", "versao", "demonstracao", "consolidado", "cd_conta"]
    df = contas.with_columns(pl.col("dt_ini_exerc").rank("dense").over(conta).alias("_ordem"))
    if df.filter(pl.col("_ordem") > 2).height:
        raise ErroFormatoCvm(f"{onde}: conta com mais de dois períodos atuais")
    periodo = (
        pl.when(pl.col("demonstracao").is_in(SALDOS))
        .then(pl.lit("saldo"))
        .when(pl.col("_ordem") == 1)
        .then(pl.lit("acumulado"))
        .otherwise(pl.lit("trimestre"))
    )
    return df.with_columns(periodo.alias("periodo")).drop("_ordem")


def ler_capital(df: pl.DataFrame, tipo: str, onde: str) -> pl.DataFrame:
    """Composição do capital (texto) -> cnpj, tipo, dt_refer, versao e as seis quantidades como informadas
    (inclusive as poucas tesourarias negativas)."""
    quantidades = _COLUNAS_CAPITAL[3:]
    invalidos = df.filter(
        pl.any_horizontal(~pl.col(c).str.contains(_INTEIRO_COM_SINAL) | pl.col(c).is_null() for c in quantidades)
    )
    if invalidos.height:
        raise ErroFormatoCvm(f"{onde}: quantidade de ações não inteira, ex.: {invalidos.head(2).to_dicts()}")
    nomes = ("qtd_on", "qtd_pn", "qtd_total", "tesouraria_on", "tesouraria_pn", "tesouraria_total")
    capital = df.select(
        cnpj_sem_pontuacao(pl.col("CNPJ_CIA")).alias("cnpj"),
        pl.lit(tipo).alias("tipo"),
        data_iso("DT_REFER", "dt_refer"),
        pl.col("VERSAO").str.to_integer(strict=True).cast(pl.Int32).alias("versao"),
        *(pl.col(c).cast(pl.Int64).alias(n) for c, n in zip(quantidades, nomes, strict=True)),
    ).unique()
    conferir_cnpjs(capital, "cnpj", onde)
    if capital.filter(pl.struct("cnpj", "dt_refer", "versao").is_duplicated()).height:
        raise ErroFormatoCvm(f"{onde}: composição do capital repetida para o mesmo documento")
    return capital


def lucros_do_periodo(dre: pl.DataFrame) -> pl.DataFrame:
    """De cada (documento, consolidado), a linha do lucro do período da DRE acumulada pela regra de
    `regras.fundamentos` (a mesma do SQL dos indicadores): a conta de 2º nível com a descrição de lucro do
    período (não "antes de"), a de maior código; ou a subconta dela da controladora, se houver."""
    grupo = ["cnpj", "tipo", "dt_refer", "versao", "consolidado"]
    descricao = pl.col("ds_conta").fill_null("")
    totais = (
        dre.filter(
            pl.col("cd_conta").str.contains(f"^{CONTA_LUCRO_NIVEL}$")
            & descricao.str.contains(regex_de_padrao(PADRAO_LUCRO))
            & ~descricao.str.contains(regex_de_padrao(PADRAO_LUCRO_ANTES))
        )
        .sort([*grupo, "cd_conta"], descending=[False] * len(grupo) + [True])
        .unique(grupo, keep="first", maintain_order=True)
    )
    controladoras = (
        dre.join(totais.select(*grupo, pl.col("cd_conta").alias("_total")), on=grupo)
        .filter(
            pl.col("cd_conta").str.starts_with(pl.col("_total") + ".")
            & (pl.col("cd_conta").str.len_chars() == pl.col("_total").str.len_chars() + 3)
            & descricao.str.contains(regex_de_padrao(PADRAO_CONTROLADORA))
        )
        .drop("_total")
        .unique(grupo, keep="first", maintain_order=True)
    )
    return pl.concat([controladoras, totais.join(controladoras.select(grupo), on=grupo, how="anti")])


def inferir_escala_qtd(capital: pl.DataFrame, contas: pl.DataFrame) -> pl.DataFrame:
    """`capital` com a coluna `escala_qtd` (`UNIDADE`, `MIL` ou nula), inferida das contas do mesmo documento.

    Ações estimadas = |lucro do período (`lucros_do_periodo`; consolidado, senão individual) em reais ÷ lucro
    básico por ação (a primeira linha 3.99.01.xx não nula)|. Se log10(estimadas ÷ (total − tesouraria)) está a menos de
    `_TOLERANCIA_ESCALA` de 0, as quantidades estão em unidades; de 3, em milhares. Fora disso (ou sem lucro,
    LPA ou ações), a escala fica desconhecida.
    """
    doc = ["cnpj", "tipo", "dt_refer", "versao"]
    dre = contas.filter((pl.col("demonstracao") == "DRE") & (pl.col("periodo") == "acumulado"))
    multiplicador = pl.col("escala").replace_strict(MULTIPLICADOR_ESCALA, return_dtype=pl.Int64)
    lucro = (
        lucros_do_periodo(dre)
        .with_columns((pl.col("vl_conta").cast(pl.Float64) * multiplicador).alias("lucro"))
        .sort([*doc, "consolidado"], descending=[False] * len(doc) + [True])
        .group_by(doc, maintain_order=True)
        .agg(pl.col("lucro").first())
    )
    lpa = (
        dre.filter(pl.col("cd_conta").str.starts_with(_PREFIXO_LPA) & (pl.col("vl_conta") != 0))
        .sort([*doc, "consolidado", "cd_conta"], descending=[False] * len(doc) + [True, False])
        .group_by(doc, maintain_order=True)
        .agg(pl.col("vl_conta").cast(pl.Float64).first().alias("lpa"))
    )
    circulacao = (pl.col("qtd_total") - pl.col("tesouraria_total")).cast(pl.Float64)
    razao = ((pl.col("lucro") / pl.col("lpa")).abs() / circulacao).log10()
    escala = (
        pl.when((razao - math.log10(MULTIPLICADOR_ESCALA["UNIDADE"])).abs() < _TOLERANCIA_ESCALA)
        .then(pl.lit("UNIDADE"))
        .when((razao - math.log10(MULTIPLICADOR_ESCALA["MIL"])).abs() < _TOLERANCIA_ESCALA)
        .then(pl.lit("MIL"))
        .otherwise(pl.lit(None, pl.String()))
    )
    return (
        capital.join(lucro, on=doc, how="left")
        .join(lpa, on=doc, how="left")
        .with_columns(pl.when(circulacao > 0).then(escala).otherwise(None).alias("escala_qtd"))
        .drop("lucro", "lpa")
    )


class CvmDemonstracoesFonte(FonteZipsCvm):
    """DFP e ITR da CVM (CSVs) integrados ao armazém: pendentes -> baixar -> disponíveis -> índice e `ler_ano`.

    Não é uma `Fonte` completa: as tabelas saem da carga combinada com as versões anteriores
    (`fontes.cvm.carregar_demonstracoes`), o único caminho que normaliza `demonstracoes` e `capital`.
    """

    nome = FONTE
    conjuntos = CONJUNTOS

    def anos_esperados(self, ate: date) -> dict[int, list[str]]:
        """Ano -> conjuntos que precisam estar disponíveis para o ano ser regravado."""
        esperados: dict[int, list[str]] = {}
        for conjunto in CONJUNTOS:
            for ano in self._zips.anos(conjunto, ate):
                esperados.setdefault(ano, []).append(conjunto.nome)
        return esperados

    def indice(self, brutos: Mapping[ArquivoAnual, ResultadoDownload]) -> pl.DataFrame:
        """O índice de todos os brutos (todas as versões de cada documento), só lendo os CSVs índice.

        Um ano com o índice fora do formato fica de fora (com erro no log), sem impedir os outros: as versões
        anteriores dele não entram na fila, e o próprio ano falha na carga (`ler_ano`).
        """
        partes = []
        for arquivo, bruto in sorted(brutos.items()):
            try:
                partes.append(self._indice(arquivo, bruto))
            except ErroFormatoCvm as erro:
                log.error("%s: índice de %s %d ignorado: %s", FONTE, arquivo.conjunto, arquivo.ano, erro)
        return juntar(partes, SCHEMA_INDICE)

    def _indice(self, arquivo: ArquivoAnual, bruto: ResultadoDownload) -> pl.DataFrame:
        conjunto = _conjunto(arquivo)
        nome = conjunto.csv(arquivo.ano)
        df = self._zips.ler_csv(bruto, nome, COLUNAS_INDICE)
        return ler_indice(df, conjunto.nome, arquivo.ano, f"{bruto.caminho.name}/{nome}")

    def ler_ano(self, arquivo: ArquivoAnual, bruto: ResultadoDownload) -> AnoCvm:
        """Índice, demonstrações e capital de um ZIP (levanta `ErroFormatoCvm` se algum CSV está fora do formato)."""
        conjunto = _conjunto(arquivo)
        indice = self._indice(arquivo, bruto)
        partes = []
        for demonstracao in DEMONSTRACOES_CVM:
            for sufixo, consolidado in (("ind", False), ("con", True)):
                nome = conjunto.csv(arquivo.ano, f"{demonstracao}_{sufixo}")
                colunas = _COLUNAS_CONTAS if demonstracao in SALDOS else (*_COLUNAS_CONTAS, "DT_INI_EXERC")
                df = self._zips.ler_csv(bruto, nome, colunas)
                partes.append(ler_contas(df, conjunto.nome, demonstracao, consolidado, f"{bruto.caminho.name}/{nome}"))
        contas, repetidas = uma_linha_por_conta(pl.concat(partes))
        if repetidas:
            log.warning("%s: %d linha(s) de conta repetida descartadas", bruto.caminho.name, repetidas)
        nome_capital = conjunto.csv(arquivo.ano, "composicao_capital")
        if self._zips.tem_csv(bruto, nome_capital):
            df_capital = self._zips.ler_csv(bruto, nome_capital, _COLUNAS_CAPITAL)
            capital = inferir_escala_qtd(ler_capital(df_capital, conjunto.nome, nome_capital), contas)
        else:
            capital = None
        demonstracoes, sem_indice = self._com_indice(contas, indice, bruto, TABELA_DEMONSTRACOES.schema)
        if sem_indice:
            log.warning("%s: %d linha(s) sem a versão no índice descartadas", bruto.caminho.name, sem_indice)
        if capital is None:
            capital_df = pl.DataFrame(schema=TABELA_CAPITAL.schema)
        else:
            capital_df, _ = self._com_indice(capital, indice, bruto, TABELA_CAPITAL.schema)
        return AnoCvm(indice, demonstracoes, capital_df, sem_indice, repetidas)

    def _com_indice(
        self, linhas: pl.DataFrame, indice: pl.DataFrame, bruto: ResultadoDownload, schema: pl.Schema
    ) -> tuple[pl.DataFrame, int]:
        """Linhas + id_doc e DT_RECEB (`publicado_em`) da versão no índice, no schema da tabela; e quantas linhas
        ficaram de fora por não ter a versão no índice."""
        doc = ["cnpj", "tipo", "dt_refer", "versao"]
        juntas = linhas.join(
            indice.select(*doc, "id_doc", pl.col("dt_receb").alias("publicado_em")), on=doc, how="left"
        )
        sem_indice = juntas.filter(pl.col("id_doc").is_null()).height
        return self._finalizar(schema, juntas.filter(pl.col("id_doc").is_not_null()), bruto), sem_indice


def _conjunto(arquivo: ArquivoAnual) -> Conjunto:
    for conjunto in CONJUNTOS:
        if conjunto.nome == arquivo.conjunto:
            return conjunto
    raise ValueError(f"{FONTE}: conjunto desconhecido {arquivo.conjunto}")
