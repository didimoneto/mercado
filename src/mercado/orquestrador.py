"""Orquestração de `mercado dados carregar` e `mercado dados atualizar` (techspec `dados-b3`, "Interfaces de Linha de
Comando").

Uma carga é uma sequência de etapas (`Etapa`), uma por fonte ou derivado, na ordem das dependências: COTAHIST (a
régua de tempo: o calendário é refeito depois dele) → índices → proventos → macro → Universo → gregas (precisam de
proventos e CDI) → CVM (cadastro, IPE, demonstrações; as versões anteriores priorizam as companhias do Universo).
Cada etapa faz `pendentes → baixar → normalizar` pela função `carregar_*` da fonte e devolve um `Relato`: o resumo
para o progresso e os problemas que a qualidade não enxerga sozinha (ano não regravado, diagnóstico dos proventos).
Falha de download não vira problema aqui: o check `downloads` da qualidade lê o manifesto.

Uma etapa que levanta `Exception` vira um problema crítico das tabelas dela e as seguintes rodam (RF-30). Ctrl+C
(`KeyboardInterrupt`) não é capturado: a carga para, e rodada de novo retoma pelo manifesto, sem baixar de novo o
que já está ok (RF-27). O fim de toda carga é a qualidade (`fechar_com_qualidade`), como em `mercado dados
qualidade`. `executar_carga` faz tudo isso (abre HTTP e armazém, roda as etapas, fecha com a qualidade) e devolve
um `FimDaCarga`; a CLI só escolhe as etapas, trata as exceções e imprime.

`atualizar` difere de `carregar` só no início (`Pedido.desde` None, resolvido por `desde_do_calendario` no calendário da
base que o `Contexto` lê: 1º de janeiro do ano do primeiro pregão já gravado, para
não baixar de novo o que uma carga com `--desde` posterior deixou de fora), nos derivados (Universo a partir do ano do
último mês já calculado; gregas só dos pregões depois do último calculado) e no aviso de pregão ainda não publicado
(`pregao_ausente`): o pregão esperado é o último pregão até hoje pelo calendário (`pregao_esperado`); se a etapa
cotahist rodou sem erro e o calendário da base não chega nele, as demais fontes rodam assim mesmo (a ETTJ da ANBIMA e
as cópias datadas são do dia) e uma mensagem sai no fim, sem mudar o código de saída (a confirmar, PENDENCIAS #9):
"pregão D ainda não publicado" quando a B3 respondeu sem o arquivo (404 entre ~20h15 e ~21h45), ou "pregão D não
baixado" quando algum download do COTAHIST ficou sem resposta da B3 (rede, timeout, 5xx: não dá para saber se saiu;
`RelatoCotahist`). Com `hoje` num ano sem feriados em `config/feriados.yaml` (pregão esperado não projetável) não sai
mensagem, só um aviso no log. As fontes que se sobrescrevem relêem as janelas recentes por conta própria (cópias
datadas por dia, janelas de 60 dias do BCB), o que torna duas execuções no mesmo dia idempotentes.
"""

from __future__ import annotations

import logging
import time
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass, field
from datetime import date, datetime
from pathlib import Path
from typing import Literal

import duckdb

from mercado.config import Config
from mercado.derivados.opcoes_gregas import atualizar_gregas, carregar_gregas
from mercado.derivados.universo import carregar_universo
from mercado.fontes.b3_indices import B3IndicesFonte, carregar_indices
from mercado.fontes.b3_proventos import B3ProventosFonte, ativos_do_cotahist, carregar_proventos
from mercado.fontes.cotahist import CotahistFonte, carregar_cotahist
from mercado.fontes.cvm import carregar_anual, carregar_demonstracoes
from mercado.fontes.cvm_cadastro import CvmCadastroFonte
from mercado.fontes.cvm_demonstracoes import CvmDemonstracoesFonte
from mercado.fontes.cvm_ipe import CvmIpeFonte
from mercado.fontes.cvm_versoes import CvmVersoesFonte
from mercado.fontes.macro import FontesMacro, carregar_macro
from mercado.fontes.yahoo_conferencia import ObterAjustados
from mercado.pit.base_em import BaseEm
from mercado.problemas import Problema, Severidade
from mercado.qualidade.estado import Estado
from mercado.qualidade.execucao import ResultadoQualidade, executar_qualidade, gravar_qualidade
from mercado.raw.armazem import Armazem
from mercado.raw.http import Http, resposta_definitiva
from mercado.regras.calendario import (
    Calendario,
    CalendarioIndisponivel,
    Feriados,
    calendario_da_base,
    carregar_feriados,
)
from mercado.regras.classes import carregar_etfs
from mercado.regras.correcoes import carregar_correcoes
from mercado.tabelas.escrita import anos_gravados

log = logging.getLogger(__name__)

Modo = Literal["carregar", "atualizar"]

INICIO = date(2010, 1, 1)  # primeiro pregão da base (PRD: 2010–2011 são aquecimento do Treino de 2012)

CHECK_ANO_NAO_REGRAVADO = "ano_nao_regravado"
CHECK_FONTE_NAO_NORMALIZADA = "fonte_nao_normalizada"
CHECK_ETAPA_FALHOU = "etapa_falhou"
CHECK_VERSAO_CVM_ILEGIVEL = "versao_cvm_ilegivel"

TRECHO_MAXIMO = 500  # caracteres do erro no `trecho` de um problema
RESUMO_MAXIMO = 200  # caracteres de um erro numa linha só (progresso, CLI, exemplos de um problema)

ETAPA_COTAHIST = "cotahist"  # a etapa que publica o pregão do dia (o aviso de pregão não publicado depende dela)


@dataclass(frozen=True)
class Pedido:
    """O que a carga deve fazer: `hoje` é o dia (fuso da B3) até onde as fontes vão; `desde` None (em `atualizar`) é
    o início da base, resolvido pelo `Contexto` (`Contexto.desde`, por `desde_do_calendario`). As etapas
    (`--fontes`) são escolhidas antes, por `selecionar`, e passadas a `executar_carga`."""

    modo: Modo
    desde: date | None
    hoje: date


@dataclass
class Contexto:
    """O que as etapas compartilham: config, armazém aberto (o lock do manifesto), pedido e calendário da base.

    `desde` é o início efetivo da carga: o do pedido ou, sem ele, `desde_do_calendario` sobre o calendário da base lido
    na criação (antes de qualquer etapa; é o mesmo calendário que as etapas usam, até o COTAHIST refazê-lo)."""

    cfg: Config
    armazem: Armazem
    pedido: Pedido
    feriados: Feriados
    _calendario: Calendario | None = field(default=None, init=False, repr=False)
    desde: date = field(init=False)

    def __post_init__(self) -> None:
        self.desde = self.pedido.desde or desde_do_calendario(self.calendario_ou_none())

    def calendario_ou_none(self) -> Calendario | None:
        """O calendário dos pregões gravados (lido uma vez e guardado), ou None se a base não tem pregões."""
        if self._calendario is None:
            self._calendario = calendario_da_base(self.cfg.parquet_dir, self.feriados)
        return self._calendario

    @property
    def calendario(self) -> Calendario:
        """Calendário dos pregões gravados (refeito por `recarregar_calendario` depois do COTAHIST)."""
        cal = self.calendario_ou_none()
        if cal is None:
            raise ValueError("a base não tem pregões: a etapa cotahist precisa rodar antes")
        return cal

    def recarregar_calendario(self) -> None:
        self._calendario = None

    def ultimo_pregao(self) -> date | None:
        cal = self.calendario_ou_none()
        return None if cal is None else cal.ultimo_pregao_conhecido


@dataclass(frozen=True)
class Relato:
    """O que uma etapa fez: `resumo` (uma linha para o progresso) e os problemas que só a carga conhece."""

    resumo: str
    problemas: tuple[Problema, ...] = ()


@dataclass(frozen=True)
class RelatoCotahist(Relato):
    """O relato da etapa cotahist: `falhas_sem_resposta` conta os downloads que falharam sem resposta definitiva da B3
    (rede, timeout, 5xx); um 404 (arquivo ainda não publicado) não conta. Com alguma, não dá para dizer que o pregão
    esperado "não saiu" (`pregao_ausente`)."""

    falhas_sem_resposta: int = 0


@dataclass(frozen=True)
class Etapa:
    nome: str
    tabelas: tuple[str, ...]
    executar: Callable[[Contexto], Relato]

    @property
    def onde(self) -> str:
        return f"{self.nome}/{'+'.join(self.tabelas)}"


@dataclass(frozen=True)
class Falha:
    """Uma etapa que levantou `Exception`: `descricao` é "Tipo: mensagem"."""

    descricao: str


@dataclass(frozen=True)
class ResultadoEtapa:
    """Uma etapa rodada: o `desfecho` é o `Relato` dela ou a `Falha` (exatamente um dos dois)."""

    nome: str
    segundos: float
    desfecho: Relato | Falha

    @property
    def relato(self) -> Relato | None:
        return self.desfecho if isinstance(self.desfecho, Relato) else None

    @property
    def erro(self) -> str | None:
        return self.desfecho.descricao if isinstance(self.desfecho, Falha) else None


@dataclass
class ResultadoCarga:
    etapas: list[ResultadoEtapa] = field(default_factory=list)
    problemas: list[Problema] = field(default_factory=list)  # das etapas, inclusive as que falharam


def rodar_etapas(
    etapas: Sequence[Etapa],
    ctx: Contexto,
    *,
    progresso: Callable[[str], None] = lambda _: None,
    relogio: Callable[[], float] = time.perf_counter,
) -> ResultadoCarga:
    """Roda as etapas em ordem; uma que levanta `Exception` vira problema crítico e a carga segue."""
    resultado = ResultadoCarga()
    for i, etapa in enumerate(etapas, start=1):
        progresso(f"[{i}/{len(etapas)}] {etapa.nome}: começando")
        log.info("etapa %s: início", etapa.nome)
        inicio = relogio()
        try:
            relato = etapa.executar(ctx)
        except Exception as erro:  # noqa: BLE001 — uma fonte que falha não interrompe as outras (RF-30)
            segundos = relogio() - inicio
            log.exception("etapa %s falhou", etapa.nome)
            descricao = f"{type(erro).__name__}: {erro}"
            problema = Problema(
                Severidade.CRITICO,
                CHECK_ETAPA_FALHOU,
                etapa.onde,
                f"a etapa {etapa.nome} falhou e as tabelas dela não foram atualizadas",
                descricao[:TRECHO_MAXIMO],
            )
            resultado.etapas.append(ResultadoEtapa(etapa.nome, segundos, Falha(descricao)))
            resultado.problemas.append(problema)
            progresso(f"[{i}/{len(etapas)}] {etapa.nome}: FALHOU em {segundos:.0f} s ({descricao[:RESUMO_MAXIMO]})")
            continue
        segundos = relogio() - inicio
        resultado.etapas.append(ResultadoEtapa(etapa.nome, segundos, relato))
        resultado.problemas.extend(relato.problemas)
        log.info("etapa %s: %s (%.1f s)", etapa.nome, relato.resumo, segundos)
        progresso(f"[{i}/{len(etapas)}] {etapa.nome}: {relato.resumo} ({segundos:.0f} s)")
    return resultado


def selecionar(etapas: Sequence[Etapa], fontes: frozenset[str] | None) -> list[Etapa]:
    """As etapas pedidas em `--fontes` (todas se None), na ordem da carga; nome desconhecido é ValueError."""
    if fontes is None:
        return list(etapas)
    desconhecidas = sorted(fontes - {e.nome for e in etapas})
    if desconhecidas:
        raise ValueError(f"fontes desconhecidas: {desconhecidas} (válidas: {[e.nome for e in etapas]})")
    return [e for e in etapas if e.nome in fontes]


def pregao_esperado(cal: Calendario, hoje: date) -> date:
    """O último pregão até `hoje` pelo calendário (os passados do COTAHIST e, depois deles, dias úteis menos
    `config/feriados.yaml`): o pregão cujo COTAHIST `atualizar` espera encontrar."""
    return hoje if cal.eh_pregao(hoje) else cal.pregao_anterior(hoje)


@dataclass(frozen=True)
class PregaoAusente:
    """O pregão esperado que a base não tem depois de um `atualizar`: `falhas_sem_resposta` 0 é "ainda não publicado"
    (a B3 respondeu sem o arquivo); mais que 0 é "não baixado" (download sem resposta da B3: não dá para saber)."""

    pregao: date
    falhas_sem_resposta: int = 0

    @property
    def publicado_desconhecido(self) -> bool:
        return self.falhas_sem_resposta > 0


def pregao_ausente(pedido: Pedido, carga: ResultadoCarga, cal: Calendario | None) -> PregaoAusente | None:
    """Em `atualizar`, o pregão esperado (`pregao_esperado`) se a etapa cotahist rodou sem erro e o calendário da
    base (`cal`, depois da carga) ainda não chega nele; None nos demais casos: cotahist que falhou ou não foi pedida
    (não dá para saber se o arquivo saiu), base sem pregões (`cal` None) ou `hoje` num ano sem feriados cadastrados
    (`CalendarioIndisponivel`: só um aviso no log, para não derrubar a carga depois de gravado o estado)."""
    if pedido.modo != "atualizar" or cal is None:
        return None
    cotahist = next((e for e in carga.etapas if e.nome == ETAPA_COTAHIST), None)
    if cotahist is None or cotahist.relato is None:
        return None
    try:
        esperado = pregao_esperado(cal, pedido.hoje)
    except CalendarioIndisponivel as erro:
        log.warning("pregão esperado de %s indisponível; aviso de pregão não publicado omitido: %s", pedido.hoje, erro)
        return None
    ultimo = cal.ultimo_pregao_conhecido
    if ultimo is not None and ultimo >= esperado:
        return None
    relato = cotahist.relato
    sem_resposta = relato.falhas_sem_resposta if isinstance(relato, RelatoCotahist) else 0
    return PregaoAusente(esperado, sem_resposta)


def desde_do_calendario(cal: Calendario | None) -> date:
    """O início de `atualizar`: 1º de janeiro do ano do primeiro pregão do calendário da base (`INICIO` sem pregões).

    Ano inteiro, e não o próprio pregão, porque fontes de macro filtram por data exata (`data_ref >= desde`): uma série
    mensal datada no dia 1º perderia janeiro, e o `atualizar` deixaria de reproduzir a carga que fez a base."""
    primeiro = None if cal is None else cal.primeiro_pregao_conhecido
    return INICIO if primeiro is None else date(primeiro.year, 1, 1)


def fechar_com_qualidade(
    cfg: Config,
    carga_id: str,
    armazem: Armazem,
    carga: ResultadoCarga,
    *,
    agora: datetime,
    obter_yahoo: ObterAjustados | None,
) -> tuple[ResultadoQualidade, Estado, Path]:
    """O fim de toda carga, igual a `mercado dados qualidade`: checks + problemas da carga, relatório e estado.

    O manifesto vem do armazém aberto (no mesmo processo, `ler_manifesto` não abre o DuckDB travado). Devolve o
    resultado, o estado gravado e o caminho do relatório."""
    resultado = executar_qualidade(
        cfg,
        carga_id,
        agora=agora,
        manifesto=armazem.manifesto(),
        problemas_da_carga=carga.problemas,
        obter_yahoo=obter_yahoo,
    )
    relatorio, estado = gravar_qualidade(cfg, resultado)
    return resultado, estado, relatorio


@dataclass(frozen=True)
class FimDaCarga:
    """O que a CLI imprime de uma carga: as etapas, a qualidade (resultado, estado gravado, relatório) e o pregão
    esperado que a base não tem (`pregao_ausente`)."""

    carga: ResultadoCarga
    resultado: ResultadoQualidade
    estado: Estado
    relatorio: Path
    pregao_ausente: PregaoAusente | None


def executar_carga(
    cfg: Config,
    carga_id: str,
    pedido: Pedido,
    etapas: Sequence[Etapa],
    *,
    agora: datetime,
    obter_yahoo: ObterAjustados | None,
    progresso: Callable[[str], None] = lambda _: None,
) -> FimDaCarga:
    """Uma carga inteira: abre HTTP e armazém, roda `etapas`, fecha com a qualidade e confere o pregão do dia.

    Erros de E/S, do DuckDB ou do polars ao gravar a qualidade e o Ctrl+C sobem para quem chamou (sem estado novo)."""
    feriados = carregar_feriados()
    with Http(cfg.http) as http, Armazem(cfg, http, carga_id=carga_id) as armazem:
        ctx = Contexto(cfg, armazem, pedido, feriados)
        log.info(
            "início de '%s' (carga %s): desde=%s hoje=%s fontes=%s",
            pedido.modo,
            carga_id,
            ctx.desde,
            pedido.hoje,
            [e.nome for e in etapas],
        )
        carga = rodar_etapas(etapas, ctx, progresso=progresso)
        ausente = pregao_ausente(pedido, carga, ctx.calendario_ou_none())  # antes da qualidade: nada a levantar depois
        progresso("qualidade: checks, relatório e estado")
        resultado, estado, relatorio = fechar_com_qualidade(
            cfg, carga_id, armazem, carga, agora=agora, obter_yahoo=obter_yahoo
        )
    return FimDaCarga(carga, resultado, estado, relatorio, ausente)


# --- etapas reais ------------------------------------------------------------------------------


def _anos(anos: Sequence[int]) -> str:
    return f"{min(anos)}–{max(anos)}" if anos else "nenhum"


def _anos_nao_regravados(etapa: str, tabelas: Sequence[str], erros: Mapping[int, str]) -> tuple[Problema, ...]:
    """Um problema crítico por tabela com os anos que a carga não regravou (a partição anterior ficou)."""
    if not erros:
        return ()
    exemplos = "; ".join(f"{ano}: {motivo[:RESUMO_MAXIMO]}" for ano, motivo in sorted(erros.items())[:5])
    return tuple(
        Problema(
            Severidade.CRITICO,
            CHECK_ANO_NAO_REGRAVADO,
            f"{etapa}/{tabela}",
            f"{len(erros)} ano(s) não regravado(s) nesta carga (bruto fora do formato ou partição inválida)",
            exemplos,
            len(erros),
        )
        for tabela in tabelas
    )


def _cotahist(ctx: Contexto) -> Relato:
    fonte = CotahistFonte(ctx.armazem, feriados=ctx.feriados, etfs=carregar_etfs(), desde=ctx.desde)
    r = carregar_cotahist(fonte, ctx.cfg.parquet_dir, ctx.pedido.hoje)
    ctx.recarregar_calendario()
    sem_resposta = sum(1 for falha in r.falhas if not resposta_definitiva(falha.status_http))
    resumo = (
        f"{len(r.baixados)} baixados, {len(r.falhas)} falhas ({sem_resposta} sem resposta da B3), "
        f"anos {_anos(r.anos_gravados)}, último pregão {ctx.ultimo_pregao() or 'nenhum'}"
    )
    problemas = _anos_nao_regravados("cotahist", ("pregoes", "precos", "opcoes"), r.erros)
    return RelatoCotahist(resumo, problemas, falhas_sem_resposta=sem_resposta)


def _indices(ctx: Contexto) -> Relato:
    fonte = B3IndicesFonte(ctx.armazem, indices=ctx.cfg.b3.indices, desde=ctx.desde)
    r = carregar_indices(fonte, ctx.cfg.parquet_dir, ctx.pedido.hoje)
    resumo = f"{len(r.baixados)} baixados, {len(r.falhas)} falhas, {r.linhas} linhas, anos {_anos(r.anos_gravados)}"
    return Relato(resumo, _anos_nao_regravados("b3_indices", ("indices",), r.erros))


def _proventos(ctx: Contexto) -> Relato:
    fonte = B3ProventosFonte(
        ctx.armazem,
        ativos=ativos_do_cotahist(ctx.cfg.parquet_dir),
        calendario=ctx.calendario,
        pagina=ctx.cfg.b3.pagina_proventos,
        correcoes=carregar_correcoes(),
    )
    r = carregar_proventos(fonte, ctx.cfg.parquet_dir, ctx.pedido.hoje)
    resumo = (
        f"{len(r.baixados)} baixados, {len(r.falhas)} falhas, {r.linhas} linhas de "
        f"{len(r.diagnostico.emissores)} emissores"
    )
    return Relato(resumo, tuple(r.diagnostico.problemas()))


def _macro(ctx: Contexto) -> Relato:
    r = carregar_macro(
        FontesMacro.criar(ctx.armazem, ctx.calendario, desde=ctx.desde), ctx.cfg.parquet_dir, ctx.pedido.hoje
    )
    problemas: list[Problema] = []
    for rotulo, erro in sorted(r.erros_de_fonte.items()):
        problemas.append(
            Problema(
                Severidade.CRITICO,
                CHECK_FONTE_NAO_NORMALIZADA,
                f"{rotulo}/-",
                "fonte não normalizada nesta carga (as tabelas dela não foram regravadas)",
                erro[:TRECHO_MAXIMO],
            )
        )
    for tabela, motivo in sorted(r.tabelas_nao_regravadas.items()):
        problemas.append(
            Problema(
                Severidade.CRITICO,
                CHECK_FONTE_NAO_NORMALIZADA,
                f"macro/{tabela}",
                "tabela não regravada nesta carga",
                motivo[:TRECHO_MAXIMO],
            )
        )
    for tabela, erros in sorted(r.anos_com_erro.items()):
        problemas.extend(_anos_nao_regravados("macro", (tabela,), erros))
    linhas = sum(r.linhas.values())
    resumo = f"{len(r.baixados)} baixados, {len(r.falhas)} falhas, {linhas} linhas em {len(r.linhas)} tabelas"
    return Relato(resumo, tuple(problemas))


def _desde_incremental(ctx: Contexto, tabela: str) -> date:
    """Em `atualizar`, 1º de janeiro do último ano já gravado de `tabela` (nada gravado: `desde`); em `carregar`,
    `desde` (a carga completa refaz tudo)."""
    gravados = anos_gravados(ctx.cfg.parquet_dir, tabela)
    if ctx.pedido.modo == "carregar" or not gravados:
        return ctx.desde
    return max(ctx.desde, date(max(gravados), 1, 1))


def _universo(ctx: Contexto) -> Relato:
    cal = ctx.calendario
    r = carregar_universo(ctx.cfg, cal, _desde_incremental(ctx, "universo"), ctx.pedido.hoje)
    resumo = f"{len(r.meses)} meses calculados, {len(r.sem_janela)} sem janela"
    return Relato(resumo)


def _gregas(ctx: Contexto) -> Relato:
    cal = ctx.calendario
    if ctx.pedido.modo == "carregar":
        r = carregar_gregas(ctx.cfg, cal, ctx.desde, ctx.pedido.hoje)
    else:
        r = atualizar_gregas(ctx.cfg, cal, ctx.desde, ctx.pedido.hoje)
    calculadas = r.por_situacao.get("calculada", 0)
    return Relato(f"{r.pregoes} pregões, {r.linhas} linhas ({calculadas} com vol implícita)")


def _cvm_anual(
    etapa: str, tabela: str, classe: type[CvmCadastroFonte] | type[CvmIpeFonte]
) -> Callable[[Contexto], Relato]:
    def executar(ctx: Contexto) -> Relato:
        fonte = classe(ctx.armazem, ctx.calendario, desde=ctx.desde.year)
        r = carregar_anual(fonte, ctx.cfg.parquet_dir, ctx.pedido.hoje)
        resumo = f"{len(r.baixados)} baixados, {len(r.falhas)} falhas, {r.linhas} linhas, anos {_anos(r.anos_gravados)}"
        return Relato(resumo, _anos_nao_regravados(etapa, (tabela,), r.erros))

    return executar


def cnpjs_do_universo(cfg: Config, d: date | None) -> list[str]:
    """CNPJs das companhias que já estiveram no Universo (tickers ligados por qualquer FCA liberado até `d`), em
    ordem; vazio se a base ainda não tem Universo ou `empresas`. É a prioridade da fila das versões da CVM."""
    if d is None:
        return []
    try:
        with BaseEm(d, cfg=cfg, permitir_nao_apta=True) as base:
            df = base.sql(
                "SELECT DISTINCT e.cnpj FROM empresas_versoes e JOIN (SELECT DISTINCT ticker FROM universo) u "
                "USING (ticker) ORDER BY e.cnpj"
            )
    except duckdb.Error as erro:
        log.warning("versões da CVM sem prioridade (Universo ou empresas indisponíveis): %s", erro)
        return []
    return df["cnpj"].to_list()


def _cvm_demonstracoes(ctx: Contexto) -> Relato:
    cal = ctx.calendario
    maximo = ctx.cfg.cvm.versoes_por_carga
    csv = CvmDemonstracoesFonte(ctx.armazem, cal, desde=ctx.desde.year)
    prioritarios = cnpjs_do_universo(ctx.cfg, cal.ultimo_pregao_conhecido) if maximo else []
    versoes = CvmVersoesFonte(ctx.armazem, cal, prioritarios=prioritarios, maximo=maximo)
    r = carregar_demonstracoes(csv, versoes, ctx.cfg.parquet_dir, ctx.pedido.hoje, baixar_versoes=maximo > 0)
    problemas = list(_anos_nao_regravados("cvm_demonstracoes", ("demonstracoes", "capital"), r.erros))
    if r.versoes.erros:
        exemplos = "; ".join(f"{doc}: {motivo[:RESUMO_MAXIMO]}" for doc, motivo in sorted(r.versoes.erros.items())[:5])
        problemas.append(
            Problema(
                Severidade.ALERTA,
                CHECK_VERSAO_CVM_ILEGIVEL,
                "cvm_versoes/demonstracoes+capital",
                "documento(s) do ENET baixado(s) mas ilegível(is): a versão fica indisponível",
                exemplos,
                len(r.versoes.erros),
            )
        )
    resumo = (
        f"{len(r.baixados)} ZIPs baixados, {len(r.falhas)} falhas, {r.baixadas_versoes} versões anteriores baixadas "
        f"({len(r.falhas_versoes)} falhas; {len(prioritarios)} companhias prioritárias), {r.linhas} linhas, "
        f"anos {_anos(r.anos_gravados)}"
    )
    return Relato(resumo, tuple(problemas))


ETAPAS: tuple[Etapa, ...] = (
    Etapa(ETAPA_COTAHIST, ("pregoes", "precos", "opcoes"), _cotahist),
    Etapa("b3_indices", ("indices",), _indices),
    Etapa("b3_proventos", ("proventos",), _proventos),
    Etapa("macro", ("macro", "focus", "curva", "ettj", "ettj_svensson"), _macro),
    Etapa("universo", ("universo",), _universo),
    Etapa("gregas", ("opcoes_gregas",), _gregas),
    Etapa("cvm_cadastro", ("empresas",), _cvm_anual("cvm_cadastro", "empresas", CvmCadastroFonte)),
    Etapa("cvm_ipe", ("eventos",), _cvm_anual("cvm_ipe", "eventos", CvmIpeFonte)),
    Etapa("cvm_demonstracoes", ("demonstracoes", "capital"), _cvm_demonstracoes),
)

NOMES: tuple[str, ...] = tuple(e.nome for e in ETAPAS)
