"""Estratégias de referência (PRD backtest F7): benchmarks e detectores de bug, sem LLM, no contrato de Ordem v1.

- `bh_bova11`: buy & hold de BOVA11 (RF-26);
- `cdi`: 100% CDI, nenhuma Ordem (RF-26);
- `momentum`: top-N do Universo pelo retorno de 6–12 meses, rebalanceamento mensal (RF-27);
- `venda_coberta`: BOVA11 + call fora do dinheiro do vencimento mensal seguinte (RF-28);
- `aleatoria`: Ordens válidas sorteadas de uma semente (RF-29).

Cada uma decide no fechamento de cada pregão com a `VisaoPregao` do painel dela e a Conta simulada
(`base.Estrategia`); a Rodada grava as Ordens decididas em `ordens.jsonl`, e rodar esse arquivo com
`mercado backtest rodar` reproduz a Rodada byte a byte. Parâmetros e a configuração do motor de cada uma em
`config/estrategias.yaml` (`config.CfgEstrategias`).
"""

from __future__ import annotations

from typing import Literal, assert_never, get_args

from mercado.backtest.config import CfgBacktest
from mercado.backtest.estrategias.aleatoria import Aleatoria
from mercado.backtest.estrategias.base import Estrategia
from mercado.backtest.estrategias.bh_bova11 import BuyHold
from mercado.backtest.estrategias.cdi import Cdi
from mercado.backtest.estrategias.config import CfgEstrategias, cfg_do_motor
from mercado.backtest.estrategias.momentum import Momentum
from mercado.backtest.estrategias.venda_coberta import VendaCoberta

NomeEstrategia = Literal["bh_bova11", "cdi", "momentum", "venda_coberta", "aleatoria"]
NOMES_ESTRATEGIAS: tuple[NomeEstrategia, ...] = get_args(NomeEstrategia)
SEMENTE_PADRAO = 1
"""Primeira semente da aleatória (as N sementes de uma série são 1, 2, ..., N)."""


class EstrategiaDesconhecida(ValueError):
    """Nome que não é Estratégia de referência."""


def nome_estrategia(nome: str) -> NomeEstrategia:
    """`nome` conferido contra as Estratégias de referência (`EstrategiaDesconhecida` se não for uma)."""
    for valido in NOMES_ESTRATEGIAS:
        if nome == valido:
            return valido
    raise EstrategiaDesconhecida(f"estratégia desconhecida {nome!r}; use uma de {list(NOMES_ESTRATEGIAS)}")


def criar_estrategia(
    nome: NomeEstrategia, cfg: CfgEstrategias, *, semente: int | None = None
) -> tuple[Estrategia, CfgBacktest]:
    """A estratégia `nome` (já validada: `nome_estrategia`) e a configuração do motor (Regras de risco) que ela
    declara. `semente` só vale (e é obrigatória) para a aleatória."""
    match nome:
        case "aleatoria":
            if semente is None:
                raise ValueError("a estratégia aleatória exige uma semente")
            return Aleatoria(cfg.aleatoria, semente), cfg_do_motor(cfg.aleatoria)
        case _ if semente is not None:
            raise ValueError(f"a semente vale só para a estratégia aleatória, não para {nome}")
        case "bh_bova11":
            return BuyHold(cfg.bh_bova11), cfg_do_motor(cfg.bh_bova11)
        case "cdi":
            return Cdi(), cfg_do_motor(cfg.cdi)
        case "momentum":
            return Momentum(cfg.momentum), cfg_do_motor(cfg.momentum)
        case "venda_coberta":
            motor = cfg_do_motor(cfg.venda_coberta)
            return VendaCoberta(cfg.venda_coberta, lote_opcoes=motor.opcoes.lote), motor
        case _:
            assert_never(nome)


__all__ = [
    "NOMES_ESTRATEGIAS",
    "SEMENTE_PADRAO",
    "Aleatoria",
    "BuyHold",
    "Cdi",
    "Estrategia",
    "EstrategiaDesconhecida",
    "Momentum",
    "NomeEstrategia",
    "VendaCoberta",
    "criar_estrategia",
    "nome_estrategia",
]
