"""Grupo `rodada` da linha de comando `mercado` (techspec `analista`, "Interfaces de Linha de Comando"), registrado em
`mercado.cli`.

`rodar --versao vNNN --split S --tipo amostrada|completa [--anonimizado]` cria e roda uma Rodada do analista
(`mercado.rodada`): uma linha de progresso por Decisão (Decisões feitas/total, uso acumulado, tempo médio e estimado)
e, no fim, o resumo (Métrica-alvo, pasta dos artefatos). `--tipo completa` sem `--anonimizado` agenda o par
(`rodada.par.rodar_par`): a nomeada e, depois dela, a anonimizada com as mesmas Datas, e no fim o indicador de
contaminação (Δ da Métrica-alvo e da taxa de acerto das Teses). `retomar <id>` continua uma Rodada pausada ou
interrompida (inclusive a anonimizada agendada de um par); `status [<id>]` mostra o progresso de uma Rodada (ou uma
linha por Rodada; "ilegível" para uma sem `estado.json` legível). No fim de toda execução sai o `relatorio.md` da
Rodada (na concluída, o resumo mostra também a Métrica-alvo das Estratégias de referência no mesmo Split);
`relatorio <id>` o regenera (ex.: o da nomeada de um par depois de a anonimizada concluir num `retomar` à parte).
`rodar --reusar-decisoes <id>` refaz o backtest de uma Rodada concluída a partir das Decisões gravadas, sem o LLM, e
diz se saiu idêntico ao original (saída 0) ou quais artefatos diferem (saída 1).

`--runs X` muda também onde ficam as Rodadas do motor que a Rodada do analista usa: as Estratégias de referência do
relatório são gravadas e a sanidade do motor é procurada em `X/backtest/` (com o padrão, `runs/backtest/`, como
antes; com outra pasta, a sanidade do projeto não é vista e as Rodadas saem sem a marca `suspeita` dela).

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
import polars as pl
import typer
from pydantic import ValidationError

from mercado.analista.chamar import RegistroInvalido
from mercado.analista.regras import RegrasDivergentes
from mercado.analista.workspace import WorkspaceInvalido
from mercado.backtest.estado import EstadoInvalido
from mercado.backtest.painel import PregaoAusente, SemPregoes
from mercado.backtest.persistencia import SUBPASTA_BACKTEST
from mercado.backtest.relatorio.pagina import AVISO as AVISO_SIMULACAO
from mercado.backtest.splits import NOMES_SPLIT
from mercado.config import COPIAS_VAULT_PADRAO, RAIZ_PROJETO, RUNS_PADRAO, VAULT_PADRAO, VERSOES_PADRAO
from mercado.qualidade.estado import SAIDA_ERRO, SAIDA_NAO_APTA
from mercado.rodada import fechamento
from mercado.rodada import modelos as m
from mercado.rodada import orquestrador as o
from mercado.rodada.ambiente import Ambiente
from mercado.rodada.datas import TipoRodada
from mercado.rodada.par import DesfechoPar, rodar_par
from mercado.rodada.referencias import Referencias, ler_referencias
from mercado.rodada.reuso import reusar_decisoes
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
    ValidationError, pl.exceptions.PolarsError, duckdb.Error, OSError,
)  # fmt: skip

_OPCAO_RUNS = typer.Option(
    help="Pasta das Rodadas (runs/<id>/); as Rodadas do motor (referências, sanidade) ficam em <runs>/backtest/."
)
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


def _runs_backtest(runs: Path) -> Path:
    """As Rodadas do motor ao lado das do analista (`<runs>/backtest/`; `runs/backtest/` com o `--runs` padrão): onde
    as Estratégias de referência do relatório são gravadas e a sanidade é procurada (ver o módulo)."""
    return runs / SUBPASTA_BACKTEST


def _ambiente(runs: Path, versoes: Path, vault: Path, copias: Path) -> Ambiente:
    return Ambiente(
        runs=runs, versoes=versoes, vault=vault, copias=copias, runs_backtest=_runs_backtest(runs), repo=RAIZ_PROJETO
    )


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
        referencias = ler_referencias(desfecho.diretorio)
        if referencias is not None and referencias.rodadas:
            typer.echo(f"referências no mesmo Split (Sharpe sobre o CDI): {_referencias(referencias)}")
    elif e.status == "pausada":
        typer.echo(f"Rodada {rodada_id} pausada ({e.causa}): {e.motivo}", err=True)
        typer.echo(f"{_contagem(e)}; retome com `mercado rodada retomar {rodada_id}`")
    else:
        typer.echo(f"Rodada {rodada_id} INVÁLIDA ({e.causa}): {e.motivo}", err=True)
        typer.echo(_contagem(e))


def _referencias(referencias: Referencias) -> str:
    """`cdi n/d; bh_bova11 0.41; ...; aleatoria (média de 5 sementes) 0.12`, na ordem das estratégias (rótulos de
    `Referencias.rotulo`, os do relatório)."""
    return "; ".join(
        f"{referencias.rotulo(nome)} {'n/d' if valor is None else f'{valor:.2f}'}"
        for nome, valor in referencias.metrica_alvo_por_estrategia().items()
    )


def _informar(*desfechos: o.DesfechoRodada) -> None:
    """O resumo de cada Rodada (o aviso de simulação antes, se alguma concluiu), a contaminação da última e a saída:
    0 se todas concluíram, senão 1."""
    if any(d.estado.status == "concluida" for d in desfechos):
        typer.echo(AVISO_SIMULACAO)
    for desfecho in desfechos:
        _resumo(desfecho)
        if desfecho.relatorio is not None:
            typer.echo(f"relatório: {desfecho.relatorio}")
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
    versao: Annotated[str | None, typer.Option(help="A Versão congelada do analista (vNNN).")] = None,
    split: Annotated[str | None, typer.Option(help=f"Split da Rodada: {', '.join(NOMES_SPLIT)}.")] = None,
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
    reusar_decisoes: Annotated[
        str | None,
        typer.Option(
            metavar="ID",
            help="Refaz o backtest da Rodada concluída ID com as Decisões gravadas, sem chamar o LLM, e confere se "
            "sai idêntico ao original (não combina com --versao, --split e as demais opções da Rodada; --tipo "
            "amostrada, o padrão, é ignorado).",
        ),
    ] = None,
    destino: Annotated[
        Path | None,
        typer.Option(help="Com --reusar-decisoes: onde gravar o backtest refeito (padrão runs/<id>/reuso/)."),
    ] = None,
    runs: Annotated[Path, _OPCAO_RUNS] = RUNS_PADRAO,
    versoes: Annotated[Path, _OPCAO_VERSOES] = VERSOES_PADRAO,
    vault: Annotated[Path, _OPCAO_VAULT] = VAULT_PADRAO,
    copias_vault: Annotated[Path, _OPCAO_COPIAS] = COPIAS_VAULT_PADRAO,
) -> None:
    """Cria e roda uma Rodada do analista (motor ↔ analista pregão a pregão); grava em runs/<id>/.

    `--tipo completa` sem `--anonimizado` agenda o par nomeada + anonimizada (mesmas Datas) e mede a contaminação;
    lá `--semente` é a da anonimizada. Saída 0 = concluída (no par: as duas), 1 = pausada (limite de uso ou Vault
    alterado), inválida ou erro, 2 = recusada.

    `--reusar-decisoes ID` refaz o backtest da Rodada ID a partir das Decisões gravadas (sem LLM) e compara com o
    original: saída 0 = idêntico, 1 = diferente (lista os artefatos) ou erro, 2 = recusado.
    """
    amb = _ambiente(runs, versoes, vault, copias_vault)
    if reusar_decisoes is not None:
        if versao or split or tipo != "amostrada" or anonimizado or semente is not None or incluir_teste:
            typer.echo("--reusar-decisoes não combina com --versao, --split, --tipo, --anonimizado, --semente nem "
                       "--incluir-teste: a Rodada reusada já os define", err=True)  # fmt: skip
            raise typer.Exit(code=SAIDA_NAO_APTA)
        _reusar(reusar_decisoes, amb, destino)
        return
    if versao is None or split is None:
        typer.echo("informe --versao e --split (ou --reusar-decisoes ID)", err=True)
        raise typer.Exit(code=SAIDA_NAO_APTA)
    if destino is not None:
        typer.echo("--destino só vale com --reusar-decisoes", err=True)
        raise typer.Exit(code=SAIDA_NAO_APTA)
    pedido = o.PedidoRodada(versao, split, tipo, anonimizado=anonimizado, incluir_teste=incluir_teste, semente=semente)
    if tipo == "completa" and not anonimizado:  # o par: a `semente` vale para a anonimizada
        _informar_par(_executar(lambda: rodar_par(pedido, amb, ao_decidir=_progresso)))
        return
    _informar(_executar(lambda: o.rodar(pedido, amb, ao_decidir=_progresso)))


def _reusar(rodada_id: str, amb: Ambiente, destino: Path | None) -> None:
    r = _executar(
        lambda: reusar_decisoes(
            rodada_id,
            runs=amb.runs,
            versoes=amb.versoes,
            runs_backtest=amb.runs_backtest,
            cfg_dados=amb.dados(),
            destino=destino,
        )
    )
    typer.echo(AVISO_SIMULACAO)
    alvo = r.gravada.metricas.metrica_alvo.valor
    typer.echo(
        f"Rodada {rodada_id} refeita com as Decisões gravadas (sem LLM): {len(r.gravada.ordens)} Ordens; Sharpe sobre "
        f"o CDI {'—' if alvo is None else f'{alvo:.2f}'}; artefatos em {r.destino}"
    )
    if r.identico:
        typer.echo(f"backtest idêntico ao original ({r.original}), arquivo a arquivo")
        return
    typer.echo(f"backtest DIFERENTE do original ({r.original}):", err=True)
    for nome in r.diferentes:
        typer.echo(f"  conteúdo diferente: {nome}", err=True)
    for nome in r.so_no_original:
        typer.echo(f"  só no original: {nome}", err=True)
    for nome in r.so_no_reuso:
        typer.echo(f"  só no refeito: {nome}", err=True)
    if r.so_procedencia:
        typer.echo("  (só o config.json: o código mudou desde a Rodada; trades e métricas são os mesmos)", err=True)
    raise typer.Exit(code=SAIDA_ERRO)


@rodada.command("relatorio")
def rodada_relatorio(
    rodada_id: Annotated[str, typer.Argument(metavar="ID", help="A Rodada (runs/<id>/).")],
    refazer_referencias: Annotated[
        bool, typer.Option(help="Roda de novo as Estratégias de referência em vez de reaproveitar referencias.json.")
    ] = False,
    runs: Annotated[Path, _OPCAO_RUNS] = RUNS_PADRAO,
) -> None:
    """Regenera o relatorio.md da Rodada (Métrica-alvo, referências, validade, uso, convicção, erros, contaminação).

    Saída 0 = gravado, 1 = erro de leitura, 2 = Rodada inexistente ou em execução.
    """
    amb = Ambiente(runs=runs, runs_backtest=_runs_backtest(runs))
    caminho = _executar(lambda: fechamento.relatorio(rodada_id, amb, refazer_referencias=refazer_referencias))
    typer.echo(f"relatório: {caminho}")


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
