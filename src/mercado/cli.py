"""Linha de comando `mercado`. No grupo `dados`, `consultar` e `qualidade` funcionam; `carregar` e
`atualizar` ainda são cascas (Tarefa 9.0: terminam com `executar_qualidade` + `gravar_qualidade` e
`codigo_de_saida`, como `qualidade`).

Códigos de saída do grupo `dados` (techspec `dados-b3`, `mercado.qualidade.estado`): 0 = base apta, 2 = base
não apta (ou uso inválido), 1 = erro. `consultar --permitir-nao-apta` sai com 0 mesmo numa base não apta (só
para exploração).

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
"""

from __future__ import annotations

import logging
import sys
from datetime import UTC, date, datetime
from pathlib import Path
from typing import Annotated

import duckdb
import polars as pl
import typer

from mercado.carga import log_da_carga, novo_carga_id
from mercado.config import AVALIACAO_PADRAO, COPIAS_VAULT_PADRAO, RUNS_AVALIACAO, VAULT_PADRAO, carregar_config
from mercado.fontes import yahoo_conferencia
from mercado.pit.base_em import BaseEm, BaseNaoApta
from mercado.problemas import Severidade, formatar_markdown, formatar_texto, tem_critico
from mercado.qualidade.estado import SAIDA_ERRO, codigo_de_saida
from mercado.qualidade.execucao import executar_qualidade, gravar_qualidade
from mercado.regras.calendario import CalendarioIndisponivel, calendario_da_base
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
from mercado.vault.materializar import CacheInvalido, DataNaoEPregao, VazamentoNaCopia, materializar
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
