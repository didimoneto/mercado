"""Uma Rodada sobre um Split: abre a base em D = fim do Split (`BaseEm`, recusada se a base não está apta), monta o
`PainelPIT` dos pregões do Split com o calendário da B3 da base (`calendario_da_base`: os pregões gravados, inclusive
os depois do Split, que dizem se o último pregão do Split é o último do mês) e roda o motor com as Ordens.

O Teste só roda com `incluir_teste=True` (ADR 0002). `rodar_e_gravar` roda e grava os artefatos da Rodada
(`backtest.persistencia`: trades, métricas, visão do revisor, `config.json` com o `carga_id` da base e o commit) em
`runs/backtest/<rodada>/`, com o log do motor capturado sem data/hora.
"""

from __future__ import annotations

import logging
from collections.abc import Iterable, Sequence
from dataclasses import dataclass
from pathlib import Path

from mercado.backtest.config import CfgBacktest
from mercado.backtest.metricas import Metricas, calcular_metricas
from mercado.backtest.motor import Motor
from mercado.backtest.ordens import Ordem
from mercado.backtest.painel import ATIVO_REFERENCIA, SemPregoes, painel_da_base
from mercado.backtest.persistencia import (
    RUNS_BACKTEST,
    Procedencia,
    capturar_log_do_motor,
    gravar_rodada,
    procedencia_do_codigo,
)
from mercado.backtest.resultado import ResultadoRodada
from mercado.backtest.splits import NomeSplit, split_da_rodada
from mercado.backtest.trades import Trade, trades_da_rodada
from mercado.config import Config, carregar_config
from mercado.pit.base_em import BaseEm
from mercado.regras.calendario import Calendario, calendario_da_base

log = logging.getLogger(__name__)


@dataclass(frozen=True)
class PedidoRodada:
    split: str
    incluir_teste: bool = False


@dataclass(frozen=True)
class RodadaGravada:
    diretorio: Path
    resultado: ResultadoRodada
    trades: tuple[Trade, ...]
    metricas: Metricas


def executar_rodada(
    ordens: Iterable[Ordem],
    pedido: PedidoRodada,
    cfg: CfgBacktest,
    *,
    cfg_dados: Config | None = None,
    calendario: Calendario | None = None,
) -> ResultadoRodada:
    """Roda as Ordens no Split pedido (`SplitTravado`, `SplitDesconhecido`, `BaseNaoApta`; `SemPregoes` se a base
    não cobre o Split). `calendario` (padrão: `calendario_da_base` da base de `cfg_dados`) diz os últimos pregões
    dos meses."""
    return _simular(ordens, pedido, cfg, cfg_dados=cfg_dados, calendario=calendario).resultado


def rodar_e_gravar(
    ordens: Sequence[Ordem],
    pedido: PedidoRodada,
    cfg: CfgBacktest,
    *,
    runs: Path = RUNS_BACKTEST,
    cfg_dados: Config | None = None,
    calendario: Calendario | None = None,
    ordens_invalidas: int = 0,
) -> RodadaGravada:
    """`executar_rodada` + trades, métricas e artefatos em `runs/backtest/<rodada>/` (mesmas exceções).
    `ordens_invalidas` são as linhas do arquivo de Ordens recusadas na leitura (fora do contrato), que o motor não
    chega a ver."""
    with capturar_log_do_motor() as log_motor:
        simulacao = _simular(ordens, pedido, cfg, cfg_dados=cfg_dados, calendario=calendario)
        resultado = simulacao.resultado
        trades = tuple(trades_da_rodada(resultado))
        metricas = calcular_metricas(resultado, trades, split=simulacao.split, ordens_invalidas=ordens_invalidas)
        # O resumo do motor só vê as Ordens entregues a ele; esta linha fecha a conta com o `metricas.json`.
        log.info(
            "Ordens da Rodada: %d recebidas (%d entregues ao motor + %d recusadas na leitura), %d recusadas, "
            "%d não executadas",
            metricas.ordens.recebidas,
            resultado.ordens_recebidas,
            ordens_invalidas,
            metricas.ordens.recusadas,
            metricas.ordens.nao_executadas,
        )
    commit, codigo_diff = procedencia_do_codigo()
    procedencia = Procedencia(simulacao.split, pedido.incluir_teste, simulacao.carga_id, commit, codigo_diff)
    diretorio = gravar_rodada(
        runs,
        resultado,
        ordens=ordens,
        trades=trades,
        metricas=metricas,
        procedencia=procedencia,
        log_motor=log_motor.getvalue(),
    )
    return RodadaGravada(diretorio, resultado, trades, metricas)


@dataclass(frozen=True)
class _Simulacao:
    """O que `_simular` devolve: o resultado do motor, o `carga_id` da base usada e o nome (validado) do Split."""

    resultado: ResultadoRodada
    carga_id: str | None
    split: NomeSplit


def _simular(
    ordens: Iterable[Ordem],
    pedido: PedidoRodada,
    cfg: CfgBacktest,
    *,
    cfg_dados: Config | None,
    calendario: Calendario | None,
) -> _Simulacao:
    split = split_da_rodada(pedido.split, incluir_teste=pedido.incluir_teste)
    cfg_dados = cfg_dados if cfg_dados is not None else carregar_config()
    with BaseEm(split.fim, cfg=cfg_dados) as base:
        carga_id = None if base.estado is None else base.estado.carga_id
        if calendario is None:
            calendario = calendario_da_base(cfg_dados.parquet_dir)
        try:
            painel = painel_da_base(
                base, split.inicio, fim=split.fim, extras=(ATIVO_REFERENCIA,), calendario=calendario
            )
        except SemPregoes as erro:
            raise SemPregoes(f"a base não tem pregões no Split {split.nome} ({split.inicio} a {split.fim})") from erro
    return _Simulacao(Motor(painel, cfg).rodar(ordens), carga_id, split.nome)
