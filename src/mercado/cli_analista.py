"""Grupo `analista` da linha de comando `mercado` (techspec `analista`), registrado em `mercado.cli`.

`snapshot` gera o Snapshot de uma Data de decisão em `--destino` (padrão `runs/snapshots/<D>/`) e passa o scanner de
vazamento; sai com 0 e imprime o caminho quando o Snapshot está limpo, 1 quando o scanner acha vazamento (o Snapshot
fica gravado para inspeção e as ocorrências vão para o stderr) ou em erro (orçamento de tamanho excedido, Conta ou
base ilegível), e 2 em uso inválido (base não apta sem `--permitir-nao-apta`, D que não é pregão, destino não vazio,
Conta fora de D).

`decidir` roda uma Decisão isolada do analista (`analista.isolada`) numa pasta nova (padrão
`runs/decisoes/<versão>/<D>-<n>/`): sai com 0 quando a Decisão é válida (imprime a pasta e as Ordens), 1 quando ela
termina em outro desfecho registrado (sem novas posições, pausa por limite de uso, violação da guarda, vazamento no
Snapshot) ou em erro, e 2 em uso inválido (Versão inexistente, alterada ou com Vault divergente, base não apta sem
`--permitir-nao-apta`, D que não é pregão, Conta fora de D ou com outras Regras, destino não vazio).

`versao nova` cria o rascunho `versoes/vNNN/` e imprime o id (2 em uso inválido); `versao congelar` confere o Vault e
faz o commit e a tag (0; 1 se o Vault tem problema crítico, alteração sem commit ou o git falha; 2 se a Versão não
existe, é inválida ou já está congelada); `versao listar` imprime uma linha por Versão (0; 1 se alguma é ilegível).

`rascunhar-prompt` copia o modelo do prompt da v001 (`analista.prompt.MODELO_V001`, a única fonte do texto) para
`config.RASCUNHO_V001_PADRAO` (ou `--destino`) para o usuário revisar e aprovar; sai com 0 e imprime o caminho, 2 se
o destino já existe (o rascunho pode ter sido editado: nunca é sobrescrito) e 1 em erro de gravação.

`conferir-prompt <arquivo>` roda `analista.prompt.conferir_prompt` (o contrato das seções e os invariantes do código)
sobre um prompt, tipicamente o rascunho editado antes de `versao nova`/`versao congelar`: sai com 0 e imprime "ok",
2 com a lista dos problemas (uma linha cada, no stderr) e 1 se o arquivo não pode ser lido.

Não importa nada de `mercado.cli` (que importa este módulo): os códigos de saída vêm de `qualidade.estado` e os
caminhos padrão de `mercado.config` e o formato das datas de `mercado.cli_comum`.
"""

from __future__ import annotations

from datetime import datetime
from pathlib import Path
from typing import Annotated

import duckdb
import typer

from mercado.analista.isolada import ContaIncompativel, ResultadoIsolada, decidir_isolada
from mercado.analista.prompt import MODELO_V001, conferir_prompt, ler_secoes
from mercado.analista.versao import (
    VaultComProblemas,
    VaultDivergente,
    VaultNaoCommitado,
    VersaoAlterada,
    VersaoInvalida,
    VersaoJaCongelada,
    congelar_versao,
    listar_versoes,
    nova_versao,
)
from mercado.analista.workspace import WorkspaceInvalido
from mercado.arquivos import gravar_atomico
from mercado.backtest.estado import EstadoInvalido
from mercado.backtest.painel import PregaoAusente, SemPregoes
from mercado.cli_comum import FORMATO_DATA
from mercado.config import (
    COPIAS_VAULT_PADRAO,
    RAIZ_PROJETO,
    RASCUNHO_V001_PADRAO,
    RUNS_PADRAO,
    SNAPSHOTS_PADRAO,
    VAULT_PADRAO,
    VERSOES_PADRAO,
)
from mercado.llm.claude import Esforco
from mercado.pit.base_em import BaseNaoApta
from mercado.qualidade.estado import SAIDA_ERRO, SAIDA_NAO_APTA
from mercado.regras.calendario import CalendarioIndisponivel, DataNaoEPregao
from mercado.snapshot.anonimizar import AtivoSemCodigo
from mercado.snapshot.conta import PrecoAusente
from mercado.snapshot.formato import tokens_aprox
from mercado.snapshot.gerar import OrcamentoExcedido
from mercado.snapshot.isolado import ContaForaDeD, snapshot_isolado
from mercado.snapshot.modo import SementeSemAnonimizado, semente_do_pedido
from mercado.tabelas.schemas import SchemaInvalido
from mercado.vault.guarda import ErroGit
from mercado.vault.materializar import CacheInvalido, VazamentoNaCopia
from mercado.vault.nota import NomeDuplicado

analista = typer.Typer(help="Agente analista: Snapshot, Decisão e Versões (simulação).", no_args_is_help=True)
versao_cli = typer.Typer(help="Versões do analista (versoes/vNNN/).", no_args_is_help=True)
analista.add_typer(versao_cli, name="versao")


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
    anonimizado: Annotated[
        bool,
        typer.Option(help="Modo anonimizado (códigos, datas relativas, preços base 100; mapa ao lado do destino)."),
    ] = False,
    semente: Annotated[
        int | None, typer.Option(help="Semente dos códigos do anonimizado (padrão: sorteada e impressa).")
    ] = None,
) -> None:
    """Gera o Snapshot de D (resumo, detalhes e manifesto) e passa o scanner de vazamento.

    Saída 0 = Snapshot limpo (imprime o caminho), 1 = vazamento encontrado ou erro (inclusive Vault inexistente ou
    ilegível: sem `--sem-vault`, o scanner nunca roda sem as notas ocultas), 2 = uso inválido (base não apta, D que
    não é pregão, destino não vazio, Conta fora de D, ativo sem código no anonimizado, `--semente` sem
    `--anonimizado`).
    """
    d = em.date()
    try:
        semente = semente_do_pedido(anonimizado, semente)
    except SementeSemAnonimizado as erro:
        typer.echo("erro: --semente só vale com --anonimizado", err=True)
        raise typer.Exit(code=SAIDA_NAO_APTA) from erro
    alvo = destino if destino is not None else SNAPSHOTS_PADRAO / d.isoformat()
    if not sem_vault and not raiz.is_dir():
        typer.echo(f"erro: Vault {raiz} não é uma pasta (use --sem-vault para rodar sem as notas ocultas)", err=True)
        raise typer.Exit(code=SAIDA_ERRO)
    try:
        resultado = snapshot_isolado(
            d,
            alvo,
            conta=conta,
            vault=None if sem_vault else raiz,
            permitir_nao_apta=permitir_nao_apta,
            semente=semente,
        )
    except BaseNaoApta as erro:
        typer.echo(f"{erro} (use --permitir-nao-apta para explorar mesmo assim)", err=True)
        raise typer.Exit(code=SAIDA_NAO_APTA) from erro
    except (DataNaoEPregao, FileExistsError, ContaForaDeD, AtivoSemCodigo) as erro:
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
    if resultado.mapa is not None:
        typer.echo(f"anonimizado (semente {semente}); mapa de D em {resultado.mapa} (fora do Snapshot)")


# --- Prompt da v001 ---------------------------------------------------------------------------------------------

_RASCUNHO_V001_NO_PROJETO = RASCUNHO_V001_PADRAO.relative_to(RAIZ_PROJETO)
"""Para o `--help` (calculado na importação: a anotação do Typer é avaliada depois, e os testes trocam
`RAIZ_PROJETO`)."""


@analista.command("rascunhar-prompt")
def analista_rascunhar_prompt(
    destino: Annotated[
        Path | None,
        typer.Option(help=f"Arquivo do rascunho (não pode existir); padrão {_RASCUNHO_V001_NO_PROJETO}."),
    ] = None,
) -> None:
    """Copia o modelo do prompt de sistema da v001 (seções marcadas `<!-- secao: <id> -->`) para revisão.

    Depois de aprovado: `mercado analista versao nova --prompt <arquivo>` e `mercado analista versao congelar v001`.
    Saída 0 = rascunho gravado, 1 = erro de gravação, 2 = destino já existe.
    """
    alvo = destino if destino is not None else RASCUNHO_V001_PADRAO
    if alvo.exists():
        typer.echo(f"erro: {alvo} já existe (o rascunho pode ter sido editado; apague-o ou use --destino)", err=True)
        raise typer.Exit(code=SAIDA_NAO_APTA)
    texto = MODELO_V001.read_text(encoding="utf-8")
    try:
        gravar_atomico(alvo, texto)
    except OSError as erro:
        typer.echo(f"erro: {erro}", err=True)
        raise typer.Exit(code=SAIDA_ERRO) from erro
    secoes = len(ler_secoes(texto).secoes)
    typer.echo(f"{alvo} ({secoes} seções, ~{tokens_aprox(texto)} tokens): revise e aprove antes de congelar a v001")


@analista.command("conferir-prompt")
def analista_conferir_prompt(
    arquivo: Annotated[Path, typer.Argument(help="O prompt a conferir (ex.: o rascunho editado).")],
) -> None:
    """Confere o contrato das seções e os invariantes do código no prompt (antes de `versao nova`/`congelar`).

    Não confere a redação da v001 (frases fixas), que o revisor pode reescrever.
    Saída 0 = ok, 1 = arquivo ilegível, 2 = problemas (um por linha).
    """
    try:
        texto = arquivo.read_text(encoding="utf-8")
    except (OSError, UnicodeDecodeError) as erro:
        typer.echo(f"erro: {erro}", err=True)
        raise typer.Exit(code=SAIDA_ERRO) from erro
    if problemas := conferir_prompt(texto):
        for problema in problemas:
            typer.echo(f"problema: {problema}", err=True)
        raise typer.Exit(code=SAIDA_NAO_APTA)
    typer.echo(f"{arquivo}: ok (~{tokens_aprox(texto)} tokens)")


# --- Versões ---------------------------------------------------------------------------------------------------


@versao_cli.command("nova")
def versao_nova(
    de: Annotated[str | None, typer.Option(help="Versão de origem (prompt, modelo, esforço e risco).")] = None,
    prompt: Annotated[Path | None, typer.Option(help="Arquivo do prompt de sistema (obrigatório sem --de).")] = None,
    modelo: Annotated[str | None, typer.Option(help="Alias do --model do Claude Code (padrão: o da origem).")] = None,
    esforco: Annotated[Esforco | None, typer.Option(help="--effort do Claude Code (padrão: o da origem).")] = None,
    risco: Annotated[
        Path | None, typer.Option(help="Configuração do backtest (Regras de risco); padrão: a da origem.")
    ] = None,
    raiz: Annotated[Path, typer.Option("--versoes", help="Pasta das Versões.")] = VERSOES_PADRAO,
) -> None:
    """Cria o rascunho da próxima Versão (versoes/vNNN/) e imprime o id e a pasta."""
    try:
        v = nova_versao(raiz, de=de, prompt=prompt, modelo=modelo, esforco=esforco, risco=risco)
    except VersaoInvalida as erro:
        typer.echo(f"erro: {erro}", err=True)
        raise typer.Exit(code=SAIDA_NAO_APTA) from erro
    typer.echo(f"{v.id} {v.pasta} (rascunho: modelo {v.dados.modelo}, esforço {v.dados.esforco})")


@versao_cli.command("congelar")
def versao_congelar(
    versao_id: Annotated[str, typer.Argument(metavar="VNNN", help="A Versão a congelar.")],
    raiz: Annotated[Path, typer.Option("--versoes", help="Pasta das Versões.")] = VERSOES_PADRAO,
    vault: Annotated[Path, typer.Option(help="O Vault (dentro do repositório git).")] = VAULT_PADRAO,
) -> None:
    """Confere o Vault (integridade sem problema crítico, sem alteração sem commit), fixa o vault_commit e faz o
    commit e a tag analista-vNNN."""
    try:
        v = congelar_versao(versao_id, raiz, vault=vault)
    except (VersaoInvalida, VersaoJaCongelada) as erro:
        typer.echo(f"erro: {erro}", err=True)
        raise typer.Exit(code=SAIDA_NAO_APTA) from erro
    except (VaultComProblemas, VaultNaoCommitado, ErroGit, OSError) as erro:
        typer.echo(f"erro: {erro}", err=True)
        raise typer.Exit(code=SAIDA_ERRO) from erro
    typer.echo(f"{v.id} congelada: vault_commit {v.dados.vault_commit}, tag {v.tag}")


@versao_cli.command("listar")
def versao_listar(raiz: Annotated[Path, typer.Option("--versoes", help="Pasta das Versões.")] = VERSOES_PADRAO) -> None:
    """Uma linha por Versão: id, situação, modelo, esforço e vault_commit."""
    itens = listar_versoes(raiz)
    if not itens:
        typer.echo(f"nenhuma Versão em {raiz}")
    for item in itens:
        if item.versao is None:
            typer.echo(f"{item.id}  ILEGÍVEL: {item.erro}")
            continue
        v = item.versao
        situacao = f"congelada ({(v.dados.vault_commit or '')[:12]})" if v.congelada else "rascunho"
        typer.echo(f"{v.id}  {situacao}  modelo={v.dados.modelo} esforço={v.dados.esforco}")
    if any(i.versao is None for i in itens):
        raise typer.Exit(code=SAIDA_ERRO)


# --- Decisão isolada -------------------------------------------------------------------------------------------


def _informar_decisao(saida: ResultadoIsolada) -> None:
    for aviso in saida.avisos:
        typer.echo(f"aviso: {aviso}", err=True)
    if saida.resultado is None:
        typer.echo(f"VAZAMENTO no Snapshot ({len(saida.ocorrencias)} ocorrências; analista não chamado):", err=True)
        for o in saida.ocorrencias[:50]:
            typer.echo(f"  {o.arquivo}:{o.linha}: {o.regra}: {o.trecho}", err=True)
        typer.echo(str(saida.destino))
        raise typer.Exit(code=SAIDA_ERRO)
    r = saida.resultado
    uso = r.uso()
    typer.echo(
        f"{saida.destino}: {r.status} ({r.motivo}); {len(r.ordens)} Ordens; {uso.tentativas} tentativa(s), "
        f"{uso.duracao_s:.0f} s, US$ {uso.custo_usd:.4f}"
    )
    if r.status != "valida":
        raise typer.Exit(code=SAIDA_ERRO)


@analista.command("decidir")
def analista_decidir(
    versao_id: Annotated[str, typer.Option("--versao", help="A Versão do analista (vNNN).")],
    em: Annotated[datetime, typer.Option(formats=FORMATO_DATA, help="Data de decisão D (AAAA-MM-DD), um pregão.")],
    rodada: Annotated[
        str | None, typer.Option(help="Rodada (runs/<id>/) cuja Conta, no fechamento de D, o analista revisa.")
    ] = None,
    conta: Annotated[
        Path | None, typer.Option(help="Conta persistida (Paper trading) no fechamento de D; padrão: Conta nova.")
    ] = None,
    destino: Annotated[
        Path | None, typer.Option(help="Pasta da Decisão (inexistente ou vazia); padrão runs/decisoes/<v>/<D>-<n>/.")
    ] = None,
    raiz: Annotated[Path, typer.Option("--versoes", help="Pasta das Versões.")] = VERSOES_PADRAO,
    vault: Annotated[Path, typer.Option(help="O Vault (materializado em D).")] = VAULT_PADRAO,
    copias_vault: Annotated[
        Path, typer.Option(help="Cache das cópias do Vault (no mesmo sistema de arquivos do destino: hardlinks).")
    ] = COPIAS_VAULT_PADRAO,
    permitir_nao_apta: Annotated[
        bool, typer.Option(help="Decide mesmo com a base não apta (só exploração; o aviso vai para o stderr).")
    ] = False,
) -> None:
    """Uma Decisão isolada do analista em D (Snapshot, Vault em D, chamada, validação e registro), para depuração.

    Saída 0 = Decisão válida, 1 = outro desfecho registrado (sem novas posições, pausa, violação, vazamento) ou erro,
    2 = uso inválido.
    """
    d = em.date()
    if rodada is not None and conta is not None:
        typer.echo("erro: use --rodada ou --conta, não os dois", err=True)
        raise typer.Exit(code=SAIDA_NAO_APTA)
    if rodada is not None:
        conta = RUNS_PADRAO / rodada / "conta"
        if not conta.resolve().is_relative_to(RUNS_PADRAO.resolve()) or Path(rodada).is_absolute():
            typer.echo(f"erro: id de Rodada inválido: {rodada!r} (precisa ser uma pasta de {RUNS_PADRAO})", err=True)
            raise typer.Exit(code=SAIDA_NAO_APTA)
        if not conta.is_dir():
            typer.echo(f"erro: a Rodada {rodada} não tem Conta em {conta}", err=True)
            raise typer.Exit(code=SAIDA_NAO_APTA)
    if not vault.is_dir():
        typer.echo(f"erro: Vault {vault} não é uma pasta", err=True)
        raise typer.Exit(code=SAIDA_ERRO)
    try:
        saida = decidir_isolada(
            versao_id,
            d,
            versoes=raiz,
            vault=vault,
            destino=destino,
            copias=copias_vault,
            conta=conta,
            permitir_nao_apta=permitir_nao_apta,
            repo=RAIZ_PROJETO,
        )
    except BaseNaoApta as erro:
        typer.echo(f"{erro} (use --permitir-nao-apta para explorar mesmo assim)", err=True)
        raise typer.Exit(code=SAIDA_NAO_APTA) from erro
    except (
        VersaoInvalida, VersaoAlterada, VaultDivergente, DataNaoEPregao, FileExistsError, ContaForaDeD,
        ContaIncompativel, CalendarioIndisponivel, PregaoAusente, SemPregoes,
    ) as erro:  # fmt: skip
        typer.echo(f"erro: {erro}", err=True)
        raise typer.Exit(code=SAIDA_NAO_APTA) from erro
    except (
        OrcamentoExcedido, PrecoAusente, EstadoInvalido, OSError, NomeDuplicado, duckdb.Error, SchemaInvalido,
        VazamentoNaCopia, CacheInvalido, WorkspaceInvalido, ErroGit,
    ) as erro:  # fmt: skip
        typer.echo(f"erro: {erro}", err=True)
        raise typer.Exit(code=SAIDA_ERRO) from erro
    _informar_decisao(saida)
