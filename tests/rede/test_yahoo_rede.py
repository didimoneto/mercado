"""Conferência com o Yahoo Finance real (`uv run pytest -m rede`; precisa de `uv sync --extra conferencia`)."""

from datetime import date

import polars as pl
import pytest

from mercado.config import ConferenciaConfig
from mercado.fontes import yahoo_conferencia as yc
from mercado.qualidade.conferencia_yahoo import pontos_de_conferencia

pytestmark = pytest.mark.rede


def test_yahoo_real_devolve_ajustados_e_razao_coerente() -> None:
    pytest.importorskip("yfinance")
    ajustados = yc.obter_yahoo(["PETR4", "VALE3"], date(2024, 1, 2), date(2024, 3, 28))
    assert ajustados.schema == yc.SCHEMA_AJUSTADOS
    por_ticker = dict(ajustados.group_by("ticker").len().iter_rows())
    assert set(por_ticker) == {"PETR4", "VALE3"} and min(por_ticker.values()) >= 55  # ~60 pregões no trimestre
    assert ajustados["data"].min() == date(2024, 1, 2) and ajustados["data"].max() <= date(2024, 3, 28)
    # a razão de um ticker com ele mesmo não diverge (a conferência compara razões, não níveis)
    petr = ajustados.filter(pl.col("ticker") == "PETR4").sort("data")
    pontos = pontos_de_conferencia(petr, petr, ConferenciaConfig(datas=10))
    assert pontos.height == 10 and pontos["divergencia"].max() == pytest.approx(0.0, abs=1e-12)
