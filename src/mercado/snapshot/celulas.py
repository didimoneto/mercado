"""Auxiliares de célula dos renderizadores do Snapshot (`snapshot.resumo`, `snapshot.detalhes`, `snapshot.tabelas`):
converter o valor de uma célula lida da base (Decimal, float, int ou nulo) em número e fazer as contas pequenas que
a formatação precisa. Nada aqui lê a base nem formata texto (isso é de `snapshot.leitura` e `snapshot.formato`).
"""

from __future__ import annotations

from decimal import Decimal

import polars as pl

DIAS_UTEIS_ANO = 252


def por_ticker(df: pl.DataFrame) -> dict[str, dict[str, object]]:
    """As linhas de `df` (uma por ticker) indexadas pelo ticker."""
    return {str(r["ticker"]): r for r in df.iter_rows(named=True)}


def como_float(valor: object) -> float | None:
    """Número de uma célula (Decimal, float ou nulo) como float."""
    if valor is None:
        return None
    if isinstance(valor, Decimal | int | float):
        return float(valor)
    raise TypeError(f"não é número: {valor!r}")


def relativo(valor: object, referencia: object) -> float | None:
    """`valor / referencia − 1` (nulo sem um deles ou com referência zero)."""
    a, b = como_float(valor), como_float(referencia)
    return None if a is None or not b else a / b - 1


def cdi_anual(cdi_dia: Decimal) -> float:
    """O CDI diário (% ao dia) anualizado por `DIAS_UTEIS_ANO` dias úteis, em fração."""
    return (1 + float(cdi_dia) / 100) ** DIAS_UTEIS_ANO - 1
