"""O diagnóstico do reuso das Decisões (`mercado.rodada.reuso.DesfechoReuso`): `identico` e `so_procedencia` (só o
`config.json`, que leva o código da execução, diferiu; mesmos arquivos dos dois lados)."""

from __future__ import annotations

from pathlib import Path
from typing import cast

import pytest

from mercado.backtest.rodada import RodadaGravada
from mercado.rodada.reuso import ARQUIVO_CONFIG_BACKTEST, DesfechoReuso


def _desfecho(
    diferentes: tuple[str, ...] = (), so_no_original: tuple[str, ...] = (), so_no_reuso: tuple[str, ...] = ()
) -> DesfechoReuso:
    return DesfechoReuso(
        rodada="v001-treino-amostrada-1",
        original=Path("backtest"),
        destino=Path("reuso"),
        gravada=cast(RodadaGravada, None),
        diferentes=diferentes,
        so_no_original=so_no_original,
        so_no_reuso=so_no_reuso,
    )


def test_config_backtest_e_o_artefato_do_motor_com_o_codigo() -> None:
    assert ARQUIVO_CONFIG_BACKTEST == "config.json"


def test_identico_nao_e_so_procedencia() -> None:
    r = _desfecho()
    assert r.identico and not r.so_procedencia


def test_so_o_config_diferente_e_so_procedencia() -> None:
    r = _desfecho(diferentes=("config.json",))
    assert not r.identico and r.so_procedencia


@pytest.mark.parametrize(
    "campos",
    [
        {"diferentes": ("config.json", "trades.parquet")},
        {"diferentes": ("metricas.json",)},
        {"diferentes": ("config.json",), "so_no_original": ("ir.parquet",)},
        {"diferentes": ("config.json",), "so_no_reuso": ("decisoes/x.json",)},
        {"so_no_original": ("config.json",)},
    ],
)
def test_outras_diferencas_nao_sao_so_procedencia(campos: dict[str, tuple[str, ...]]) -> None:
    r = _desfecho(**campos)
    assert not r.identico and not r.so_procedencia
