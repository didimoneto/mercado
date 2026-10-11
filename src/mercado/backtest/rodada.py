"""Uma Rodada sobre um Split: abre a base em D = fim do Split (`BaseEm`, recusada se a base não está apta), monta o
`PainelPIT` dos pregões do Split com o calendário da B3 da base (`calendario_da_base`: os pregões gravados, inclusive
os depois do Split, que dizem se o último pregão do Split é o último do mês) e roda o motor com as Ordens.

O Teste só roda com `incluir_teste=True` (ADR 0002). A persistência dos artefatos em `runs/` entra com as métricas.
"""

from __future__ import annotations

from collections.abc import Iterable
from dataclasses import dataclass

from mercado.backtest.config import CfgBacktest
from mercado.backtest.motor import Motor, ResultadoRodada
from mercado.backtest.ordens import Ordem
from mercado.backtest.painel import ATIVO_REFERENCIA, SemPregoes, painel_da_base
from mercado.backtest.splits import split_da_rodada
from mercado.config import Config, carregar_config
from mercado.pit.base_em import BaseEm
from mercado.regras.calendario import Calendario, calendario_da_base


@dataclass(frozen=True)
class PedidoRodada:
    split: str
    incluir_teste: bool = False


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
    split = split_da_rodada(pedido.split, incluir_teste=pedido.incluir_teste)
    cfg_dados = cfg_dados if cfg_dados is not None else carregar_config()
    with BaseEm(split.fim, cfg=cfg_dados) as base:
        if calendario is None:
            calendario = calendario_da_base(cfg_dados.parquet_dir)
        try:
            painel = painel_da_base(
                base, split.inicio, fim=split.fim, extras=(ATIVO_REFERENCIA,), calendario=calendario
            )
        except SemPregoes as erro:
            raise SemPregoes(f"a base não tem pregões no Split {split.nome} ({split.inicio} a {split.fim})") from erro
    return Motor(painel, cfg).rodar(ordens)
