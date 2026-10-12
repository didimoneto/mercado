"""Grupo `rodada` da linha de comando `mercado` (techspec `analista`, "Interfaces de Linha de Comando"), registrado em
`mercado.cli`.

`rodar --versao vNNN --split S --tipo amostrada|completa [--anonimizado]` cria e roda uma Rodada do analista
(`mercado.rodada`): uma linha de progresso por Decisão (Decisões feitas/total, uso acumulado, tempo médio e estimado)
e, no fim, o resumo (Métrica-alvo, pasta dos artefatos). `--tipo completa` sem `--anonimizado` agenda o par
(`rodada.par.rodar_par`): a nomeada e, depois dela, a anonimizada com as mesmas Datas, e no fim o indicador de
contaminação (Δ da Métrica-alvo e da taxa de acerto das Teses). `retomar <id>` continua uma Rodada pausada ou
interrompida (inclusive a anonimizada agendada de um par); `status [<id>]` mostra o progresso de uma Rodada (ou uma
linha por Rodada; "ilegível" para uma sem `estado.json` legível).

Saídas: 0 = Rodada concluída (ou `status` lido); 1 = Rodada pausada (limite de uso ou Vault alterado no meio: retome
depois) ou inválida (vazamento, violação da guarda, retomada divergente), ou erro; 2 = recusada (Versão
rascunho/alterada, Vault divergente ou com problema crítico, base não apta, Teste sem `--incluir-teste`, Split
desconhecido, `--semente` sem `--anonimizado` numa Rodada avulsa, Rodada inexistente, já inválida ou em execução por
outro processo). No par (`--tipo completa` sem `--anonimizado`), `--semente` é aceita e vale para a anonimizada.

Não importa nada de `mercado.cli` (que importa este módulo).
"""

from __future__ import annotations

from collections.abc import Callable
from pathlib import Path
from typing import Annotated

import duckdb
import typer

from mercado.analista.chamar import RegistroInvalido
from mercado.analista.regras import RegrasDivergentes
from mercado.analista.workspace import WorkspaceInvalido
from mercado.backtest.estado import EstadoInvalido
from mercado.backtest.painel import PregaoAusente, SemPregoes
from mercado.backtest.relatorio.pagina import AVISO as AVISO_SIMULACAO
from mercado.backtest.splits import NOMES_SPLIT
from mercado.config import COPIAS_VAULT_PADRAO, RAIZ_PROJETO, RUNS_PADRAO, VAULT_PADRAO, VERSOES_PADRAO
from mercado.qualidade.estado import SAIDA_ERRO, SAIDA_NAO_APTA
from mercado.rodada import modelos as m
from mercado.rodada import orquestrador as o
from mercado.rodada.datas import TipoRodada
from mercado.rodada.par import DesfechoPar, rodar_par
from mercado.snapshot.conta import PrecoAusente
from mercado.snapshot.gerar import OrcamentoExcedido
from mercado.tabelas.schemas import SchemaInvalido
from mercado.vault.guarda import ErroGit
from mercado.vault.materializar import CacheInvalido
from mercado.vault.nota import NomeDuplicado

rodada = typer.Typer(help="Rodadas do analista sobre um Split (simulação).", no_args_is_help=True)

_RECUSAS = o.RECUSAS
_ERROS = (
    m.RodadaDivergente, RegistroInvalido, SemPregoes, PregaoAusente, OrcamentoExcedido, WorkspaceInvalido,
    CacheInvalido, ErroGit, RegrasDivergentes, PrecoAusente, EstadoInvalido, NomeDuplicado, SchemaInvalido,
    duckdb.Error, OSError,
)  # fmt: skip

_OPCAO_RUNS = typer.Option(help="Pasta das Rodadas (runs/<id>/).")
_OPCAO_VERSOES = typer.Option("--versoes", help="Pasta das Versões.")
_OPCAO_VAULT = typer.Option(help="O Vault (materializado em cada Data de decisão).")
_OPCAO_COPIAS = typer.Option(help="Cache das cópias do Vault (no mesmo sistema de arquivos de --runs: hardlinks).")


def _minutos(segundos: float | None) -> str:
    return "n/d" if segundos is None else f"{segundos / 60:.1f} min"


def _progresso(aviso: o.AvisoDecisao) -> None:
    e = aviso.estado
    medio = "n/d" if e.tempo_medio_s is None else f"{e.tempo_medio_s:.1f} s"
    typer.echo(
        f"[{e.decisoes.feitas}/{e.decisoes.total}] {aviso.d}: {aviso.status} ({aviso.ordens} Ordens) | "
        f"uso: {e.uso.tentativas} chamadas, {_minutos(e.uso.duracao_s)}, US$ {e.uso.custo_usd:.4f} | "
        f"médio {medio}/Decisão, estimado {_minutos(e.estimado_s)}"
    )


def _ambiente(runs: Path, versoes: Path, vault: Path, copias: Path) -> o.Ambiente:
    return o.Ambiente(runs=runs, versoes=versoes, vault=vault, copias=copias, repo=RAIZ_PROJETO)


def _contaminacao(desfecho: o.DesfechoRodada) -> None:
    c = desfecho.contaminacao
    if c is not None:
        typer.echo(f"contaminação do par {c.nomeada.rodada} × {c.anonimizada.rodada}: {c.resumo()}")


def _contagem(e: m.EstadoRodada) -> str:
    c = e.decisoes
    return (
        f"{c.feitas}/{c.total} Decisões ({c.valida} válidas, {c.sem_novas_posicoes} sem novas posições, "
        f"{c.pausas} pausas); uso US$ {e.uso.custo_usd:.4f} em {e.uso.tentativas} chamadas"
    )


def _resumo(desfecho: o.DesfechoRodada) -> None:
    """As linhas de uma Rodada: concluída (contagem, Sharpe sobre o CDI, pasta dos artefatos), pausada ou inválida.
    Não imprime o aviso de simulação nem a contaminação (ficam com quem chama) e não decide a saída (`_informar`)."""
    e, rodada_id = desfecho.estado, desfecho.config.id
    if e.status == "concluida":
        sharpe = "—" if e.metrica_alvo is None else f"{e.metrica_alvo:.2f}"
        violacao = " (VIOLA o limite de drawdown)" if e.violacao_drawdown else ""
        typer.echo(f"Rodada {rodada_id} concluída: {_contagem(e)}")
        typer.echo(f"Sharpe sobre o CDI: {sharpe}{violacao}")
        typer.echo(f"artefatos: {desfecho.diretorio / (e.backtest or m.PASTA_BACKTEST)}")
    elif e.status == "pausada":
        typer.echo(f"Rodada {rodada_id} pausada ({e.causa}): {e.motivo}", err=True)
        typer.echo(f"{_contagem(e)}; retome com `mercado rodada retomar {rodada_id}`")
    else:
        typer.echo(f"Rodada {rodada_id} INVÁLIDA ({e.causa}): {e.motivo}", err=True)
        typer.echo(_contagem(e))


def _informar(*desfechos: o.DesfechoRodada) -> None:
    """O resumo de cada Rodada (o aviso de simulação antes, se alguma concluiu), a contaminação da última e a saída:
    0 se todas concluíram, senão 1."""
    if any(d.estado.status == "concluida" for d in desfechos):
        typer.echo(AVISO_SIMULACAO)
    for desfecho in desfechos:
        _resumo(desfecho)
    _contaminacao(desfechos[-1])
    if any(d.estado.status != "concluida" for d in desfechos):
        raise typer.Exit(code=SAIDA_ERRO)


def _informar_par(par: DesfechoPar) -> None:
    typer.echo(f"par completo: {par.nomeada.config.id} (nomeada) e {par.anonimizada.config.id} (anonimizada)")
    if par.nomeada.estado.status != "concluida":
        typer.echo(f"a anonimizada {par.anonimizada.config.id} fica agendada até a nomeada concluir", err=True)
        _informar(par.nomeada)
        return
    if par.recusa is not None:
        typer.echo(f"a anonimizada {par.anonimizada.config.id} não foi retomada: {par.recusa}", err=True)
    _informar(par.nomeada, par.anonimizada)


def _executar[T](rodar: Callable[[], T]) -> T:
    try:
        return rodar()
    except _RECUSAS as erro:
        typer.echo(f"Rodada recusada: {erro}", err=True)
        raise typer.Exit(code=SAIDA_NAO_APTA) from erro
    except _ERROS as erro:
        typer.echo(f"erro: {erro}", err=True)
        raise typer.Exit(code=SAIDA_ERRO) from erro


@rodada.command("rodar")
def rodada_rodar(
    versao: Annotated[str, typer.Option(help="A Versão congelada do analista (vNNN).")],
    split: Annotated[str, typer.Option(help=f"Split da Rodada: {', '.join(NOMES_SPLIT)}.")],
    tipo: Annotated[
        TipoRodada, typer.Option(help="amostrada (1 Decisão a cada 10 pregões) ou completa (todo pregão).")
    ] = "amostrada",
    anonimizado: Annotated[
        bool,
        typer.Option(help="Modo anonimizado (códigos no lugar de tickers, datas relativas, preços base 100)."),
    ] = False,
    semente: Annotated[
        int | None,
        typer.Option(
            help="Semente dos códigos do anonimizado (padrão: sorteada e gravada no rodada.yaml). Exige "
            "--anonimizado, menos no par (--tipo completa), em que vale para a anonimizada."
        ),
    ] = None,
    incluir_teste: Annotated[
        bool, typer.Option(help="Pede explicitamente o Split Teste (travado sem esta opção, ADR 0002).")
    ] = False,
    runs: Annotated[Path, _OPCAO_RUNS] = RUNS_PADRAO,
    versoes: Annotated[Path, _OPCAO_VERSOES] = VERSOES_PADRAO,
    vault: Annotated[Path, _OPCAO_VAULT] = VAULT_PADRAO,
    copias_vault: Annotated[Path, _OPCAO_COPIAS] = COPIAS_VAULT_PADRAO,
) -> None:
    """Cria e roda uma Rodada do analista (motor ↔ analista pregão a pregão); grava em runs/<id>/.

    `--tipo completa` sem `--anonimizado` agenda o par nomeada + anonimizada (mesmas Datas) e mede a contaminação;
    lá `--semente` é a da anonimizada. Saída 0 = concluída (no par: as duas), 1 = pausada (limite de uso ou Vault
    alterado), inválida ou erro, 2 = recusada.
    """
    pedido = o.PedidoRodada(versao, split, tipo, anonimizado=anonimizado, incluir_teste=incluir_teste, semente=semente)
    amb = _ambiente(runs, versoes, vault, copias_vault)
    if tipo == "completa" and not anonimizado:  # o par: a `semente` vale para a anonimizada
        _informar_par(_executar(lambda: rodar_par(pedido, amb, ao_decidir=_progresso)))
        return
    _informar(_executar(lambda: o.rodar(pedido, amb, ao_decidir=_progresso)))


@rodada.command("retomar")
def rodada_retomar(
    rodada_id: Annotated[str, typer.Argument(metavar="ID", help="A Rodada (runs/<id>/).")],
    runs: Annotated[Path, _OPCAO_RUNS] = RUNS_PADRAO,
    versoes: Annotated[Path, _OPCAO_VERSOES] = VERSOES_PADRAO,
    vault: Annotated[Path, _OPCAO_VAULT] = VAULT_PADRAO,
    copias_vault: Annotated[Path, _OPCAO_COPIAS] = COPIAS_VAULT_PADRAO,
) -> None:
    """Retoma uma Rodada pausada ou interrompida sem refazer as Decisões já tomadas.

    Saída 0 = concluída, 1 = pausada de novo, inválida ou erro, 2 = recusada.
    """
    amb = _ambiente(runs, versoes, vault, copias_vault)
    _informar(_executar(lambda: o.retomar(rodada_id, amb, ao_decidir=_progresso)))


def _situacao(pasta: Path, estado: m.EstadoRodada) -> str:
    if estado.status == "rodando":
        return "rodando" if m.em_execucao(pasta) else "interrompida (retome com `mercado rodada retomar`)"
    return estado.status


@rodada.command("status")
def rodada_status(
    rodada_id: Annotated[str | None, typer.Argument(metavar="[ID]", help="A Rodada; sem ela, todas.")] = None,
    runs: Annotated[Path, _OPCAO_RUNS] = RUNS_PADRAO,
) -> None:
    """Progresso de uma Rodada (Decisões feitas/total, uso acumulado, tempo médio e estimado) ou de todas.

    Saída 0 = lido, 2 = Rodada inexistente ou id inválido.
    """
    if rodada_id is None:
        pastas = m.listar_rodadas(runs)
        if not pastas:
            typer.echo(f"nenhuma Rodada em {runs}")
        for pasta in pastas:
            try:
                e = m.ler_estado(pasta)
            except (m.RodadaInexistente, m.RodadaDivergente) as erro:
                typer.echo(f"{pasta.name}: ilegível ({erro})")
                continue
            typer.echo(
                f"{pasta.name}: {_situacao(pasta, e)}; {e.decisoes.feitas}/{e.decisoes.total} Decisões; "
                f"US$ {e.uso.custo_usd:.4f}"
            )
        return
    try:
        pasta = m.diretorio_da_rodada(runs, rodada_id)
        config, e = m.ler_config(pasta), m.ler_estado(pasta)
    except (m.RodadaInexistente, m.RodadaDivergente) as erro:
        typer.echo(f"erro: {erro}", err=True)
        raise typer.Exit(code=SAIDA_NAO_APTA) from erro
    c, u = e.decisoes, e.uso
    causa = f"{e.causa}: " if e.causa else ""
    typer.echo(f"Rodada {config.id}: {_situacao(pasta, e)}" + (f" ({causa}{e.motivo})" if e.motivo else ""))
    modo = f", anonimizada (semente {config.semente})" if config.anonimizado else ""
    par = f"; par: {config.par}" if config.par else ""
    typer.echo(
        f"Versão {config.versao} ({config.modelo}/{config.esforco}), Split {config.split} "
        f"{config.inicio}..{config.fim}, {config.tipo}{modo}{par}"
    )
    ultimo = "nenhum" if e.ultimo_pregao is None else e.ultimo_pregao.isoformat()
    fase = "motor" if e.fase == "motor" or e.decisao_em is None else f"Decisão de {e.decisao_em}"
    typer.echo(f"pregões: {e.pregoes_processados}/{config.pregoes} (último {ultimo}; fase: {fase})")
    typer.echo(
        f"Decisões: {c.feitas}/{c.total} ({c.valida} válidas, {c.sem_novas_posicoes} sem novas posições, "
        f"{c.pausas} pausas, {c.violacoes} violações, {c.avisos_isolamento} com aviso de isolamento)"
    )
    tokens = ", ".join(f"{k} {v}" for k, v in u.tokens.items()) or "n/d"
    typer.echo(f"uso: {u.tentativas} chamadas, {_minutos(u.duracao_s)}, US$ {u.custo_usd:.4f}; tokens: {tokens}")
    typer.echo(f"modelos que responderam: {', '.join(u.modelos) or 'n/d'}")
    medio = "n/d" if e.tempo_medio_s is None else f"{e.tempo_medio_s:.1f} s"
    typer.echo(f"tempo médio por Decisão: {medio}; estimado para o resto: {_minutos(e.estimado_s)}")
    if e.status == "concluida":
        sharpe = "—" if e.metrica_alvo is None else f"{e.metrica_alvo:.2f}"
        typer.echo(f"Sharpe sobre o CDI: {sharpe}; artefatos: {pasta / (e.backtest or m.PASTA_BACKTEST)}")
