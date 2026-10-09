"""`data/estado.json`: se a base está apta, de qual carga e até qual pregão (techspec, Monitoramento).

Só uma Base apta alimenta Rodadas e o Paper trading: `mercado.pit.base_em.BaseEm` lê este arquivo e
recusa a base quando `apta` é falso, quando o arquivo não existe ou quando ele é inválido. Quem gera o
estado a cada carga é o relatório de qualidade (Tarefa 8.0).
"""

from __future__ import annotations

import os
from datetime import date
from pathlib import Path

from pydantic import AwareDatetime, BaseModel, ConfigDict, ValidationError

from mercado.config import Config


class Estado(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    apta: bool
    carga_id: str
    ultima_carga: AwareDatetime
    ultimo_pregao: date | None


class EstadoInvalido(ValueError):
    """`data/estado.json` existe mas não é um estado válido."""


def ler_estado(cfg: Config) -> Estado | None:
    """Estado gravado em `cfg.estado_path`; None se a base ainda não tem estado."""
    caminho = cfg.estado_path
    try:
        texto = caminho.read_text(encoding="utf-8")
    except FileNotFoundError:
        return None
    try:
        return Estado.model_validate_json(texto)
    except ValidationError as erro:
        raise EstadoInvalido(f"{caminho}: estado.json inválido\n{erro}") from erro


def gravar_estado(cfg: Config, estado: Estado) -> Path:
    """Grava o estado de forma atômica (temporário + `os.replace`) e devolve o caminho."""
    caminho = cfg.estado_path
    caminho.parent.mkdir(parents=True, exist_ok=True)
    temporario = caminho.with_name(caminho.name + ".tmp")
    temporario.write_text(estado.model_dump_json(indent=2) + "\n", encoding="utf-8")
    os.replace(temporario, caminho)
    return caminho
