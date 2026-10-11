"""Leitura dos artefatos gravados de uma Rodada (`runs/backtest/<rodada>/`, escritos por `backtest.persistencia`) para
os relatórios: `config.json`, `metricas.json` (o contrato `Metricas`) e os Parquets de patrimônio, posições, trades,
execuções e IR.

Fica em `relatorio` (e não em `persistencia`) porque `persistencia` grava o dashboard ao fim da Rodada: ler daqui
evita o ciclo `persistencia` → `dashboard` → `persistencia`.
"""

from __future__ import annotations

import json
from dataclasses import dataclass
from decimal import Decimal
from pathlib import Path

import polars as pl

from mercado.backtest.metricas import Metricas

PARQUETS = ("patrimonio", "posicoes", "trades", "execucoes", "ir")
"""Os Parquets da Rodada que os relatórios leem."""


class RodadaIlegivel(ValueError):
    """O diretório não é uma Rodada gravada (falta `config.json`/`metricas.json`/Parquet, ou estão fora do contrato)."""


@dataclass(frozen=True)
class DadosRodada:
    """Os artefatos de uma Rodada que os relatórios leem. `versao` é a da configuração do backtest
    (`config.json` → `config_backtest.versao`): a Versão comparada entre Rodadas."""

    nome: str
    versao: str
    metricas: Metricas
    patrimonio: pl.DataFrame
    posicoes: pl.DataFrame
    trades: pl.DataFrame
    execucoes: pl.DataFrame
    ir: pl.DataFrame

    @property
    def capital_inicial(self) -> Decimal:
        return self.metricas.carteira.capital_inicial


def ler_rodada(diretorio: Path) -> DadosRodada:
    """Lê os artefatos da Rodada em `diretorio` (`RodadaIlegivel` se não for uma Rodada gravada ou se o `config.json`
    não trouxer a versão da configuração)."""
    faltando = [
        nome
        for nome in ("config.json", "metricas.json", *(f"{p}.parquet" for p in PARQUETS))
        if not (diretorio / nome).is_file()
    ]
    if faltando:
        raise RodadaIlegivel(f"{diretorio} não é uma Rodada gravada: falta {', '.join(faltando)}")
    try:
        config = json.loads((diretorio / "config.json").read_text(encoding="utf-8"))
        metricas = Metricas.model_validate_json((diretorio / "metricas.json").read_text(encoding="utf-8"))
        quadros = {p: pl.read_parquet(diretorio / f"{p}.parquet") for p in PARQUETS}
    except (ValueError, OSError, pl.exceptions.PolarsError) as erro:
        raise RodadaIlegivel(f"{diretorio}: artefatos ilegíveis: {erro}") from erro
    return DadosRodada(
        nome=_nome(config, diretorio),
        versao=_versao(config, diretorio),
        metricas=metricas,
        patrimonio=quadros["patrimonio"],
        posicoes=quadros["posicoes"],
        trades=quadros["trades"],
        execucoes=quadros["execucoes"],
        ir=quadros["ir"],
    )


def _nome(config: object, diretorio: Path) -> str:
    rodada = config.get("rodada") if isinstance(config, dict) else None
    return rodada if isinstance(rodada, str) and rodada else diretorio.name


def _versao(config: object, diretorio: Path) -> str:
    """`config_backtest.versao` do `config.json` (contrato de `persistencia.montar_config`)."""
    bloco = config.get("config_backtest") if isinstance(config, dict) else None
    versao = bloco.get("versao") if isinstance(bloco, dict) else None
    if not isinstance(versao, str) or not versao:
        raise RodadaIlegivel(f"{diretorio}: config.json sem config_backtest.versao")
    return versao
