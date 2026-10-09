"""Linha de comando `mercado`. Nesta fase o grupo `dados` só tem a casca dos subcomandos.

Códigos de saída (techspec): 0 = base apta, 2 = base não apta (ou uso inválido), 1 = erro.
"""

from __future__ import annotations

import logging
from datetime import UTC, datetime
from typing import Annotated

import typer

from mercado.carga import log_da_carga, novo_carga_id
from mercado.config import carregar_config

log = logging.getLogger(__name__)

app = typer.Typer(
    help="mercado: dados ponto-no-tempo da B3, backtest e agentes (uso pessoal e educacional).",
    no_args_is_help=True,
    add_completion=False,
)
dados = typer.Typer(help="Camada de dados ponto-no-tempo da B3.", no_args_is_help=True)
app.add_typer(dados, name="dados")

_FORMATO_DATA = ["%Y-%m-%d"]


def _mensagem_nao_implementado(comando: str, tarefa: str) -> str:
    return f"mercado dados {comando}: ainda não implementado ({tarefa} do PRD dados-b3)"


def _nao_implementado(comando: str, tarefa: str) -> typer.Exit:
    typer.echo(_mensagem_nao_implementado(comando, tarefa), err=True)
    return typer.Exit(code=1)


def _carga_nao_implementada(comando: str, tarefa: str, **parametros: object) -> typer.Exit:
    """Abre o log da carga (`data/logs/<carga_id>.log`), registra o início e encerra com erro."""
    cfg = carregar_config()
    carga_id = novo_carga_id(datetime.now(UTC))
    with log_da_carga(cfg, carga_id) as caminho:
        typer.echo(f"carga {carga_id} (log em {caminho})", err=True)
        log.info("início de '%s' (carga %s) parâmetros=%s", comando, carga_id, parametros)
        log.error(_mensagem_nao_implementado(comando, tarefa))
    return _nao_implementado(comando, tarefa)


@dados.command()
def carregar(
    desde: Annotated[
        datetime, typer.Option(formats=_FORMATO_DATA, help="Primeiro pregão da carga (AAAA-MM-DD).")
    ] = datetime(2010, 1, 1),
    fontes: Annotated[list[str] | None, typer.Option(help="Carrega só estas fontes (repita a opção).")] = None,
) -> None:
    """Carga histórica completa e retomável de todas as fontes."""
    raise _carga_nao_implementada("carregar", "Tarefa 9.0", desde=desde.date().isoformat(), fontes=fontes)


@dados.command()
def atualizar() -> None:
    """Atualização incremental até o último pregão publicado (idempotente)."""
    raise _carga_nao_implementada("atualizar", "Tarefa 9.0")


@dados.command()
def qualidade() -> None:
    """Reexecuta os checks de qualidade e gera o relatório."""
    raise _nao_implementado("qualidade", "Tarefa 8.0")


@dados.command()
def consultar(
    sql: Annotated[str, typer.Argument(help="Consulta SQL sobre as views ponto-no-tempo.")],
    em: Annotated[datetime, typer.Option(formats=_FORMATO_DATA, help="Data de decisão D (AAAA-MM-DD).")],
) -> None:
    """Roda SQL sobre a base como era conhecida no fechamento de D (atalho para BaseEm(D).sql)."""
    raise _nao_implementado("consultar", "Tarefa 3.0")
