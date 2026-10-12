"""Linha de comando `mercado`. Grupo `dados`: `carregar`, `atualizar` (orquestrados por `mercado.orquestrador` e
terminados pela qualidade), `qualidade` e `consultar`.

Códigos de saída do grupo `dados` (techspec `dados-b3`, `mercado.qualidade.estado`): 0 = base apta, 2 = base
não apta (ou uso inválido), 1 = erro (sem estado novo; Ctrl+C numa carga sai com 130). `atualizar` com o pregão
do dia ainda não publicado avisa no fim e não muda o código. `consultar --permitir-nao-apta` sai com 0 mesmo numa
base não apta (só para exploração).

Grupo `vault` (techspec `memoria-vault`): `integridade` sai com 0 sem problemas, 1 com problemas (ou se o
Vault não pode ser lido) e 2 em uso inválido; `materializar` sai com 0 e imprime o caminho da cópia, 1 se a
cópia não pôde ser gerada e 2 em uso inválido (inclusive D que não é pregão); `lote` sai com 0 e imprime o
caminho do relatório quando o Lote termina, 1 se ele parou (árvore suja, escrita fora do staging, agente que
falhou: o relatório parcial diz o quê) e 2 em uso inválido; `aprovar` sai com 0 depois do commit, 1 se a
aprovação foi bloqueada (nada muda) e 2 em uso inválido; `avaliar` sai com 0 quando grava o resultado (mesmo com
perguntas que falharam: o relatório lista), 1 se a avaliação não pôde rodar (banco ilegível ou com problema
crítico, prompt ou schema ausente, cópia do Vault não gerada, respondedor que alterou a cópia) e 2 em uso
inválido (nenhuma pergunta aprovada, área desconhecida, fração da amostra fora de (0, 1]); `calibrar` sai com 0
quando calcula a concordância (mesmo com perguntas sem marca) e 1 se a amostra ou o resultado não puderam ser lidos;
`topicos` sai com 0 se as listas de tópicos não têm problema crítico e 1 se são inválidas, têm problema crítico ou o
Vault não pôde ser lido.

Grupo `backtest` (techspec `backtest`): `rodar` sai com 0 quando a Rodada é simulada e gravada em
`runs/backtest/<rodada>/` (Ordens recusadas ou não executadas só aparecem no resumo e nos artefatos), 2 quando é
recusada (base não apta, Teste sem `--incluir-teste`, Split ou configuração inválidos) e 1 em erro (Ordens
ilegíveis, base sem pregões no Split). `referencia` (Rodadas de uma Estratégia de referência) segue os mesmos
códigos (estratégia desconhecida também é 2). `sanidade` sai com 0 quando todas as tolerâncias passam, 1 quando
alguma reprova (ou em erro) e 2 quando é recusada (base não apta, configuração inválida); as duas aceitam
`--permitir-nao-apta` (só exploração: as Rodadas saem `suspeita`). `comparar` sai com 0 quando grava o dashboard
comparativo e 2 quando a comparação é recusada (menos de duas Rodadas, Rodada repetida ou que não é Rodada gravada).
`avancar` (Paper trading: a Conta simulada persistida avança um pregão) sai com 0 quando processa o pregão ou ele já
estava processado com as mesmas Ordens (nada a fazer), 2 quando o avanço é recusado (base não apta ou ainda sem o
pregão, pregão fora de ordem ou já processado com outras Ordens, Ordens de pregões diferentes ou com linhas inválidas,
Conta inexistente, já existente com `--criar` ou em uso por outro avanço, configuração inválida) e 1 em erro (Ordens
ou estado da Conta ilegíveis, calendário sem o pregão seguinte).

Grupo `analista` (techspec `analista`): em `mercado.cli_analista` (códigos de saída no módulo).
"""

from __future__ import annotations

import logging
import sys
import time as time_mod
from datetime import UTC, date, datetime, time
from pathlib import Path
from typing import Annotated

import duckdb
import polars as pl
import typer

from mercado import orquestrador
from mercado.backtest.avanco import (
    ContaEmUso,
    ContaInexistente,
    ContaJaExiste,
    ResultadoAvanco,
    avancar_conta,
)
from mercado.backtest.config import ARQUIVO_CFG_BACKTEST, carregar_cfg_backtest
from mercado.backtest.estado import EstadoInvalido, OrdensDeVariosPregoes, OrdensDivergentes, PregaoForaDeOrdem
from mercado.backtest.estrategias import NOMES_ESTRATEGIAS, SEMENTE_PADRAO, EstrategiaDesconhecida, nome_estrategia
from mercado.backtest.estrategias.config import ARQUIVO_ESTRATEGIAS, carregar_cfg_estrategias
from mercado.backtest.ordens import ler_ordens
from mercado.backtest.painel import PregaoAusente, SemPregoes
from mercado.backtest.persistencia import RUNS_BACKTEST
from mercado.backtest.referencia import SementesInvalidas, rodar_referencia, rodar_sanidade
from mercado.backtest.relatorio.artefatos import RodadaIlegivel
from mercado.backtest.relatorio.comparativo import ComparacaoInvalida, gerar_comparativo
from mercado.backtest.relatorio.pagina import AVISO as AVISO_SIMULACAO
from mercado.backtest.resultado import ResultadoRodada
from mercado.backtest.rodada import PedidoRodada, RodadaGravada, rodar_e_gravar
from mercado.backtest.splits import NOMES_SPLIT, SplitDesconhecido, SplitTravado
from mercado.carga import log_da_carga, novo_carga_id
from mercado.cli_analista import analista
from mercado.cli_comum import FORMATO_DATA
from mercado.cli_rodada import rodada
from mercado.config import AVALIACAO_PADRAO, COPIAS_VAULT_PADRAO, RUNS_AVALIACAO, VAULT_PADRAO, carregar_config
from mercado.fontes import yahoo_conferencia
from mercado.pit.base_em import BaseEm, BaseNaoApta
from mercado.problemas import Severidade, formatar_markdown, formatar_texto, tem_critico
from mercado.qualidade.estado import SAIDA_ERRO, SAIDA_NAO_APTA, codigo_de_saida
from mercado.qualidade.execucao import executar_qualidade, gravar_qualidade
from mercado.regras import FUSO_B3
from mercado.regras.calendario import CalendarioIndisponivel, DataNaoEPregao, calendario_da_base
from mercado.tabelas.schemas import SchemaInvalido
from mercado.vault.aprovar import ResultadoAprovacao, aprovar
from mercado.vault.avaliacao import (
    FRACAO_AMOSTRA,
    ConfigAvaliacao,
    ConfigAvaliacaoInvalida,
    CopiaAlterada,
    FracaoInvalida,
    SemPerguntas,
    avaliar,
    data_da_avaliacao,
)
from mercado.vault.banco import ARQUIVO_BANCO, BancoInvalido
from mercado.vault.calibracao import AmostraInvalida, calibrar, texto_calibracao
from mercado.vault.estado_lote import LoteInvalido, LoteNaoPronto, separar_topicos
from mercado.vault.guarda import ArvoreSuja, ErroGit, GuardaViolada
from mercado.vault.integridade import PermitidosInvalido, checar_vault
from mercado.vault.lote import ConfigLote, ResultadoLote, retomar_lote, rodar_lote
from mercado.vault.materializar import CacheInvalido, VazamentoNaCopia, materializar
from mercado.vault.nota import NomeDuplicado, carregar_vault
from mercado.vault.nucleo import progresso
from mercado.vault.relatorio_avaliacao import pct
from mercado.vault.resultado_avaliacao import META_ACERTO
from mercado.vault.topicos import ARQUIVO_TOPICOS, ListasInvalidas, carregar_topicos, checar_topicos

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
backtest = typer.Typer(help="Motor de backtest (simulação; não é recomendação de investimento).", no_args_is_help=True)
app.add_typer(backtest, name="backtest")
app.add_typer(analista, name="analista")
app.add_typer(rodada, name="rodada")

_INICIO = datetime.combine(orquestrador.INICIO, time())  # padrão de `carregar --desde`


SAIDA_INTERROMPIDA = 130  # Ctrl+C: rodar de novo retoma pelo manifesto

_OPCAO_YAHOO = typer.Option(
    help="Confere o preço ajustado com o Yahoo Finance (rede; precisa de `uv sync --extra conferencia`)."
)
_OPCAO_FONTES = typer.Option(help=f"Só estas fontes (repita a opção): {', '.join(orquestrador.NOMES)}.")


def _agora() -> datetime:
    """O instante da carga (os testes trocam para fixar o dia)."""
    return datetime.now(UTC)


def _executar_carga(
    modo: orquestrador.Modo, desde: date | None, fontes: list[str] | None, conferir_yahoo: bool
) -> None:
    """Roda a carga (`orquestrador.executar_carga`) e sai com o código do estado. `desde` None (em `atualizar`) é o
    ano do primeiro pregão já gravado (resolvido no orquestrador, `orquestrador.desde_do_calendario`)."""
    cfg = carregar_config()
    agora = _agora()
    carga_id = novo_carga_id(agora)
    try:
        etapas = orquestrador.selecionar(orquestrador.ETAPAS, frozenset(fontes) if fontes else None)
    except ValueError as erro:
        typer.echo(f"erro: {erro}", err=True)
        raise typer.Exit(code=SAIDA_NAO_APTA) from erro
    with log_da_carga(cfg, carga_id) as caminho_log:
        typer.echo(f"{modo} {carga_id} (log em {caminho_log})", err=True)
        try:
            pedido = orquestrador.Pedido(modo, desde, agora.astimezone(FUSO_B3).date())
            fim = orquestrador.executar_carga(
                cfg,
                carga_id,
                pedido,
                etapas,
                agora=agora,
                obter_yahoo=yahoo_conferencia.obter_yahoo if conferir_yahoo else None,
                progresso=lambda texto: typer.echo(texto, err=True),
            )
        except KeyboardInterrupt as erro:
            log.warning("%s %s interrompida pelo usuário", modo, carga_id)
            typer.echo(f"{modo} interrompida; rode de novo para retomar (o já baixado não é baixado de novo)", err=True)
            raise typer.Exit(code=SAIDA_INTERROMPIDA) from erro
        except (OSError, duckdb.Error, pl.exceptions.PolarsError, ValueError) as erro:
            log.exception("%s %s falhou", modo, carga_id)
            typer.echo(f"erro: {erro}", err=True)
            raise typer.Exit(code=SAIDA_ERRO) from erro
    for etapa in fim.carga.etapas:
        if etapa.erro is not None:
            resumo = etapa.erro[: orquestrador.RESUMO_MAXIMO]
            typer.echo(f"fonte com falha: {etapa.nome} ({resumo}); veja {caminho_log}", err=True)
    criticos = [p for p in fim.resultado.problemas if p.severidade is Severidade.CRITICO]
    if criticos:
        typer.echo(formatar_texto(criticos), nl=False)
    situacao = "base apta" if fim.estado.apta else "base NÃO apta"
    typer.echo(f"{situacao} (último pregão {fim.estado.ultimo_pregao or 'nenhum'}); relatório em {fim.relatorio}")
    ausente = fim.pregao_ausente
    if ausente is not None and ausente.publicado_desconhecido:
        typer.echo(
            f"pregão {ausente.pregao.isoformat()} não baixado: {ausente.falhas_sem_resposta} download(s) do COTAHIST "
            f"sem resposta da B3 (rede, timeout ou B3 fora do ar); veja {caminho_log}"
        )
    elif ausente is not None:
        typer.echo(f"pregão {ausente.pregao.isoformat()} ainda não publicado")
    raise typer.Exit(code=codigo_de_saida(fim.estado))


@dados.command()
def carregar(
    desde: Annotated[
        datetime, typer.Option(formats=FORMATO_DATA, help="Primeiro pregão da carga (AAAA-MM-DD).")
    ] = _INICIO,
    fontes: Annotated[list[str] | None, _OPCAO_FONTES] = None,
    conferir_yahoo: Annotated[bool, _OPCAO_YAHOO] = True,
) -> None:
    """Carga histórica completa e retomável de todas as fontes, derivados e qualidade.

    Saída 0 = base apta, 2 = base não apta (ou fonte desconhecida), 1 = erro, 130 = interrompida (rode de novo para
    retomar).
    """
    _executar_carga("carregar", desde.date(), fontes, conferir_yahoo)


@dados.command()
def atualizar(
    fontes: Annotated[list[str] | None, _OPCAO_FONTES] = None,
    conferir_yahoo: Annotated[bool, _OPCAO_YAHOO] = True,
) -> None:
    """Atualização incremental até o último pregão publicado (idempotente no mesmo dia), a partir do ano do primeiro
    pregão já gravado.

    Se o COTAHIST do último pregão ainda não saiu, avisa "pregão D ainda não publicado" no fim (as outras fontes
    rodam assim mesmo) sem mudar o código de saída. Saída 0 = base apta, 2 = não apta, 1 = erro, 130 = interrompida.
    """
    _executar_carga("atualizar", None, fontes, conferir_yahoo)


@dados.command()
def qualidade(
    conferir_yahoo: Annotated[
        bool,
        typer.Option(
            help="Confere o preço ajustado com o Yahoo Finance (rede; precisa de `uv sync --extra conferencia`)."
        ),
    ] = True,
) -> None:
    """Reexecuta os checks de qualidade, grava o relatório (data/qualidade/<carga_id>.md) e data/estado.json.

    Saída 0 = base apta, 2 = base não apta (algum problema crítico), 1 = erro (data/estado.json não atualizado).
    """
    cfg = carregar_config()
    agora = datetime.now(UTC)
    carga_id = novo_carga_id(agora)
    with log_da_carga(cfg, carga_id) as caminho_log:
        typer.echo(f"qualidade {carga_id} (log em {caminho_log})", err=True)
        try:
            resultado = executar_qualidade(
                cfg, carga_id, agora=agora, obter_yahoo=yahoo_conferencia.obter_yahoo if conferir_yahoo else None
            )
            relatorio, estado = gravar_qualidade(cfg, resultado)
        except (OSError, duckdb.Error, pl.exceptions.PolarsError, ValueError) as erro:
            log.exception("qualidade %s falhou", carga_id)
            typer.echo(f"erro: {erro}", err=True)
            raise typer.Exit(code=SAIDA_ERRO) from erro
    criticos = [p for p in resultado.problemas if p.severidade is Severidade.CRITICO]
    if criticos:
        typer.echo(formatar_texto(criticos), nl=False)
    situacao = "base apta" if estado.apta else "base NÃO apta"
    typer.echo(f"{situacao} (último pregão {estado.ultimo_pregao or 'nenhum'}); relatório em {relatorio}")
    raise typer.Exit(code=codigo_de_saida(estado))


@dados.command()
def consultar(
    sql: Annotated[str, typer.Argument(help="Consulta SQL sobre as views ponto-no-tempo.")],
    em: Annotated[datetime, typer.Option(formats=FORMATO_DATA, help="Data de decisão D (AAAA-MM-DD).")],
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


@vault.command("topicos")
def vault_topicos(
    arquivo: Annotated[
        Path | None, typer.Option(help=f"Listas de tópicos (padrão: <vault>/{ARQUIVO_TOPICOS.as_posix()}).")
    ] = None,
    raiz: Annotated[Path, typer.Option("--vault", help="Raiz do Vault.")] = VAULT_PADRAO,
) -> None:
    """Valida as listas de tópicos por área (RF-07) e mostra o progresso do núcleo v1 e o Lote de cada lista.

    Para cada lista: se o usuário já a aprovou, quantos tópicos já viraram nota no Vault e o comando
    `mercado vault lote` com os tópicos que faltam. No fim, o que falta para a meta do núcleo v1. Saída 0 = listas
    sem problema crítico (alertas, como lista não aprovada, não mudam a saída), 1 = listas inválidas ou com
    problema crítico, ou Vault ilegível.
    """
    try:
        listas = carregar_topicos(arquivo, raiz=raiz)
        vault_aprovado = carregar_vault(raiz)
    except (OSError, ListasInvalidas, NomeDuplicado) as erro:
        typer.echo(f"erro: {erro}", err=True)
        raise typer.Exit(code=1) from erro
    problemas = checar_topicos(listas)
    typer.echo(formatar_texto(problemas), nl=False)
    feitos = set(vault_aprovado)
    for pedido in listas.pedidos():
        faltam = pedido.pendentes(feitos)
        situacao = "aprovada" if pedido.aprovada else "NÃO aprovada (aprove a lista antes do Lote)"
        n = len(pedido.topicos)
        typer.echo(f"{pedido.chave}: lista {situacao}; {n - len(faltam)} de {n} tópicos no Vault")
        if faltam:
            typer.echo(f"  {pedido.comando(feitos)}")
    faltas = progresso(vault_aprovado).faltas()
    typer.echo("\nNúcleo v1:" if faltas else "\nNúcleo v1: meta atingida")
    for falta in faltas:
        typer.echo(f"  - {falta}")
    if tem_critico(problemas):
        raise typer.Exit(code=1)


@vault.command("materializar")
def vault_materializar(
    em: Annotated[datetime, typer.Option(formats=FORMATO_DATA, help="Data de decisão D (AAAA-MM-DD), um pregão.")],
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


@vault.command("lote")
def vault_lote(
    area: Annotated[str | None, typer.Argument(help="Área do núcleo (ex.: derivativos).")] = None,
    topicos: Annotated[str | None, typer.Option(help='Tópicos separados por ";" (ex.: "delta; gama").')] = None,
    retomar: Annotated[
        str | None, typer.Option(help="Retoma um Lote parado (ex.: derivativos-001) a partir da etapa que falhou.")
    ] = None,
    modelo: Annotated[str | None, typer.Option(help="Modelo do Claude Code (padrão: o do CLI).")] = None,
    raiz: Annotated[Path, typer.Option("--vault", help="Raiz do Vault.")] = VAULT_PADRAO,
) -> None:
    """Roda um Lote de curadoria: curador → verificador → correção (no máximo 1x) → relatório em _lotes/<lote>/.

    Saída 0 = relatório pronto para revisão (caminho no stdout), 1 = Lote parado (árvore git suja, escrita fora
    do staging desfeita, agente que falhou — retome com --retomar), 2 = uso inválido.
    """
    cfg = ConfigLote(modelo=modelo)
    try:
        if retomar is not None:
            if area is not None or topicos is not None:
                raise LoteInvalido("--retomar não aceita área nem --topicos (o pedido está no Lote)")
            resultado = retomar_lote(raiz, retomar, cfg=cfg)
        else:
            if area is None or topicos is None:
                raise LoteInvalido("informe a área e --topicos (ou --retomar <lote>)")
            resultado = rodar_lote(raiz, area, separar_topicos(topicos), hoje=date.today(), cfg=cfg)
    except (LoteInvalido, LoteNaoPronto) as erro:
        typer.echo(f"erro: {erro}", err=True)
        raise typer.Exit(code=2) from erro
    except (ArvoreSuja, GuardaViolada, ErroGit, OSError) as erro:
        typer.echo(f"erro: {erro}", err=True)
        raise typer.Exit(code=1) from erro
    _informar_lote(resultado)


def _informar_lote(resultado: ResultadoLote) -> None:
    if resultado.concluido:
        typer.echo(str(resultado.relatorio))
        return
    typer.echo(f"Lote {resultado.lote} parou: {resultado.estado.erro}", err=True)
    typer.echo(f"relatório parcial: {resultado.relatorio}", err=True)
    typer.echo(f"retome com: mercado vault lote --retomar {resultado.lote}", err=True)
    raise typer.Exit(code=1)


@vault.command("aprovar")
def vault_aprovar(
    lote: Annotated[str, typer.Argument(help="Lote a aprovar (ex.: derivativos-001).")],
    rejeitar: Annotated[str, typer.Option(help="Notas rejeitadas, separadas por vírgula (ex.: gama,vega).")] = "",
    raiz: Annotated[Path, typer.Option("--vault", help="Raiz do Vault.")] = VAULT_PADRAO,
) -> None:
    """Incorpora o Lote ao Vault: aprovadas para as áreas (status aprovada), rejeitadas removidas, mapas
    atualizados e um commit "vault: lote <lote>". Usa as notas como estão no staging (com as edições do usuário).

    Saída 0 = commit feito, 1 = bloqueado (link para nota rejeitada, integridade com problema, árvore suja: nada
    muda), 2 = uso inválido (Lote inexistente ou não concluído, nota a rejeitar fora do Lote).
    """
    try:
        resultado = aprovar(raiz, lote, rejeitar=[r for r in rejeitar.split(",") if r.strip()])
    except (LoteInvalido, LoteNaoPronto) as erro:
        typer.echo(f"erro: {erro}", err=True)
        raise typer.Exit(code=2) from erro
    except (ArvoreSuja, ErroGit, OSError) as erro:
        typer.echo(f"erro: {erro}", err=True)
        raise typer.Exit(code=1) from erro
    _informar_aprovacao(resultado)


def _informar_aprovacao(resultado: ResultadoAprovacao) -> None:
    for nota, rejeitada in resultado.links_pendentes:
        typer.echo(f"link pendente: [[{rejeitada}]] (rejeitada) em {nota}", err=True)
    for nota, erro in sorted(resultado.erros_de_destino.items()):
        typer.echo(f"destino: {nota}: {erro}", err=True)
    if resultado.problemas:
        typer.echo(formatar_texto(list(resultado.problemas)), err=True, nl=False)
    if not resultado.aprovado:
        typer.echo(f"aprovação do Lote {resultado.lote} bloqueada: nada foi movido", err=True)
        raise typer.Exit(code=1)
    for destino in resultado.destinos:
        typer.echo(f"aprovada: {destino.as_posix()}")
    for nome in resultado.rejeitadas:
        typer.echo(f"rejeitada: {nome}")
    typer.echo(f"commit: {resultado.commit}" if resultado.commit else "nenhuma nota aprovada: nada a commitar")


@vault.command("avaliar")
def vault_avaliar(
    amostra: Annotated[
        float, typer.Option(help="Fração (0, 1] das perguntas julgadas pelo juiz que vai à amostra.")
    ] = FRACAO_AMOSTRA,
    area: Annotated[
        list[str] | None, typer.Option(help="Avalia só as perguntas desta área (repita a opção); padrão: todas.")
    ] = None,
    modelo: Annotated[str | None, typer.Option(help="Modelo do Claude Code (padrão: o do CLI).")] = None,
    raiz: Annotated[Path, typer.Option("--vault", help="Raiz do Vault.")] = VAULT_PADRAO,
    banco: Annotated[Path, typer.Option(help="Banco de perguntas de referência.")] = ARQUIVO_BANCO,
    pasta: Annotated[
        Path, typer.Option(help="Pasta dos resultados (resultados/<data>.{json,md}) e da amostra.")
    ] = AVALIACAO_PADRAO,
    execucoes: Annotated[
        Path,
        typer.Option(help="Pasta das execuções (logs e uso; a cópia do Vault vai para <pasta>-copias/; fora do git)."),
    ] = RUNS_AVALIACAO,
) -> None:
    """Avalia o Vault de hoje pelo Banco de perguntas: respondedor (só a cópia filtrada) + juiz para cada pergunta
    aprovada; grava o resultado por área com as lacunas e a amostra para o usuário marcar.

    D é o último pregão até hoje (conferido com os pregões da base; sem pregões, hoje, com aviso). Saída 0 =
    resultado gravado (caminhos no stdout), 1 = avaliação não rodou (banco inválido, prompt ou schema ausente,
    cópia não gerada, cópia alterada pelo respondedor), 2 = uso inválido (nenhuma pergunta aprovada, área
    desconhecida, amostra fora de (0, 1]).
    """
    try:
        calendario = calendario_da_base(carregar_config().parquet_dir)
        if calendario is None:
            typer.echo("aviso: a base não tem pregões; D = hoje, sem conferir que é pregão", err=True)
        d = data_da_avaliacao(date.today(), calendario)
        execucao = avaliar(
            raiz,
            banco,
            d=d,
            calendario=calendario,
            pasta=pasta,
            execucoes=execucoes,
            areas=area,
            amostra=amostra,
            cfg=ConfigAvaliacao(modelo=modelo),
        )
    except (SemPerguntas, FracaoInvalida) as erro:
        typer.echo(f"erro: {erro}", err=True)
        raise typer.Exit(code=2) from erro
    except (
        BancoInvalido,
        ConfigAvaliacaoInvalida,
        CopiaAlterada,
        OSError,
        NomeDuplicado,
        VazamentoNaCopia,
        CacheInvalido,
        CalendarioIndisponivel,
        DataNaoEPregao,
    ) as erro:
        typer.echo(f"erro: {erro}", err=True)
        raise typer.Exit(code=1) from erro
    r = execucao.resultado
    for alerta in r.alertas_banco:
        typer.echo(f"aviso: {alerta}", err=True)
    if r.total.falhas:
        typer.echo(f"aviso: {r.total.falhas} perguntas falharam (ver o relatório)", err=True)
    typer.echo(
        f"Vault em {r.d.isoformat()}: {r.total.perguntas} perguntas, cobertura {pct(r.total.cobertura)}, "
        f"acerto {pct(r.total.acerto)} "
        f"(meta {META_ACERTO:.0%})"
    )
    typer.echo(f"relatório: {execucao.md}")
    typer.echo(f"resultado: {execucao.json}")
    typer.echo(f"amostra: {execucao.amostra}")


@vault.command("calibrar")
def vault_calibrar(
    amostra: Annotated[Path, typer.Argument(help="Amostra marcada pelo usuário (avaliacao/amostra-<data>.md).")],
) -> None:
    """Lê as marcações do usuário na amostra e calcula a concordância com o juiz (grava
    resultados/<data>-calibracao.json). Saída 0 = calculada, 1 = amostra ou resultado ilegível."""
    try:
        calibracao, caminho = calibrar(amostra)
    except (AmostraInvalida, OSError) as erro:
        typer.echo(f"erro: {erro}", err=True)
        raise typer.Exit(code=1) from erro
    typer.echo(texto_calibracao(calibracao), nl=False)
    typer.echo(f"calibração: {caminho}")


@backtest.command("rodar")
def backtest_rodar(
    ordens: Annotated[Path, typer.Option(help="Ordens da Rodada (JSONL, contrato v1: schemas/ordem.v1.json).")],
    split: Annotated[str, typer.Option(help=f"Split da Rodada: {', '.join(NOMES_SPLIT)}.")],
    config: Annotated[Path, typer.Option(help="Regras de risco e execução.")] = ARQUIVO_CFG_BACKTEST,
    incluir_teste: Annotated[
        bool, typer.Option(help="Pede explicitamente o Split Teste (travado sem esta opção, ADR 0002).")
    ] = False,
    runs: Annotated[Path, typer.Option(help="Onde gravar os artefatos (um diretório por Rodada).")] = RUNS_BACKTEST,
) -> None:
    """Roda uma Rodada das Ordens no Split, grava os artefatos (trades, métricas, visão do revisor) e mostra o resumo
    (patrimônio, Métrica-alvo, Ordens recusadas e não executadas).

    Saída 0 = Rodada simulada, 2 = recusada (base não apta, Teste sem --incluir-teste, Split ou configuração
    inválidos), 1 = erro (Ordens ilegíveis, base sem pregões no Split).
    """
    try:
        cfg = carregar_cfg_backtest(config)
    except (OSError, ValueError) as erro:
        typer.echo(f"erro: {erro}", err=True)
        raise typer.Exit(code=SAIDA_NAO_APTA) from erro
    try:
        leitura = ler_ordens(ordens)
    except (OSError, UnicodeDecodeError) as erro:
        typer.echo(f"erro: Ordens ilegíveis: {erro}", err=True)
        raise typer.Exit(code=SAIDA_ERRO) from erro
    for invalida in leitura.invalidas:
        typer.echo(f"Ordem recusada (linha {invalida.linha}): {invalida.motivo}", err=True)
    inicio = time_mod.perf_counter()
    try:
        gravada = rodar_e_gravar(
            leitura.ordens,
            PedidoRodada(split, incluir_teste=incluir_teste),
            cfg,
            runs=runs,
            ordens_invalidas=len(leitura.invalidas),
        )
    except (BaseNaoApta, SplitTravado, SplitDesconhecido) as erro:
        typer.echo(f"Rodada recusada: {erro}", err=True)
        raise typer.Exit(code=SAIDA_NAO_APTA) from erro
    except SemPregoes as erro:
        typer.echo(f"erro: {erro}", err=True)
        raise typer.Exit(code=SAIDA_ERRO) from erro
    _resumo_rodada(gravada.resultado, split, len(leitura.invalidas))
    _resumo_metricas(gravada)
    # O tempo de execução fica fora dos artefatos (reprodutíveis byte a byte): só no terminal.
    typer.echo(f"artefatos: {gravada.diretorio} (tempo de execução {time_mod.perf_counter() - inicio:.1f} s)")


def _resumo_metricas(gravada: RodadaGravada) -> None:
    alvo = gravada.metricas.metrica_alvo
    sharpe = "—" if alvo.valor is None else f"{alvo.valor:.2f}"
    violacao = " (VIOLA o limite de drawdown)" if alvo.violacao_drawdown else ""
    typer.echo(
        f"Sharpe sobre o CDI: {sharpe}; drawdown máximo {alvo.drawdown_maximo * 100:.2f}%{violacao}; "
        f"{gravada.metricas.trades.fechados} trades fechados"
    )


def _resumo_rodada(resultado: ResultadoRodada, split: str, invalidas: int) -> None:
    for recusada in resultado.recusadas:
        o = recusada.ordem
        typer.echo(
            f"Ordem recusada ({o.data_decisao} {o.acao} {o.ativo}, tese {o.id_tese}): {recusada.motivo}", err=True
        )
    for nao in resultado.nao_executadas:
        typer.echo(f"Ordem não executada ({nao.data} {nao.ordem.acao} {nao.ordem.ativo}): {nao.motivo}", err=True)
    typer.echo(AVISO_SIMULACAO)
    typer.echo(f"Rodada {split} de {resultado.inicio} a {resultado.fim} (config {resultado.cfg.versao})")
    typer.echo(
        f"patrimônio: {resultado.capital_inicial:.2f} -> {resultado.patrimonio_final:.2f} "
        f"({resultado.retorno * 100:.2f}%)"
    )
    typer.echo(
        f"Ordens: {len(resultado.execucoes)} execuções, {len(resultado.recusadas) + invalidas} recusadas, "
        f"{len(resultado.nao_executadas)} não executadas; {resultado.acessos_painel} leituras do painel"
    )


@backtest.command("referencia")
def backtest_referencia(
    estrategia: Annotated[str, typer.Argument(help=f"Estratégia de referência: {', '.join(NOMES_ESTRATEGIAS)}.")],
    split: Annotated[str, typer.Option(help=f"Split da Rodada: {', '.join(NOMES_SPLIT)}.")],
    sementes: Annotated[
        int | None, typer.Option(help="Só na aleatória: Rodadas, uma por semente (padrão: as da sanidade, 20).")
    ] = None,
    semente_inicial: Annotated[int, typer.Option(help="Só na aleatória: a primeira semente.")] = SEMENTE_PADRAO,
    incluir_teste: Annotated[
        bool, typer.Option(help="Pede explicitamente o Split Teste (travado sem esta opção, ADR 0002).")
    ] = False,
    estrategias: Annotated[Path, typer.Option(help="Parâmetros das estratégias.")] = ARQUIVO_ESTRATEGIAS,
    runs: Annotated[Path, typer.Option(help="Onde gravar os artefatos (um diretório por Rodada).")] = RUNS_BACKTEST,
    permitir_nao_apta: Annotated[
        bool, typer.Option(help="Roda numa base não apta, só para exploração (as Rodadas saem suspeitas).")
    ] = False,
) -> None:
    """Gera as Ordens de uma Estratégia de referência pregão a pregão, roda e grava a Rodada (uma por semente na
    aleatória) e mostra o resumo de cada uma.

    Saída 0 = Rodadas gravadas, 2 = recusada (base não apta, Teste sem --incluir-teste, Split, estratégia,
    sementes ou configuração inválidos), 1 = erro (base sem pregões no Split; qualquer outro erro sai com 1 e o
    traceback).
    """
    try:
        cfg = carregar_cfg_estrategias(estrategias)
    except (OSError, ValueError) as erro:
        typer.echo(f"erro: {erro}", err=True)
        raise typer.Exit(code=SAIDA_NAO_APTA) from erro
    try:
        rodadas = rodar_referencia(
            nome_estrategia(estrategia),
            split,
            cfg_estrategias=cfg,
            sementes=sementes,
            semente_inicial=semente_inicial,
            incluir_teste=incluir_teste,
            runs=runs,
            permitir_nao_apta=permitir_nao_apta,
        )
    except (BaseNaoApta, SplitTravado, SplitDesconhecido, EstrategiaDesconhecida, SementesInvalidas) as erro:
        typer.echo(f"Rodada recusada: {erro}", err=True)
        raise typer.Exit(code=SAIDA_NAO_APTA) from erro
    except SemPregoes as erro:
        typer.echo(f"erro: {erro}", err=True)
        raise typer.Exit(code=SAIDA_ERRO) from erro
    typer.echo(AVISO_SIMULACAO)
    for r in rodadas:
        m = r.gravada.metricas
        semente = "" if r.semente is None else f" (semente {r.semente})"
        sharpe = "—" if m.metrica_alvo.valor is None else f"{m.metrica_alvo.valor:.2f}"
        typer.echo(
            f"{r.estrategia}{semente} {r.split} {m.inicio} a {m.fim}: retorno {m.carteira.retorno_total:.2%}, "
            f"Sharpe sobre o CDI {sharpe}, drawdown {m.metrica_alvo.drawdown_maximo:.2%}, "
            f"{m.ordens.recebidas} Ordens ({m.ordens.recusadas} recusadas, {m.ordens.nao_executadas} não executadas)"
        )
        if m.suspeita is not None:
            typer.echo(f"  SUSPEITA: {m.suspeita}")
        typer.echo(f"  artefatos: {r.gravada.diretorio} (tempo de execução {r.segundos:.1f} s)")


@backtest.command("sanidade")
def backtest_sanidade(
    estrategias: Annotated[Path, typer.Option(help="Parâmetros das estratégias e tolerâncias.")] = ARQUIVO_ESTRATEGIAS,
    runs: Annotated[Path, typer.Option(help="Onde gravar as Rodadas e o resultado.")] = RUNS_BACKTEST,
    permitir_nao_apta: Annotated[
        bool, typer.Option(help="Roda numa base não apta, só para exploração (as Rodadas saem suspeitas).")
    ] = False,
) -> None:
    """Roda buy & hold, 100% CDI, venda coberta e a aleatória (com as sementes da configuração) em Treino e Validação,
    mais a sensibilidade a custos +50%, e confere as tolerâncias do PRD. Grava o resultado em
    `runs/backtest/sanidade/` e marca como `suspeita` as Rodadas da mesma base e código quando algo reprova.

    Saída 0 = tudo dentro da tolerância, 1 = alguma checagem reprovada (ou erro), 2 = recusada (base não apta,
    configuração inválida).
    """
    try:
        cfg = carregar_cfg_estrategias(estrategias)
    except (OSError, ValueError) as erro:
        typer.echo(f"erro: {erro}", err=True)
        raise typer.Exit(code=SAIDA_NAO_APTA) from erro
    typer.echo(AVISO_SIMULACAO)
    inicio = time_mod.perf_counter()
    try:
        resultado = rodar_sanidade(
            cfg_estrategias=cfg, runs=runs, permitir_nao_apta=permitir_nao_apta, progresso=typer.echo
        )
    except BaseNaoApta as erro:
        typer.echo(f"Sanidade recusada: {erro}", err=True)
        raise typer.Exit(code=SAIDA_NAO_APTA) from erro
    except SemPregoes as erro:
        typer.echo(f"erro: {erro}", err=True)
        raise typer.Exit(code=SAIDA_ERRO) from erro
    for c in resultado.checagens:
        estado = "não aplicável" if c.ok is None else ("ok" if c.ok else "FORA DA TOLERÂNCIA")
        valor = "" if c.valor is None else f" valor {c.valor:.4f}"
        limite = "" if c.limite is None else f" limite {c.limite:.4f}"
        typer.echo(f"[{estado}] {c.nome} ({c.split}){valor}{limite}: {c.detalhe}")
    if not resultado.base_apta:
        typer.echo("AVISO: base não apta; resultado só para exploração.")
    veredito = "aprovada" if resultado.aprovada else "REPROVADA"
    typer.echo(
        f"sanidade {veredito}: {resultado.chave} ({len(resultado.rodadas)} Rodadas, "
        f"{time_mod.perf_counter() - inicio:.0f} s)"
    )
    if not resultado.aprovada:
        raise typer.Exit(code=SAIDA_ERRO)


@backtest.command("avancar")
def backtest_avancar(
    conta: Annotated[Path, typer.Option(help="Diretório da Conta simulada do Paper trading.")],
    ordens: Annotated[
        Path | None,
        typer.Option(
            help="Ordens decididas no fechamento do pregão (JSONL, contrato v1; um arquivo vazio = nenhuma Ordem do "
            "último fechamento). Sem elas, processa o pregão seguinte só até o fechamento e a Conta espera as Ordens "
            "dele (o próximo avancar com --ordens)."
        ),
    ] = None,
    pregao: Annotated[
        datetime | None,
        typer.Option(
            formats=FORMATO_DATA,
            help="Pregão a processar (AAAA-MM-DD); padrão: o das Ordens (sem nenhuma, o último fechamento) ou, sem "
            "--ordens, o seguinte da Conta. Para o pregão seguinte inteiro sem Ordens, informe-o. Com --criar, o "
            "primeiro pregão da Conta.",
        ),
    ] = None,
    criar: Annotated[
        bool, typer.Option(help="Cria a Conta no diretório (com --pregao e --config) e processa o primeiro pregão.")
    ] = False,
    config: Annotated[Path, typer.Option(help="Regras de risco e execução (só na criação).")] = ARQUIVO_CFG_BACKTEST,
) -> None:
    """Avança a Conta simulada persistida um pregão (Paper trading), com o mesmo motor das Rodadas, e grava o estado
    (`estado.json`) e o histórico (Parquet) no diretório. Repetir o mesmo avanço não muda nada. Com --criar, a Conta
    só é criada se o primeiro pregão for processado.

    Saída 0 = pregão processado (ou já processado: nada a fazer), 2 = recusado (base não apta ou ainda sem o
    pregão, pregão fora de ordem ou já processado com outras Ordens, Ordens de pregões diferentes ou com linhas
    inválidas, Conta inexistente, já existente com --criar ou em uso por outro avanço, --criar sem --pregao,
    configuração inválida), 1 = erro (Ordens ou estado ilegíveis, calendário sem o pregão seguinte).
    """
    lidas = None
    if ordens is not None:
        try:
            leitura = ler_ordens(ordens)
        except (OSError, UnicodeDecodeError) as erro:
            typer.echo(f"erro: Ordens ilegíveis: {erro}", err=True)
            raise typer.Exit(code=SAIDA_ERRO) from erro
        if leitura.invalidas:
            # Processar sem elas fixaria o hash das Ordens do pregão: o arquivo corrigido seria recusado depois.
            for invalida in leitura.invalidas:
                typer.echo(f"Ordem inválida (linha {invalida.linha}): {invalida.motivo}", err=True)
            typer.echo(f"Avanço recusado: {len(leitura.invalidas)} linhas inválidas em {ordens}; corrija-as", err=True)
            raise typer.Exit(code=SAIDA_NAO_APTA)
        lidas = leitura.ordens
    dia = None if pregao is None else pregao.date()
    cfg = None
    if criar:
        try:
            if dia is None:
                raise ValueError("--criar precisa do primeiro pregão da Conta (--pregao)")
            cfg = carregar_cfg_backtest(config)
        except (OSError, ValueError) as erro:
            typer.echo(f"Avanço recusado: {erro}", err=True)
            raise typer.Exit(code=SAIDA_NAO_APTA) from erro
    try:
        resultado = avancar_conta(conta, lidas, pregao=dia, criar=cfg)
    except (
        BaseNaoApta,
        PregaoAusente,
        PregaoForaDeOrdem,
        OrdensDivergentes,
        OrdensDeVariosPregoes,
        ContaInexistente,
        ContaJaExiste,
        ContaEmUso,
    ) as erro:
        typer.echo(f"Avanço recusado: {erro}", err=True)
        raise typer.Exit(code=SAIDA_NAO_APTA) from erro
    except (EstadoInvalido, CalendarioIndisponivel, OSError) as erro:
        typer.echo(f"erro: {erro}", err=True)
        raise typer.Exit(code=SAIDA_ERRO) from erro
    _resumo_avanco(conta, resultado)


_FEITO = {
    "pregao": "processado",
    "fechamento": "processado até o fechamento; a Conta espera as Ordens dele",
    "ordens": "Ordens recebidas no fechamento",
    "nada": "já processado; nada a fazer",
}


def _resumo_avanco(conta: Path, resultado: ResultadoAvanco) -> None:
    for recusada in resultado.recusadas:
        o = recusada.ordem
        typer.echo(
            f"Ordem recusada ({o.data_decisao} {o.acao} {o.ativo}, tese {o.id_tese}): {recusada.motivo}", err=True
        )
    for nao in resultado.nao_executadas:
        typer.echo(f"Ordem não executada ({nao.data} {nao.ordem.acao} {nao.ordem.ativo}): {nao.motivo}", err=True)
    typer.echo(AVISO_SIMULACAO)
    typer.echo(f"Conta {conta}: pregão {resultado.pregao} {_FEITO[resultado.feito]}")
    patrimonio = "—" if resultado.patrimonio is None else f"{resultado.patrimonio:.2f}"
    c = resultado.conta
    typer.echo(
        f"patrimônio no fechamento: {patrimonio}; caixa {c.caixa:.2f}; {len(c.posicoes)} posições, "
        f"{len(c.estruturas)} estruturas de opções"
    )
    if resultado.feito != "nada":
        typer.echo(
            f"{len(resultado.execucoes)} execuções; Ordens: {resultado.ordens_recebidas} recebidas, "
            f"{len(resultado.recusadas)} recusadas, {len(resultado.nao_executadas)} não executadas"
        )


@backtest.command("comparar")
def backtest_comparar(
    rodadas: Annotated[
        list[str], typer.Argument(help="Rodadas a comparar (≥ 2): o nome em --runs ou, se não houver, o diretório.")
    ],
    runs: Annotated[Path, typer.Option(help="Onde ficam as Rodadas (para resolver nomes).")] = RUNS_BACKTEST,
    saida: Annotated[
        Path | None,
        typer.Option(help="Arquivo HTML do comparativo (padrão: <runs>/comparativos/comparativo-<hash>.html)."),
    ] = None,
) -> None:
    """Grava o dashboard comparativo das Rodadas (métricas lado a lado, curvas de patrimônio e drawdown sobrepostas)
    e mostra o caminho. Abre offline no navegador.

    Saída 0 = comparativo gravado, 2 = recusado (menos de duas Rodadas, Rodada repetida ou que não é Rodada gravada).
    """
    # O nome em --runs vem antes de uma pasta local homônima: ela não toma o lugar da Rodada sem aviso.
    diretorios = [runs / r if (runs / r).is_dir() else Path(r) for r in rodadas]
    try:
        caminho = gerar_comparativo(diretorios, saida, runs=runs)
    except (RodadaIlegivel, ComparacaoInvalida) as erro:
        typer.echo(f"Comparação recusada: {erro}", err=True)
        raise typer.Exit(code=SAIDA_NAO_APTA) from erro
    typer.echo(AVISO_SIMULACAO)
    typer.echo(f"comparativo: {caminho}")
