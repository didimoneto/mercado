"""Splits fixos da avaliação (ADR 0002): Treino 2012–2019, Validação 2020–2022, Teste 2023–2025 (travado) e Paper
trading de jul/2026 em diante.

Uma Rodada cobre um Split: do primeiro ao último pregão da base dentro das datas dele. O Teste só roda com pedido
explícito (`--incluir-teste`); o Paper trading não é Split de Rodada (o motor avança a Conta um pregão por vez).
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
from datetime import date
from typing import Literal, get_args

NomeSplit = Literal["treino", "validacao", "teste"]
"""Splits que uma Rodada pode cobrir (o Paper trading avança pregão a pregão, fora do `rodar`)."""
NOMES_SPLIT: tuple[NomeSplit, ...] = get_args(NomeSplit)


@dataclass(frozen=True)
class Split:
    nome: NomeSplit
    inicio: date
    fim: date


SPLITS: Mapping[str, Split] = {
    "treino": Split("treino", date(2012, 1, 1), date(2019, 12, 31)),
    "validacao": Split("validacao", date(2020, 1, 1), date(2022, 12, 31)),
    "teste": Split("teste", date(2023, 1, 1), date(2025, 12, 31)),
}


class SplitTravado(PermissionError):
    """O Split Teste foi pedido sem `incluir_teste` (ADR 0002: o Teste só roda com pedido explícito)."""


class SplitDesconhecido(ValueError):
    """Nome que não é Split de Rodada."""


def split_da_rodada(nome: str, *, incluir_teste: bool = False) -> Split:
    """O Split `nome`; `SplitTravado` para o Teste sem `incluir_teste`, `SplitDesconhecido` para nome desconhecido."""
    split = SPLITS.get(nome)
    if split is None:
        raise SplitDesconhecido(f"Split desconhecido {nome!r}; use um de {list(NOMES_SPLIT)}")
    if split.nome == "teste" and not incluir_teste:
        raise SplitTravado("o Split Teste é travado: rode com --incluir-teste para pedi-lo explicitamente")
    return split
