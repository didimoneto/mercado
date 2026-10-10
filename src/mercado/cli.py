"""Linha de comando `mercado`. No grupo `dados`, `consultar` funciona; os demais ainda são cascas.

Códigos de saída do grupo `dados` (techspec `dados-b3`): 0 = base apta, 2 = base não apta (ou uso
inválido), 1 = erro. `consultar --permitir-nao-apta` sai com 0 mesmo numa base não apta (só para
exploração).

Grupo `vault` (techspec `memoria-vault`): `integridade` sai com 0 sem problemas, 1 com problemas (ou se o
Vault não pode ser lido) e 2 em uso inválido; `materializar` sai com 0 e imprime o caminho da cópia, 1 se a
cópia não pôde ser gerada e 2 em uso inválido (inclusive D que não é pregão).
"""

from __future__ import annotations

import logging
import sys
from datetime import UTC, datetime
from pathlib import Path
from typing import Annotated

import duckdb
import polars as pl
import typer

from mercado.carga import log_da_carga, novo_carga_id
from mercado.config import COPIAS_VAULT_PADRAO, VAULT_PADRAO, carregar_config
from mercado.pit.base_em import BaseEm, BaseNaoApta
from mercado.problemas import formatar_markdown, formatar_texto, tem_critico
from mercado.regras.calendario import CalendarioIndisponivel, calendario_da_base
from mercado.tabelas.schemas import SchemaInvalido
from mercado.vault.integridade import PermitidosInvalido, checar_vault
from mercado.vault.materializar import CacheInvalido, DataNaoEPregao, VazamentoNaCopia, materializar
from mercado.vault.nota import NomeDuplicado

log = logging.getLogger(__name__)

app = typer.Typer(
    help="mercado: dados ponto-no-tempo da B3, backtest e agentes (uso pessoal e educacional).",
    no_args_is_help=True,
    add_completion=False,
)
dados = typer.Typer(help="Camada de dados ponto-no-tempo da B3.", no_args_is_help=True)
app.add_typer(dados, name="dados")
vault = typer.Typer(help="Vault de conhecimento (knowledge/).", no_args_is_help=True)
app.add_typer(vault, name="vault")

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
    permitir_nao_apta: Annotated[
        bool,
        typer.Option(
            help=(
                "Consulta mesmo uma base não apta ou sem estado (só para exploração; a saída é 0 "
                "mesmo com a base não apta, e o aviso vai só para o stderr)."
            )
        ),
    ] = False,
    csv: Annotated[bool, typer.Option(help="Escreve o resultado inteiro em CSV no stdout.")] = False,
    linhas: Annotated[int, typer.Option(min=1, help="Linhas mostradas na tabela (sem --csv).")] = 50,
) -> None:
    """Roda SQL sobre a base como era conhecida no fechamento de D (atalho para BaseEm(D).sql).

    Saída 0 = ok, 2 = base não apta (sem --permitir-nao-apta), 1 = erro na consulta ou na base. Com
    --permitir-nao-apta a saída é 0 mesmo numa base não apta (a opção é só para exploração; o aviso
    vai para o stderr), então um script não deve usar a opção para testar se a base está apta.
    """
    try:
        with BaseEm(em.date(), cfg=carregar_config(), permitir_nao_apta=permitir_nao_apta) as base:
            if base.motivo_nao_apta is not None:
                typer.echo(f"aviso: {base.motivo_nao_apta}; resultado só para exploração", err=True)
            resultado = base.sql(sql)
    except BaseNaoApta as erro:
        typer.echo(f"{erro} (use --permitir-nao-apta para explorar mesmo assim)", err=True)
        raise typer.Exit(code=2) from erro
    except (duckdb.Error, SchemaInvalido) as erro:
        typer.echo(f"erro: {erro}", err=True)
        raise typer.Exit(code=1) from erro
    if csv:
        resultado.write_csv(sys.stdout)
        return
    with pl.Config(tbl_rows=linhas, tbl_cols=-1, fmt_str_lengths=80, tbl_width_chars=200):
        typer.echo(str(resultado))


@vault.command()
def integridade(
    incluir_staging: Annotated[
        bool, typer.Option(help="Inclui as notas dos Lotes de curadoria em revisão (knowledge/_lotes/).")
    ] = False,
    raiz: Annotated[Path, typer.Option("--vault", help="Raiz do Vault.")] = VAULT_PADRAO,
    relatorio: Annotated[Path | None, typer.Option(help="Também grava o relatório em markdown neste arquivo.")] = None,
) -> None:
    """Verifica a integridade do Vault (estrutura e regras temporais) e imprime cada problema com o trecho.

    Saída 0 = sem problemas, 1 = com problemas (ou Vault ilegível, ou relatório que não pôde ser gravado).
    """
    try:
        problemas = checar_vault(raiz, incluir_staging=incluir_staging)
        typer.echo(formatar_texto(problemas), nl=False)
        if relatorio is not None:
            relatorio.parent.mkdir(parents=True, exist_ok=True)
            relatorio.write_text(formatar_markdown(problemas, titulo="Integridade do Vault"), encoding="utf-8")
    except (OSError, PermitidosInvalido) as erro:
        typer.echo(f"erro: {erro}", err=True)
        raise typer.Exit(code=1) from erro
    if tem_critico(problemas):
        raise typer.Exit(code=1)


@vault.command("materializar")
def vault_materializar(
    em: Annotated[datetime, typer.Option(formats=_FORMATO_DATA, help="Data de decisão D (AAAA-MM-DD), um pregão.")],
    destino: Annotated[
        Path, typer.Option(help="Pasta das cópias; a cópia fica em <destino>/<hash do conteúdo>/.")
    ] = COPIAS_VAULT_PADRAO,
    raiz: Annotated[Path, typer.Option("--vault", help="Raiz do Vault.")] = VAULT_PADRAO,
) -> None:
    """Gera (ou reaproveita) a cópia filtrada do Vault como visto em D e imprime o caminho dela.

    A cópia tem só as notas aprovadas e visíveis em D, sem links nem menções a notas ocultas, sem os campos de
    curadoria e com `.origem.json`. Lições ficam ocultas (política padrão até o PRD `revisor`). D precisa ser
    pregão, conferido com os pregões da base; sem pregões na base, um aviso diz que D não foi conferida. Saída
    0 = ok, 1 = cópia não gerada (Vault ilegível, nome duplicado, menção a nota oculta fora de link, cache
    corrompido ou D fora do calendário), 2 = uso inválido (inclusive D que não é pregão).
    """
    try:
        calendario = calendario_da_base(carregar_config().parquet_dir)
        if calendario is None:
            typer.echo("aviso: a base não tem pregões; não foi conferido que D é pregão", err=True)
        copia = materializar(raiz, em.date(), destino=destino, calendario=calendario)
    except DataNaoEPregao as erro:
        typer.echo(f"erro: {erro}", err=True)
        raise typer.Exit(code=2) from erro
    except (OSError, ValueError, NomeDuplicado, VazamentoNaCopia, CacheInvalido, CalendarioIndisponivel) as erro:
        typer.echo(f"erro: {erro}", err=True)
        raise typer.Exit(code=1) from erro
    typer.echo(str(copia))
