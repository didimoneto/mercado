"""Conferência do preço ajustado da base com o Yahoo Finance (techspec: só checagem, nunca dado da base).

Os ajustados do Yahoo chegam pelo adaptador `mercado.fontes.yahoo_conferencia` (`ObterAjustados`); aqui ficam a
comparação e o veredito. O resultado vira linhas do relatório de qualidade e, se a divergência passar do limite, um
problema crítico (check `divergencia_yahoo` de `mercado.qualidade.checks`).

Método (parâmetros em `config/dados.yaml` > `qualidade.conferencia`):

1. `tickers` ações ON/PN do lote padrão de maior volume financeiro nos últimos `janela_pregoes` pregões da base.
   Units ficam de fora: os serviços da B3 não informam proventos em dinheiro de units (tasks/PENDENCIAS.md), então
   a divergência delas mediria essa lacuna conhecida, não o ajuste.
2. Para cada ticker, os pregões em que a base e o Yahoo têm fechamento ajustado; o último deles é a âncora, e
   `datas` pregões são sorteados entre os demais com semente fixa (`semente` + ticker: o mesmo sorteio para os
   mesmos dados; um pregão novo na base muda a âncora e o sorteio). Os pregões sorteados, em ordem, mais a âncora
   formam uma cadeia; cada elo (t1, t2) é um ponto.
3. Em cada ponto compara-se a razão adj(t1)/adj(t2) da base com a do Yahoo: divergência = |razão base ÷ razão
   Yahoo − 1|. A razão elimina a escala (cada fonte ajusta para uma data diferente) e cada elo cobre só os
   proventos entre dois pregões vizinhos do sorteio.

O ajuste da base é `BaseEm(D).precos(ajustado=True)` com D = último pregão (os proventos liberados até D). Falha
do Yahoo (sem yfinance, sem rede, limite de requisições, ticker sem histórico) nunca levanta para quem chama a
conferência: vira `ResultadoConferencia.erro` ou `sem_dados`.
"""

from __future__ import annotations

import logging
import random
from collections.abc import Sequence
from dataclasses import dataclass, field
from datetime import date
from typing import Any

import polars as pl

from mercado.config import ConferenciaConfig
from mercado.fontes.yahoo_conferencia import SCHEMA_AJUSTADOS, ConferenciaIndisponivel, ObterAjustados, obter_yahoo
from mercado.pit.base_em import BaseEm
from mercado.regras.classes import TPMERC_LOTE

log = logging.getLogger(__name__)

TABELAS = ("precos", "proventos", "pregoes")  # o que a conferência lê da base (o ajuste usa os proventos)

SCHEMA_PONTOS = pl.Schema(
    {
        "ticker": pl.String(),
        "t1": pl.Date(),
        "t2": pl.Date(),
        "razao_base": pl.Float64(),
        "razao_yahoo": pl.Float64(),
        "divergencia": pl.Float64(),
    }
)


@dataclass(frozen=True)
class ResultadoConferencia:
    tickers: tuple[str, ...]  # os conferidos (sorteados por liquidez)
    cfg: ConferenciaConfig  # os parâmetros da conferência (tolerância e fração mínima decidem o veredito)
    pontos: pl.DataFrame = field(default_factory=lambda: pl.DataFrame(schema=SCHEMA_PONTOS))
    sem_dados: tuple[str, ...] = ()  # tickers sem pregões em comum com o Yahoo
    erro: str | None = None  # conferência não pôde rodar (Yahoo indisponível ou tabelas fora da base): nenhum ponto

    @property
    def dentro(self) -> int:
        """Pontos com divergência até a tolerância."""
        return int((self.pontos["divergencia"] <= self.cfg.tolerancia).sum())

    @property
    def fracao_dentro(self) -> float | None:
        """Fração dos pontos dentro da tolerância (None sem pontos)."""
        return self.dentro / self.pontos.height if self.pontos.height else None

    @property
    def aprovada(self) -> bool | None:
        """Se a base passou (None quando não houve pontos para decidir)."""
        fracao = self.fracao_dentro
        return None if fracao is None else fracao >= self.cfg.fracao_minima

    def piores(self) -> pl.DataFrame:
        """Os pontos da maior divergência para a menor (empate: ticker e t1, para a saída não variar)."""
        return self.pontos.sort(["divergencia", "ticker", "t1"], descending=[True, False, False])


def tickers_liquidos(base: BaseEm, cfg: ConferenciaConfig) -> list[str]:
    """As `cfg.tickers` ações ON/PN do lote padrão de maior volume nos últimos `cfg.janela_pregoes` pregões de D."""
    consulta = """
        WITH janela AS (SELECT data FROM pregoes ORDER BY data DESC LIMIT $janela)
        SELECT ticker, sum(vol_financeiro) AS volume
        FROM precos
        WHERE data IN (SELECT data FROM janela) AND tpmerc = $tpmerc AND classe = 'acao'
          AND (starts_with(especi, 'ON') OR starts_with(especi, 'PN'))
        GROUP BY ticker
        ORDER BY volume DESC, ticker
        LIMIT $tickers
    """
    parametros = {"janela": cfg.janela_pregoes, "tpmerc": TPMERC_LOTE, "tickers": cfg.tickers}
    return base.sql(consulta, parametros)["ticker"].to_list()


def ajustados_da_base(base: BaseEm, tickers: Sequence[str]) -> pl.DataFrame:
    """Fechamentos ajustados da base em D (lote padrão) no schema `SCHEMA_AJUSTADOS`."""
    precos = base.precos(list(tickers), ajustado=True)
    return (
        precos.filter((pl.col("tpmerc") == TPMERC_LOTE) & (pl.col("fechamento") > 0))
        .select("ticker", "data", pl.col("fechamento").cast(pl.Float64()).alias("ajustado"))
        .sort("ticker", "data")
    )


def pontos_de_conferencia(base: pl.DataFrame, yahoo: pl.DataFrame, cfg: ConferenciaConfig) -> pl.DataFrame:
    """Os elos (t1, t2) de cada ticker com as duas razões e a divergência (`SCHEMA_PONTOS`); ver o docstring."""
    comuns = base.join(yahoo, on=["ticker", "data"], how="inner", suffix="_yahoo").filter(pl.col("ajustado_yahoo") > 0)
    linhas: list[dict[str, Any]] = []
    for (ticker,), do_ticker in comuns.sort("ticker", "data").group_by("ticker", maintain_order=True):
        datas = do_ticker["data"].to_list()
        if len(datas) < 2:
            continue
        ancora = datas[-1]
        sorteio = random.Random(f"{cfg.semente}:{ticker}")  # semente em texto: o mesmo sorteio em todo processo
        cadeia = [*sorted(sorteio.sample(datas[:-1], min(cfg.datas, len(datas) - 1))), ancora]
        valores = {d: (b, y) for d, b, y in do_ticker.select("data", "ajustado", "ajustado_yahoo").iter_rows()}
        for t1, t2 in zip(cadeia, cadeia[1:], strict=False):
            razao_base = valores[t1][0] / valores[t2][0]
            razao_yahoo = valores[t1][1] / valores[t2][1]
            linhas.append(
                {
                    "ticker": ticker,
                    "t1": t1,
                    "t2": t2,
                    "razao_base": razao_base,
                    "razao_yahoo": razao_yahoo,
                    "divergencia": abs(razao_base / razao_yahoo - 1),
                }
            )
    return pl.DataFrame(linhas, schema=SCHEMA_PONTOS)


def conferir_com_yahoo(
    base: BaseEm, cfg: ConferenciaConfig, obter: ObterAjustados = obter_yahoo
) -> ResultadoConferencia:
    """Confere o ajuste da base em D com o Yahoo; nunca levanta por falha do Yahoo (vai para `erro`)."""
    tickers = tuple(tickers_liquidos(base, cfg))
    if not tickers:
        return ResultadoConferencia(tickers, cfg, erro="nenhuma ação ON/PN na janela")
    nossos = ajustados_da_base(base, tickers)
    if nossos.is_empty():
        return ResultadoConferencia(tickers, cfg, erro="base sem preços")
    datas: list[date] = nossos["data"].to_list()
    try:
        yahoo = obter(tickers, min(datas), max(datas)).cast(SCHEMA_AJUSTADOS)
    except ConferenciaIndisponivel as erro:
        log.warning("conferência com o Yahoo indisponível: %s", erro)
        return ResultadoConferencia(tickers, cfg, erro=str(erro))
    pontos = pontos_de_conferencia(nossos, yahoo, cfg)
    com_pontos = set(pontos["ticker"].to_list())
    return ResultadoConferencia(tickers, cfg, pontos, tuple(t for t in tickers if t not in com_pontos))
