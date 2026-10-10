"""Gravação dos derivados materializados por ano (a partição de `universo` e `opcoes_gregas` é o ano inteiro)."""

from __future__ import annotations

import logging
from collections.abc import Callable, Iterable

import polars as pl

from mercado.config import Config
from mercado.tabelas.escrita import escrever_tabelas

log = logging.getLogger(__name__)


def gravar_por_ano(cfg: Config, tabela: str, anos: Iterable[int], calcular_ano: Callable[[int], pl.DataFrame]) -> None:
    """Para cada ano, calcula as linhas com `calcular_ano(ano)` e regrava a partição desse ano de `tabela`."""
    for ano in anos:
        linhas = calcular_ano(ano)
        escrever_tabelas({tabela: linhas}, cfg.parquet_dir, anos=[ano])
        log.info("%s %s: %d linhas", tabela, ano, linhas.height)
