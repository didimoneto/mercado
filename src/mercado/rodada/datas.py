"""Datas de decisão de uma Rodada (techspec "Integridade da Avaliação", RF-18/RF-19).

- Rodada amostrada: `pregoes_do_split[3::10]` — um pregão a cada 10, com o deslocamento fixo 3, igual para todas as
  Versões no mesmo Split (as datas só dependem dos pregões do Split na base, nunca da Versão), o que permite a
  comparação pareada entre Versões;
- Rodada completa: todos os pregões do Split.

`hash_das_datas` é o sha256 das datas ISO, uma por linha: fica no `rodada.yaml` e duas Rodadas só são comparáveis com
o mesmo hash (a mesma base com outros pregões no Split daria outras datas).
"""

from __future__ import annotations

import hashlib
from collections.abc import Sequence
from datetime import date
from typing import Literal, get_args

TipoRodada = Literal["amostrada", "completa"]
TIPOS_RODADA: tuple[TipoRodada, ...] = get_args(TipoRodada)
DESLOCAMENTO = 3
"""Índice do primeiro pregão de decisão da Rodada amostrada."""
PASSO = 10
"""Pregões entre duas Datas de decisão da Rodada amostrada."""


def validar_tipo(tipo: str) -> TipoRodada:
    """`tipo` se for um tipo de Rodada (`ValueError` se não for)."""
    for conhecido in TIPOS_RODADA:
        if tipo == conhecido:
            return conhecido
    raise ValueError(f"tipo de Rodada desconhecido {tipo!r}; use um de {list(TIPOS_RODADA)}")


def datas_de_decisao(pregoes_do_split: Sequence[date], tipo: TipoRodada) -> tuple[date, ...]:
    """As Datas de decisão da Rodada `tipo` sobre os pregões do Split (em ordem estritamente crescente)."""
    validar_tipo(tipo)
    pregoes = tuple(pregoes_do_split)
    if any(b <= a for a, b in zip(pregoes, pregoes[1:], strict=False)):
        raise ValueError("os pregões do Split precisam estar em ordem estritamente crescente")
    return pregoes if tipo == "completa" else pregoes[DESLOCAMENTO::PASSO]


def hash_das_datas(datas: Sequence[date]) -> str:
    """sha256 (hex) das datas ISO, uma por linha (com quebra no fim de cada uma)."""
    return hashlib.sha256("".join(f"{d.isoformat()}\n" for d in datas).encode()).hexdigest()
