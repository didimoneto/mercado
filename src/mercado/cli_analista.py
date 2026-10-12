"""Grupo `analista` da linha de comando `mercado` (techspec `analista`), registrado em `mercado.cli`.

`snapshot` gera o Snapshot de uma Data de decisão em `--destino` (padrão `runs/snapshots/<D>/`) e passa o scanner de
vazamento; sai com 0 e imprime o caminho quando o Snapshot está limpo, 1 quando o scanner acha vazamento (o Snapshot
fica gravado para inspeção e as ocorrências vão para o stderr) ou em erro (orçamento de tamanho excedido, Conta ou
base ilegível), e 2 em uso inválido (base não apta sem `--permitir-nao-apta`, D que não é pregão, destino não vazio,
Conta fora de D).

Não importa nada de `mercado.cli` (que importa este módulo): os códigos de saída vêm de `qualidade.estado` e os
caminhos padrão de `mercado.config` e o formato das datas de `mercado.cli_comum`.
"""

from __future__ import annotations

from datetime import datetime
from pathlib import Path
from typing import Annotated

import duckdb
import typer

from mercado.backtest.estado import EstadoInvalido
from mercado.cli_comum import FORMATO_DATA
from mercado.config import SNAPSHOTS_PADRAO, VAULT_PADRAO
from mercado.pit.base_em import BaseNaoApta
from mercado.qualidade.estado import SAIDA_ERRO, SAIDA_NAO_APTA
from mercado.regras.calendario import DataNaoEPregao
from mercado.snapshot.conta import PrecoAusente
from mercado.snapshot.gerar import OrcamentoExcedido
from mercado.snapshot.isolado import ContaForaDeD, snapshot_isolado
from mercado.tabelas.schemas import SchemaInvalido
from mercado.vault.nota import NomeDuplicado

analista = typer.Typer(help="Agente analista: Snapshot, Decisão e Versões (simulação).", no_args_is_help=True)


@analista.command("snapshot")
def analista_snapshot(
    em: Annotated[datetime, typer.Option(formats=FORMATO_DATA, help="Data de decisão D (AAAA-MM-DD), um pregão.")],
    destino: Annotated[
        Path | None, typer.Option(help="Pasta do Snapshot (inexistente ou vazia); padrão runs/snapshots/<D>/.")
    ] = None,
    conta: Annotated[
        Path | None,
        typer.Option(help="Conta persistida (Paper trading) no fechamento de D; padrão: a Conta nova do backtest."),
    ] = None,
    raiz: Annotated[
        Path, typer.Option("--vault", help="Vault cujas notas ocultas em D o scanner procura (precisa existir).")
    ] = VAULT_PADRAO,
    sem_vault: Annotated[
        bool,
        typer.Option("--sem-vault", help="Roda o scanner sem as notas ocultas do Vault (só datas e canários)."),
    ] = False,
    permitir_nao_apta: Annotated[
        bool, typer.Option(help="Gera mesmo com a base não apta (só exploração; o aviso vai para o stderr).")
    ] = False,
) -> None:
    """Gera o Snapshot de D (resumo, detalhes e manifesto) e passa o scanner de vazamento.

    Saída 0 = Snapshot limpo (imprime o caminho), 1 = vazamento encontrado ou erro (inclusive Vault inexistente ou
    ilegível: sem `--sem-vault`, o scanner nunca roda sem as notas ocultas), 2 = uso inválido (base não apta, D que
    não é pregão, destino não vazio, Conta fora de D).
    """
    d = em.date()
    alvo = destino if destino is not None else SNAPSHOTS_PADRAO / d.isoformat()
    if not sem_vault and not raiz.is_dir():
        typer.echo(f"erro: Vault {raiz} não é uma pasta (use --sem-vault para rodar sem as notas ocultas)", err=True)
        raise typer.Exit(code=SAIDA_ERRO)
    try:
        resultado = snapshot_isolado(
            d, alvo, conta=conta, vault=None if sem_vault else raiz, permitir_nao_apta=permitir_nao_apta
        )
    except BaseNaoApta as erro:
        typer.echo(f"{erro} (use --permitir-nao-apta para explorar mesmo assim)", err=True)
        raise typer.Exit(code=SAIDA_NAO_APTA) from erro
    except (DataNaoEPregao, FileExistsError, ContaForaDeD) as erro:
        typer.echo(f"erro: {erro}", err=True)
        raise typer.Exit(code=SAIDA_NAO_APTA) from erro
    except (
        OrcamentoExcedido, PrecoAusente, EstadoInvalido, OSError, NomeDuplicado, duckdb.Error, SchemaInvalido
    ) as erro:  # fmt: skip
        typer.echo(f"erro: {erro}", err=True)
        raise typer.Exit(code=SAIDA_ERRO) from erro
    for aviso in resultado.avisos:
        typer.echo(f"aviso: {aviso}", err=True)
    if resultado.ocorrencias:
        typer.echo(f"VAZAMENTO no Snapshot de {d.isoformat()} ({len(resultado.ocorrencias)} ocorrências):", err=True)
        for o in resultado.ocorrencias[:50]:
            typer.echo(f"  {o.arquivo}:{o.linha}: {o.regra}: {o.trecho}", err=True)
        raise typer.Exit(code=SAIDA_ERRO)
    tokens = resultado.manifesto.arquivos["resumo.md"].tokens_aprox
    scanner = "scanner limpo" if resultado.notas_conferidas else "scanner sem notas ocultas"
    typer.echo(f"{resultado.destino} (resumo ~{tokens} tokens, {len(resultado.manifesto.ativos)} ativos; {scanner})")
