"""Curvas diárias de uma Rodada e as figuras que as sobrepõem, comuns ao dashboard (uma Rodada, com o BOVA11) e ao
comparativo (N Rodadas): patrimônio vs CDI e IBOV em base 1 e drawdown.

As séries vêm das mesmas funções de `backtest.metricas` que geram o `metricas.json` (`serie_cdi`,
`normalizar_benchmark`, `serie_drawdown`): o fim de cada curva é o número do `metricas.json` por construção.
"""

from __future__ import annotations

from collections.abc import Iterable, Sequence
from dataclasses import dataclass
from datetime import date
from decimal import Decimal

import plotly.graph_objects as go
import polars as pl

from mercado.backtest.metricas import normalizar_benchmark, serie_cdi, serie_drawdown

HOVER_IDX = "%{x|%Y-%m-%d}: %{y:.4f}<extra>%{fullData.name}</extra>"
HOVER_PCT = "%{x|%Y-%m-%d}: %{y:.2%}<extra>%{fullData.name}</extra>"
COR_DRAWDOWN = "#b42318"
_BENCHMARKS = (
    ("CDI", {"dash": "dot", "color": "#57606a"}),
    ("IBOV", {"dash": "dash", "color": "#8c959f"}),
    ("BOVA11", {"dash": "dashdot", "color": "#afb8c1"}),
)


@dataclass(frozen=True)
class Curvas:
    """Séries diárias alinhadas a `datas`, em base 1 no início: patrimônio / capital inicial, CDI acumulado
    (`metricas.serie_cdi`), IBOV e BOVA11 ÷ primeiro valor conhecido (`metricas.normalizar_benchmark`, None antes
    dele) e o drawdown (`metricas.serie_drawdown`: `1 − P_t / máx(P_0..P_t)`, ≥ 0; a figura o desenha para baixo)."""

    datas: list[date]
    carteira: list[float]
    cdi: list[float]
    ibov: list[float | None]
    bova11: list[float | None]
    drawdown: list[float]

    @property
    def x(self) -> list[str]:
        return [d.isoformat() for d in self.datas]


def curvas(patrimonio: pl.DataFrame, capital_inicial: Decimal) -> Curvas:
    """As `Curvas` do `patrimonio.parquet` da Rodada."""
    valores: list[Decimal] = patrimonio["patrimonio"].to_list()
    return Curvas(
        datas=patrimonio["data"].to_list(),
        carteira=[float(v / capital_inicial) for v in valores],
        cdi=serie_cdi(patrimonio["cdi"].to_list()),
        ibov=normalizar_benchmark(patrimonio["ibov"].to_list()),
        bova11=normalizar_benchmark(patrimonio["bova11"].to_list()),
        drawdown=serie_drawdown(valores),
    )


def figura_patrimonio(rodadas: Sequence[tuple[str, Curvas]], *, titulo: str, com_bova11: bool) -> go.Figure:
    """Uma curva de patrimônio por (rótulo, Curvas) e os benchmarks (CDI, IBOV e, com `com_bova11`, BOVA11) uma vez
    por período distinto, tracejados; com mais de um período, o nome do benchmark leva o período."""
    fig = go.Figure()
    for rotulo, c in rodadas:
        fig.add_trace(go.Scatter(x=c.x, y=c.carteira, name=rotulo, line={"width": 2.5}, hovertemplate=HOVER_IDX))
    periodos: dict[tuple[date, date], Curvas] = {}
    for _, c in rodadas:
        if c.datas:
            periodos.setdefault((c.datas[0], c.datas[-1]), c)
    for (inicio, fim), c in periodos.items():
        sufixo = f" {inicio.isoformat()} a {fim.isoformat()}" if len(periodos) > 1 else ""
        series: tuple[Sequence[float | None], ...] = (c.cdi, c.ibov, c.bova11)
        for (nome, linha), y in zip(_BENCHMARKS, series, strict=True):
            if (nome == "BOVA11" and not com_bova11) or all(v is None for v in y):
                continue
            fig.add_trace(go.Scatter(x=c.x, y=list(y), name=nome + sufixo, line=linha, hovertemplate=HOVER_IDX))
    fig.update_layout(
        title=titulo,
        yaxis_title="valor / valor inicial",
        hovermode="x unified",
        xaxis={"rangeslider": {"visible": True}},
    )
    return fig


def figura_drawdown(rodadas: Sequence[tuple[str, Curvas]], limites: Iterable[float]) -> go.Figure:
    """O drawdown (para baixo, ≤ 0) de cada (rótulo, Curvas) e uma linha por limite distinto da Métrica-alvo das
    Rodadas (`metrica_alvo.limite_drawdown`). Uma Rodada só sai preenchida até o zero."""
    fig = go.Figure()
    sozinha = len(rodadas) == 1
    for rotulo, c in rodadas:
        fig.add_trace(
            go.Scatter(
                x=c.x,
                y=[-v for v in c.drawdown],
                name=rotulo,
                fill="tozeroy" if sozinha else None,
                line={"color": COR_DRAWDOWN} if sozinha else None,
                hovertemplate=HOVER_PCT,
            )
        )
    for limite in sorted(set(limites)):
        fig.add_hline(y=-limite, line={"dash": "dash", "color": "#57606a"}, annotation_text=f"limite −{limite:.0%}")
    fig.update_layout(title="Drawdown", yaxis={"tickformat": ".0%"}, hovermode="x unified")
    return fig
