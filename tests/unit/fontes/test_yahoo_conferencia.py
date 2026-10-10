"""Adaptador do Yahoo sem rede: falhas do yfinance e leitura do `Adj Close` (8.3)."""

from __future__ import annotations

import sys
import types
from datetime import date, datetime

import pytest

from mercado.fontes import yahoo_conferencia as yc


def test_obter_yahoo_sem_yfinance_fica_indisponivel(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setitem(sys.modules, "yfinance", None)  # import levanta ImportError
    with pytest.raises(yc.ConferenciaIndisponivel, match="uv sync --extra conferencia"):
        yc.obter_yahoo(["PETR4"], date(2025, 1, 2), date(2025, 1, 10))


def test_obter_yahoo_converte_excecao_e_resposta_vazia(monkeypatch: pytest.MonkeyPatch) -> None:
    pd = pytest.importorskip("pandas")
    falso = types.ModuleType("yfinance")
    chamadas: list[dict[str, object]] = []

    def download(simbolos, **opcoes):  # type: ignore[no-untyped-def]
        chamadas.append({"simbolos": simbolos, **opcoes})
        raise RuntimeError("Too Many Requests")

    falso.download = download  # type: ignore[attr-defined]
    monkeypatch.setitem(sys.modules, "yfinance", falso)
    with pytest.raises(yc.ConferenciaIndisponivel, match="Too Many Requests"):
        yc.obter_yahoo(["PETR4"], date(2025, 1, 2), date(2025, 1, 10))
    assert chamadas[0]["simbolos"] == ["PETR4.SA"]
    assert (chamadas[0]["start"], chamadas[0]["end"], chamadas[0]["auto_adjust"]) == ("2025-01-02", "2025-01-11", False)
    falso.download = lambda simbolos, **opcoes: pd.DataFrame()  # type: ignore[attr-defined]
    with pytest.raises(yc.ConferenciaIndisponivel, match="nenhum fechamento"):
        yc.obter_yahoo(["PETR4"], date(2025, 1, 2), date(2025, 1, 10))


def test_obter_yahoo_le_o_adj_close_por_simbolo(monkeypatch: pytest.MonkeyPatch) -> None:
    pd = pytest.importorskip("pandas")
    indice = pd.DatetimeIndex([datetime(2025, 1, 2), datetime(2025, 1, 3)], name="Date")
    colunas = pd.MultiIndex.from_tuples(
        [("Adj Close", "PETR4.SA"), ("Adj Close", "VALE3.SA"), ("Close", "PETR4.SA"), ("Close", "VALE3.SA")]
    )
    quadro = pd.DataFrame([[26.0, 60.0, 37.0, 70.0], [26.5, float("nan"), 38.0, 71.0]], index=indice, columns=colunas)
    falso = types.ModuleType("yfinance")
    falso.download = lambda simbolos, **opcoes: quadro  # type: ignore[attr-defined]
    monkeypatch.setitem(sys.modules, "yfinance", falso)
    ajustados = yc.obter_yahoo(["PETR4", "VALE3"], date(2025, 1, 2), date(2025, 1, 3))
    assert ajustados.schema == yc.SCHEMA_AJUSTADOS
    assert ajustados.rows() == [
        ("PETR4", date(2025, 1, 2), 26.0),
        ("PETR4", date(2025, 1, 3), 26.5),
        ("VALE3", date(2025, 1, 2), 60.0),  # NaN fica de fora
    ]
