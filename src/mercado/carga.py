"""Identidade e log de uma carga (`mercado dados carregar|atualizar`).

Cada carga tem um `carga_id` ordenável (instante de início em UTC) que aparece no manifesto, nas
linhas normalizadas e no nome do log `data/logs/<carga_id>.log`.
"""

from __future__ import annotations

import logging
from collections.abc import Iterator
from contextlib import contextmanager
from datetime import UTC, datetime
from pathlib import Path

from mercado.config import Config

_LOGGER_RAIZ = "mercado"
_FORMATO = "%(asctime)s %(levelname)s %(name)s: %(message)s"


def novo_carga_id(agora: datetime) -> str:
    """`AAAAMMDDTHHMMSSZ` do instante `agora` (precisa ter fuso)."""
    if agora.tzinfo is None:
        raise ValueError("novo_carga_id precisa de datetime com fuso")
    return agora.astimezone(UTC).strftime("%Y%m%dT%H%M%SZ")


@contextmanager
def log_da_carga(cfg: Config, carga_id: str) -> Iterator[Path]:
    """Durante o bloco, tudo que o pacote `mercado` registra (DEBUG ou acima) vai para o log da carga."""
    cfg.logs_dir.mkdir(parents=True, exist_ok=True)
    caminho = cfg.logs_dir / f"{carga_id}.log"
    handler = logging.FileHandler(caminho, encoding="utf-8")
    handler.setFormatter(logging.Formatter(_FORMATO))
    handler.setLevel(logging.DEBUG)
    logger = logging.getLogger(_LOGGER_RAIZ)
    nivel_anterior = logger.level
    logger.setLevel(logging.DEBUG)
    logger.addHandler(handler)
    try:
        yield caminho
    finally:
        logger.removeHandler(handler)
        logger.setLevel(nivel_anterior)
        handler.close()
