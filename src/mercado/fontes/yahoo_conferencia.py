"""Adaptador do Yahoo Finance para a conferência do preço ajustado (techspec: só checagem, nunca dado da base).

O Yahoo entra só aqui, pelo grupo opcional `conferencia` (`uv sync --extra conferencia`, yfinance), e nada do que
ele devolve é gravado em tabela. Este módulo só busca os fechamentos ajustados (`obter_yahoo`, no schema
`SCHEMA_AJUSTADOS`); a comparação com a base e o veredito ficam em `mercado.qualidade.conferencia_yahoo`.
Falha do Yahoo (sem yfinance, sem rede, limite de requisições) levanta `ConferenciaIndisponivel`.
"""

from __future__ import annotations

from collections.abc import Callable, Sequence
from datetime import date, timedelta
from typing import Any

import polars as pl

SUFIXO_YAHOO = ".SA"  # ações da B3 no Yahoo: PETR4 -> PETR4.SA

SCHEMA_AJUSTADOS = pl.Schema({"ticker": pl.String(), "data": pl.Date(), "ajustado": pl.Float64()})


class ConferenciaIndisponivel(RuntimeError):
    """O Yahoo não respondeu (yfinance ausente, sem rede, limite de requisições...)."""


ObterAjustados = Callable[[Sequence[str], date, date], pl.DataFrame]
"""(tickers da B3, início, fim inclusive) -> fechamentos ajustados no schema `SCHEMA_AJUSTADOS`; ticker sem
histórico fica de fora; falha geral levanta `ConferenciaIndisponivel`."""


def obter_yahoo(tickers: Sequence[str], inicio: date, fim: date) -> pl.DataFrame:
    """Fechamentos ajustados (`Adj Close`, proventos e desdobramentos) do Yahoo, uma requisição para todos."""
    try:
        import yfinance  # grupo opcional `conferencia`
    except ImportError as erro:
        raise ConferenciaIndisponivel("yfinance não instalado (uv sync --extra conferencia)") from erro
    simbolos = [t + SUFIXO_YAHOO for t in tickers]
    try:
        quadro = yfinance.download(
            simbolos,
            start=inicio.isoformat(),
            end=(fim + timedelta(days=1)).isoformat(),  # o `end` do Yahoo é exclusivo
            auto_adjust=False,
            actions=False,
            progress=False,
            threads=False,
            multi_level_index=True,
        )
    except Exception as erro:  # biblioteca externa: qualquer falha dela é "Yahoo indisponível"
        raise ConferenciaIndisponivel(f"Yahoo falhou: {type(erro).__name__}: {erro}") from erro
    if quadro is None or quadro.empty or "Adj Close" not in quadro.columns.get_level_values(0):
        raise ConferenciaIndisponivel("Yahoo não devolveu nenhum fechamento ajustado (limite de requisições?)")
    return _ajustados_do_yahoo(quadro["Adj Close"])


def _ajustados_do_yahoo(ajustado: Any) -> pl.DataFrame:
    """O `Adj Close` do yfinance (DataFrame do pandas, uma coluna por símbolo) no schema `SCHEMA_AJUSTADOS`."""
    linhas: list[dict[str, Any]] = []
    for simbolo in ajustado.columns:
        ticker = str(simbolo).removesuffix(SUFIXO_YAHOO)
        for instante, valor in ajustado[simbolo].dropna().items():
            linhas.append({"ticker": ticker, "data": instante.date(), "ajustado": float(valor)})
    return pl.DataFrame(linhas, schema=SCHEMA_AJUSTADOS)
