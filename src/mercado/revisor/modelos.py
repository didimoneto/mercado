"""Modelo base do pacote `revisor` (congelado, sem campos extras), como `ModeloRodada`, `ModeloRegra` e
`ModeloFechado` nos outros pacotes."""

from __future__ import annotations

from pydantic import BaseModel, ConfigDict


class ModeloRevisor(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")
