"""Fechamento de uma execução da Rodada do analista (techspec "Monitoramento e Observabilidade"): o `relatorio.md`
gravado no fim de toda execução (concluída, pausada ou inválida) e a regeneração dele por `mercado rodada relatorio`.

`gravar_relatorio(diretorio, amb)` é o fim de `orquestrador.executar` e de `par.rodar_par` (quem chama tem a trava da
Rodada): um erro de leitura não muda o desfecho da Rodada, fica no `rodada.log`. `relatorio(id, amb)` regenera o
relatório dentro da trava (ex.: o da nomeada de um par depois de a anonimizada concluir em outro processo) e deixa os
erros escaparem para a CLI. Os dois passam por `_gerar`, que liga o `Ambiente` da Rodada a
`rodada.relatorio.gerar_relatorio`.

A exportação das Decisões ao revisor, a outra parte do fechamento de uma Rodada concluída, é
`rodada.decisoes.exportar_ao_revisor` (chamada pelo orquestrador antes de a Rodada constar concluída).
"""

from __future__ import annotations

from pathlib import Path

import polars as pl
from pydantic import ValidationError

from mercado.analista.chamar import RegistroInvalido
from mercado.rodada.ambiente import Ambiente
from mercado.rodada.modelos import (
    RodadaDivergente,
    anotar_log,
    diretorio_da_rodada,
    ler_config,
    trava_da_rodada,
)
from mercado.rodada.relatorio import gerar_relatorio

ERROS_RELATORIO: tuple[type[Exception], ...] = (
    RegistroInvalido, RodadaDivergente, ValidationError, OSError, pl.exceptions.PolarsError,
)  # fmt: skip
"""Os erros de leitura do relatório (registro, Rodada ou artefato do motor fora do formato, arquivo ausente)."""


def _gerar(diretorio: Path, amb: Ambiente, refazer_referencias: bool) -> Path:
    return gerar_relatorio(
        diretorio,
        runs=amb.runs,
        runs_backtest=amb.runs_backtest,
        cfg_dados=amb.dados(),
        refazer_referencias=refazer_referencias,
    )


def gravar_relatorio(diretorio: Path, amb: Ambiente, *, refazer_referencias: bool = False) -> Path | None:
    """Grava o `relatorio.md` da Rodada (quem chama tem a trava dela). Um erro de leitura (`ERROS_RELATORIO`) não muda
    o desfecho da Rodada: fica no `rodada.log` (regenere com `mercado rodada relatorio <id>`) e volta None."""
    try:
        return _gerar(diretorio, amb, refazer_referencias)
    except ERROS_RELATORIO as erro:
        anotar_log(diretorio, f"relatório não gerado ({type(erro).__name__}: {erro})")
        return None


def relatorio(rodada_id: str, amb: Ambiente, *, refazer_referencias: bool = False) -> Path:
    """Regenera o `relatorio.md` da Rodada `rodada_id` (dentro da trava dela). `RodadaInexistente`, `RodadaEmUso`,
    `RodadaDivergente` e os erros de leitura do relatório (`ERROS_RELATORIO`)."""
    diretorio = diretorio_da_rodada(amb.runs, rodada_id)
    ler_config(diretorio)  # antes da trava: uma Rodada inexistente recusa sem deixar `runs/.<id>.lock` para trás
    with trava_da_rodada(diretorio):
        return _gerar(diretorio, amb, refazer_referencias)
