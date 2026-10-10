"""Cargas das fontes da CVM: cadastro (FCA), Eventos (IPE) e demonstrações (CSVs + versões anteriores).

Cada carga baixa o que falta, normaliza e regrava ano a ano; um ano com bruto ausente ou fora do formato não é
regravado (a partição gravada continua intacta) e a carga segue (`Resumo*.erros`).

`demonstracoes` e `capital` juntam duas fontes (como `macro`): a última versão de cada documento vem dos CSVs
(`cvm_demonstracoes`) e as anteriores dos documentos do ENET (`cvm_versoes`). Cada linha carrega os números da
própria versão, liberados no pregão seguinte à entrega dela: nada é antecipado (ADR 0006). Uma versão anterior
indisponível (download ainda não feito, falho ou documento ilegível) fica sem linhas, e a primeira versão
disponível depois dela fica `qualidade='revisado'` (`versoes_sem_original` + `marcar_revisado`), na data de entrega dela
própria: a consulta em D não vê o documento até essa versão ser liberada, e então sabe que houve uma entrega
anterior não recuperada. Quando a versão faltante chega numa carga seguinte, ela entra como `original` e a marca
sai da seguinte.

`capital.escala_qtd` é só a do próprio documento (informada no XML ou inferida no CSV por
`cvm_demonstracoes.inferir_escala_qtd`), senão nula. A herança da escala de outro documento da companhia é feita na
consulta (`derivados/indicadores.sql`), sobre o capital já liberado até D: a carga não carrega estado entre
documentos nem anos, e o resultado não depende de quando a carga rodou.
"""

from __future__ import annotations

import logging
from collections import defaultdict
from collections.abc import Callable, Mapping
from dataclasses import dataclass, field
from datetime import date
from functools import partial
from pathlib import Path

import polars as pl

from mercado.fontes.cvm_comum import ArquivoAnual, ErroFormatoCvm, FonteAnualCvm, FonteZipsCvm, por_ano
from mercado.fontes.cvm_demonstracoes import CvmDemonstracoesFonte, ResumoCsvCvm
from mercado.fontes.cvm_versoes import CvmVersoesFonte, ResumoVersoes, VersaoDocumento
from mercado.raw.armazem import ResultadoDownload
from mercado.raw.extracao import ZipRecusado
from mercado.regras.calendario import CalendarioIndisponivel
from mercado.tabelas.escrita import ParticaoInvalida, escrever_tabelas
from mercado.tabelas.registro import DOCUMENTO_CVM, REGISTRO
from mercado.tabelas.schemas import TIPO_QUALIDADE, SchemaInvalido

log = logging.getLogger(__name__)

TABELA_DEMONSTRACOES = REGISTRO["demonstracoes"]
TABELA_CAPITAL = REGISTRO["capital"]
_ERROS_DE_ANO = (ErroFormatoCvm, ZipRecusado, ParticaoInvalida, SchemaInvalido, CalendarioIndisponivel, OSError)
_VERSAO = [*DOCUMENTO_CVM, "versao"]


@dataclass
class ResumoCargaCvm:
    """O que uma carga de uma fonte anual da CVM fez (log e, na Tarefa 8.0, relatório de qualidade)."""

    baixados: list[ResultadoDownload] = field(default_factory=list)
    falhas: list[ResultadoDownload] = field(default_factory=list)
    anos_gravados: list[int] = field(default_factory=list)
    linhas: int = 0
    erros: dict[int, str] = field(default_factory=dict)  # ano -> motivo (o ano não foi regravado)


@dataclass
class DiagnosticoDemonstracoes:
    """O diagnóstico da leitura de um ano de `demonstracoes`/`capital`: só entra no resumo da carga se o ano for
    gravado (um ano que falha na escrita fica em `erros`, sem contar nos contadores)."""

    versoes: ResumoVersoes = field(default_factory=ResumoVersoes)
    csv: ResumoCsvCvm = field(default_factory=ResumoCsvCvm)
    versoes_revisadas: int = 0  # versões disponíveis marcadas `revisado` (uma versão anterior faltou)


@dataclass
class ResumoDemonstracoes(ResumoCargaCvm):
    """Carga de `demonstracoes`/`capital`: além do comum, as versões anteriores e as marcadas `revisado`."""

    falhas_versoes: list[ResultadoDownload] = field(default_factory=list)
    baixadas_versoes: int = 0
    versoes: ResumoVersoes = field(default_factory=ResumoVersoes)
    csv: ResumoCsvCvm = field(default_factory=ResumoCsvCvm)
    versoes_revisadas: int = 0  # versões disponíveis marcadas `revisado` (uma versão anterior faltou)

    def somar(self, ano: DiagnosticoDemonstracoes) -> None:
        self.versoes.lidas += ano.versoes.lidas
        self.versoes.erros.update(ano.versoes.erros)
        self.versoes.contas_repetidas += ano.versoes.contas_repetidas
        self.csv.sem_indice += ano.csv.sem_indice
        self.csv.contas_repetidas += ano.csv.contas_repetidas
        self.versoes_revisadas += ano.versoes_revisadas


def _baixar(fonte: FonteZipsCvm, ate: date, resumo: ResumoCargaCvm) -> None:
    for item in fonte.pendentes(ate):
        resultado = fonte.baixar(item)
        (resumo.baixados if resultado.ok else resumo.falhas).append(resultado)


def _regravar_ano(
    nome: str,
    ano: int,
    montar: Callable[[], dict[str, pl.DataFrame]],
    raiz_parquet: Path,
    resumo: ResumoCargaCvm,
) -> bool:
    """Monta as tabelas de um ano e regrava a partição dele; um erro de formato deixa a partição gravada intacta
    e fica em `resumo.erros` (a carga segue com os outros anos). Devolve se o ano foi gravado."""
    try:
        tabelas = montar()
        escrever_tabelas(tabelas, raiz_parquet, anos=[ano])
    except _ERROS_DE_ANO as erro:
        log.error("%s %d não regravado: %s", nome, ano, erro)
        resumo.erros[ano] = str(erro)
        return False
    resumo.anos_gravados.append(ano)
    resumo.linhas += sum(df.height for df in tabelas.values())
    log.info("%s %d: %s", nome, ano, {n: df.height for n, df in tabelas.items()})
    return True


def carregar_anual(fonte: FonteAnualCvm, raiz_parquet: Path, ate: date) -> ResumoCargaCvm:
    """Cadastro (FCA) ou IPE: baixa o que falta até `ate` e regrava ano a ano a tabela da fonte."""
    resumo = ResumoCargaCvm()
    _baixar(fonte, ate, resumo)
    for ano, brutos in por_ano(fonte.disponiveis()).items():
        _regravar_ano(fonte.nome, ano, partial(fonte.normalizar, brutos), raiz_parquet, resumo)
    return resumo


def carregar_demonstracoes(
    csv: CvmDemonstracoesFonte,
    versoes: CvmVersoesFonte,
    raiz_parquet: Path,
    ate: date,
    *,
    baixar_versoes: bool = True,
) -> ResumoDemonstracoes:
    """Baixa DFP/ITR e as versões anteriores pendentes e regrava, ano a ano, `demonstracoes` e `capital`.

    O índice de todos os anos é lido uma vez, depois dos downloads dos ZIPs, para montar a fila das versões; cada
    ano é normalizado com o índice do próprio ZIP. Um ano só é regravado com todos os conjuntos esperados (DFP
    desde 2010, ITR desde 2011) disponíveis e legíveis. `baixar_versoes=False` usa só as versões que já estão no
    armazém.
    """
    resumo = ResumoDemonstracoes()
    _baixar(csv, ate, resumo)
    disponiveis = csv.disponiveis()
    if baixar_versoes:
        for item in versoes.pendentes(ate, csv.indice(disponiveis)):
            resultado = versoes.baixar(item)
            if resultado.ok:
                resumo.baixadas_versoes += 1
            else:
                resumo.falhas_versoes.append(resultado)
    brutos = por_ano(disponiveis)
    xml_por_ano: dict[int, dict[VersaoDocumento, ResultadoDownload]] = defaultdict(dict)
    for versao, bruto in versoes.disponiveis().items():
        xml_por_ano[versao.ano][versao] = bruto
    for ano, esperados in sorted(csv.anos_esperados(ate).items()):
        do_ano = brutos.get(ano, {})
        faltando = sorted(set(esperados) - {a.conjunto for a in do_ano})
        if faltando:
            resumo.erros[ano] = f"sem ZIP disponível de {faltando}"
            log.error("%s %d não regravado: %s", csv.nome, ano, resumo.erros[ano])
            continue
        xml = xml_por_ano.get(ano, {})
        diagnostico = DiagnosticoDemonstracoes()
        montar = partial(_ano_demonstracoes, csv, versoes, do_ano, xml, diagnostico)
        if _regravar_ano(csv.nome, ano, montar, raiz_parquet, resumo):
            resumo.somar(diagnostico)
    return resumo


def _ano_demonstracoes(
    csv: CvmDemonstracoesFonte,
    versoes: CvmVersoesFonte,
    brutos: Mapping[ArquivoAnual, ResultadoDownload],
    xml: Mapping[VersaoDocumento, ResultadoDownload],
    diagnostico: DiagnosticoDemonstracoes,
) -> dict[str, pl.DataFrame]:
    """As tabelas de um ano; o diagnóstico vai para `diagnostico` (do ano, somado ao da carga só se ele for gravado)."""
    anos = [csv.ler_ano(arquivo, bruto) for arquivo, bruto in sorted(brutos.items())]
    for ano_cvm in anos:
        diagnostico.csv.sem_indice += ano_cvm.sem_indice
        diagnostico.csv.contas_repetidas += ano_cvm.contas_repetidas
    indice = pl.concat([a.indice for a in anos])
    anteriores = versoes.normalizar(xml, indice, resumo=diagnostico.versoes)
    demonstracoes = pl.concat([*(a.demonstracoes for a in anos), anteriores[TABELA_DEMONSTRACOES.nome]])
    capital = pl.concat([*(a.capital for a in anos), anteriores[TABELA_CAPITAL.nome]])
    revisadas = versoes_sem_original(indice, demonstracoes, capital)
    diagnostico.versoes_revisadas += revisadas.height
    return {
        TABELA_DEMONSTRACOES.nome: marcar_revisado(demonstracoes, revisadas).sort(TABELA_DEMONSTRACOES.chave),
        TABELA_CAPITAL.nome: marcar_revisado(capital, revisadas).sort(TABELA_CAPITAL.chave),
    }


def versoes_sem_original(indice: pl.DataFrame, *tabelas: pl.DataFrame) -> pl.DataFrame:
    """As versões disponíveis (com linhas em alguma das `tabelas`) que vêm logo depois de uma versão do índice
    indisponível: de cada versão faltante, a menor versão disponível acima dela no mesmo documento.

    Colunas: as do documento e `versao`. Uma versão faltante sem nenhuma disponível acima não marca nada.
    """
    disponiveis = pl.concat([t.select(_VERSAO) for t in tabelas]).unique()
    faltantes = indice.select(_VERSAO).unique().join(disponiveis, on=_VERSAO, how="anti")
    return (
        faltantes.join(disponiveis.rename({"versao": "_disponivel"}), on=list(DOCUMENTO_CVM), how="inner")
        .filter(pl.col("_disponivel") > pl.col("versao"))
        .group_by(_VERSAO)
        .agg(pl.col("_disponivel").min())
        .select(*DOCUMENTO_CVM, pl.col("_disponivel").alias("versao"))
        .unique()
        .sort(_VERSAO)
    )


def marcar_revisado(linhas: pl.DataFrame, versoes: pl.DataFrame) -> pl.DataFrame:
    """As mesmas linhas, na mesma ordem, com `qualidade='revisado'` nas das `versoes` (`versoes_sem_original`).

    Nenhuma linha é criada nem muda de data: só a marca muda (ADR 0006).
    """
    marca = versoes.select(_VERSAO).with_columns(pl.lit(True).alias("_revisado"))
    return (
        linhas.join(marca, on=_VERSAO, how="left", maintain_order="left")
        .with_columns(
            pl.when(pl.col("_revisado"))
            .then(pl.lit("revisado", dtype=TIPO_QUALIDADE))
            .otherwise(pl.col("qualidade"))
            .alias("qualidade")
        )
        .select(linhas.columns)
    )
