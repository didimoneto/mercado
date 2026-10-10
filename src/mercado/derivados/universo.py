"""Universo mensal ponto-no-tempo (RF-22 a RF-24): as ações/ETFs mais líquidas e os ativos-objeto das opções
mais líquidas de cada mês.

No 1º pregão de cada mês (o pregão de referência), com os `janela_pregoes` pregões **anteriores** a ele
(`config/dados.yaml` > `universo`):

- volume financeiro médio do lote padrão (TPMERC 010) de cada ticker = soma do volume na janela ÷ pregões da
  janela (pregão sem negócio conta zero); presença = pregões com negócio ÷ pregões da janela;
- elegível = presença >= `presenca_minima`; classe (`acao`/`etf`, `mercado.regras.classes`) e ISIN do último
  pregão da janela em que o ticker negociou (BDRs, FIIs e outros fundos ficam fora);
- `acoes_etfs` = as `acoes_etfs` primeiras elegíveis pelo volume médio (desempate pelo ticker);
- `objeto_opcoes` = os `objetos_opcoes` ativos-objeto (ação/ETF negociada na janela) de maior volume médio em
  opções, entre os com opções negociadas em pelo menos `presenca_minima` dos pregões da janela.

Os dados vêm de `BaseEm(pregão anterior à referência)`: nada do próprio mês entra, e um ativo deslistado depois
entra enquanto negociava. A linha é liberada no pregão de referência (`publicado_em = liberado_em`).
`carga_id` = o maior `carga_id` das linhas de preço usadas (a mesma base gera o mesmo Parquet em qualquer carga);
`qualidade` = a pior entre as linhas da janela usadas para o ticker (as de preço e as das opções sobre ele).
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date
from itertools import pairwise

import polars as pl

from mercado.config import Config, UniversoConfig
from mercado.derivados.gravacao import gravar_por_ano
from mercado.pit.base_em import BaseEm
from mercado.regras.calendario import Calendario
from mercado.regras.classes import TPMERC_LOTE
from mercado.tabelas.schemas import TIPO_QUALIDADE, TIPO_VOLUME, UNIVERSO

FONTE = "derivados"
TABELA = "universo"
CLASSES_DO_UNIVERSO = ("acao", "etf")  # valores de `mercado.regras.classes.Classe` que entram


@dataclass(frozen=True)
class Janela:
    """Os pregões anteriores ao pregão de referência de um mês e as linhas de negociação deles."""

    mes: date  # 1º dia do mês
    referencia: date  # 1º pregão do mês
    pregoes: tuple[date, ...]  # os pregões da janela, em ordem
    precos: pl.DataFrame  # data, ticker, isin, classe, vol_financeiro, qualidade, carga_id (lote padrão)
    opcoes: pl.DataFrame  # data, objeto_ticker, vol_financeiro, qualidade


@dataclass
class ResumoUniverso:
    meses: list[date] = field(default_factory=list)  # meses com Universo gravado
    sem_janela: list[date] = field(default_factory=list)  # meses sem pregões suficientes antes da referência


def pregoes_de_referencia(cal: Calendario, desde: date, ate: date) -> list[date]:
    """O 1º pregão de cada mês, entre os pregões já ocorridos de [desde, ate]: o pregão cujo anterior é de outro mês.
    O primeiro pregão conhecido fica fora (não dá para saber se ele foi mesmo o primeiro do mês)."""
    primeiro, ultimo = cal.primeiro_pregao_conhecido, cal.ultimo_pregao_conhecido
    if primeiro is None or ultimo is None:
        raise ValueError("calendário sem pregões: carregue o COTAHIST antes do Universo")
    pregoes = cal.pregoes_entre(primeiro, min(ate, ultimo))
    return [d for a, d in pairwise(pregoes) if (a.year, a.month) != (d.year, d.month) and d >= desde]


def ler_janela(base: BaseEm, referencia: date, janela_pregoes: int) -> Janela | None:
    """Os `janela_pregoes` pregões até `base.d` (o pregão anterior à referência) e as negociações deles; None se a
    base ainda não tem pregões suficientes."""
    if base.d >= referencia:
        raise ValueError(f"a janela do Universo de {referencia} precisa de uma base anterior a ele, não {base.d}")
    pregoes = base.sql("SELECT data FROM pregoes ORDER BY data DESC LIMIT ?", [janela_pregoes])["data"].to_list()
    if len(pregoes) < janela_pregoes:
        return None
    inicio = min(pregoes)
    precos = base.sql(
        "SELECT data, ticker, isin, classe, vol_financeiro, qualidade::VARCHAR AS qualidade, carga_id FROM precos "
        "WHERE tpmerc = ? AND data >= ?",
        [TPMERC_LOTE, inicio],
    )
    opcoes = base.sql(
        "SELECT data, objeto_ticker, vol_financeiro, qualidade::VARCHAR AS qualidade FROM opcoes "
        "WHERE data >= ? AND objeto_ticker IS NOT NULL",
        [inicio],
    )
    return Janela(referencia.replace(day=1), referencia, tuple(sorted(pregoes)), precos, opcoes)


def calcular_universo(janela: Janela, params: UniversoConfig) -> pl.DataFrame:
    """O Universo do mês no schema `UNIVERSO` (linhas só dos ativos que entram), ordenado por ticker."""
    n = len(janela.pregoes)
    if n == 0:
        raise ValueError("janela sem pregões")
    pregoes = list(janela.pregoes)
    precos = janela.precos.filter(pl.col("data").is_in(pregoes))
    ativos = (
        precos.sort("data", "ticker")
        .group_by("ticker")
        .agg(
            pl.col("isin").last(),
            pl.col("classe").last(),
            pl.col("vol_financeiro").sum().alias("vol_total"),
            pl.col("data").n_unique().alias("dias"),
            _pior_qualidade().alias("qualidade"),
        )
        .filter(pl.col("classe").is_in(list(CLASSES_DO_UNIVERSO)))
        .with_columns(presenca=pl.col("dias") / n)
        .with_columns(elegivel=pl.col("presenca") >= params.presenca_minima)
        .pipe(_com_posicao, volume="vol_total", elegivel="elegivel", nome="posicao")
    )
    opcoes = (
        janela.opcoes.filter(pl.col("data").is_in(pregoes))
        .group_by(pl.col("objeto_ticker").alias("ticker"))
        .agg(
            pl.col("vol_financeiro").sum().alias("vol_total_opcoes"),
            pl.col("data").n_unique().alias("dias_opcoes"),
            _pior_qualidade().alias("qualidade_opcoes"),
        )
        .join(ativos.select("ticker"), on="ticker", how="semi")  # o objeto precisa ser ação/ETF negociada na janela
        .with_columns(presenca_opcoes=pl.col("dias_opcoes") / n)
        .with_columns(elegivel_opcoes=pl.col("presenca_opcoes") >= params.presenca_minima)
        .pipe(_com_posicao, volume="vol_total_opcoes", elegivel="elegivel_opcoes", nome="posicao_opcoes")
    )
    membros = (
        ativos.join(opcoes, on="ticker", how="left")
        .with_columns(
            acoes_etfs=pl.col("posicao").is_not_null() & (pl.col("posicao") <= params.acoes_etfs),
            objeto_opcoes=pl.col("posicao_opcoes").is_not_null() & (pl.col("posicao_opcoes") <= params.objetos_opcoes),
        )
        .filter(pl.col("acoes_etfs") | pl.col("objeto_opcoes"))
    )
    carga_id = precos["carga_id"].max() if precos.height else None
    return (
        membros.select(
            mes=pl.lit(janela.mes),
            ticker="ticker",
            isin="isin",
            classe="classe",
            acoes_etfs="acoes_etfs",
            objeto_opcoes="objeto_opcoes",
            posicao="posicao",
            vol_medio=(pl.col("vol_total") / n).cast(TIPO_VOLUME),
            presenca="presenca",
            posicao_opcoes="posicao_opcoes",
            vol_medio_opcoes=(pl.col("vol_total_opcoes") / n).cast(TIPO_VOLUME),
            presenca_opcoes="presenca_opcoes",
            publicado_em=pl.lit(janela.referencia),
            liberado_em=pl.lit(janela.referencia),
            qualidade=pl.max_horizontal("qualidade", "qualidade_opcoes"),  # sem opções: a dos preços
            fonte=pl.lit(FONTE),
            carga_id=pl.lit(carga_id, pl.String),
        )
        .cast(UNIVERSO)
        .sort("ticker")
    )


def _pior_qualidade() -> pl.Expr:
    """A pior `qualidade` das linhas do grupo (`tabelas.schemas.pior_qualidade`: o `max` no Enum ordenado)."""
    return pl.col("qualidade").cast(TIPO_QUALIDADE).max()


def _com_posicao(df: pl.DataFrame, *, volume: str, elegivel: str, nome: str) -> pl.DataFrame:
    """`df` com a coluna `nome`: posição (1 = maior `volume`; desempate pelo ticker) entre as linhas elegíveis,
    nula nas demais."""
    posicoes = (
        df.filter(pl.col(elegivel))
        .sort([volume, "ticker"], descending=[True, False])
        .select("ticker", pl.int_range(1, pl.len() + 1, dtype=pl.Int32).alias(nome))
    )
    return df.join(posicoes, on="ticker", how="left")


def universo_do_mes(cfg: Config, cal: Calendario, referencia: date) -> pl.DataFrame | None:
    """O Universo do mês do pregão de referência `referencia`, lido de `BaseEm(pregão anterior)`; None sem janela."""
    anterior = cal.pregao_anterior(referencia)
    with BaseEm(anterior, cfg=cfg, permitir_nao_apta=True) as base:
        janela = ler_janela(base, referencia, cfg.universo.janela_pregoes)
    return None if janela is None else calcular_universo(janela, cfg.universo)


def carregar_universo(cfg: Config, cal: Calendario, desde: date, ate: date) -> ResumoUniverso:
    """Calcula e grava o Universo dos meses dos anos de `desde` a `ate` (a partição é o ano inteiro: o ano de
    `desde` é refeito desde janeiro), até `ate`."""
    resumo = ResumoUniverso()

    def calcular_ano(ano: int) -> pl.DataFrame:
        meses = []
        for referencia in pregoes_de_referencia(cal, date(ano, 1, 1), min(date(ano, 12, 31), ate)):
            df = universo_do_mes(cfg, cal, referencia)
            if df is None:
                resumo.sem_janela.append(referencia.replace(day=1))
                continue
            meses.append(df)
            resumo.meses.append(referencia.replace(day=1))
        return pl.concat(meses) if meses else pl.DataFrame(schema=UNIVERSO)

    gravar_por_ano(cfg, TABELA, range(desde.year, ate.year + 1), calcular_ano)
    return resumo
