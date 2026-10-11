"""Vol implícita e gregas por pregão das opções sobre os ativos-objeto do Universo (RF-25/26).

Para cada pregão D, `BaseEm(D)` dá tudo o que o cálculo usa, e nada depois de D:

- o Universo vigente (`objeto_opcoes`; aviso no log se não for o do mês de D) e as séries sobre esses objetos
  negociadas em D (fechamento bruto, strike PREEXE, vencimento, estilo); só as séries com pelo menos
  `gregas.negocios_minimos` negócios no pregão têm vol implícita (as demais ficam `iliquida`). Série sem negócio
  em D não tem linha em D: nada vem de outro pregão;
- o fechamento bruto do objeto no lote padrão em D (o spot);
- a taxa: o último CDI divulgado até D (o de D é divulgado depois do fechamento), anualizado na base 252
  (`regras.opcoes.taxa_do_cdi`); com mais de `gregas.cdi_defasagem_maxima` pregões (buraco em `macro`), nenhuma
  (`sem_taxa`), em vez de um CDI de meses antes;
- os proventos em dinheiro liberados até D com data-ex em (D, vencimento] (`regras.opcoes.dividendo_ate_vencimento`),
  ligados ao objeto pelo ISIN;
- dias úteis até o vencimento e até cada data-ex pelo calendário da base (`regras.opcoes`).

Modelo por série (`mercado.derivados.precificacao`): americana com provento até o vencimento -> QuantLib com
dividendos discretos (`quantlib_fd_dividendos`); as demais (europeias e americanas sem provento, que valem como
europeias) -> Black-Scholes sobre `S − VP(proventos)` (`black_scholes`). `situacao` diz por que uma série não tem vol
implícita (`tabelas.schemas.SITUACOES_GREGAS`).

Linhas liberadas no próprio pregão; `carga_id` = o da linha da opção (a mesma base gera o mesmo Parquet);
`qualidade` = a pior entre os insumos usados (a opção, o spot e o CDI, quando há; os proventos, só nas séries
precificadas; `tabelas.schemas.pior_qualidade`); `modelo` = o modelo tentado (também em `sem_solucao`, para separar
as falhas do QuantLib das do Black-Scholes). O cálculo de cada pregão é independente e roda em paralelo, um pregão
por tarefa (`gregas.processos`).
"""

from __future__ import annotations

import logging
import multiprocessing
import os
from collections.abc import Iterable, Mapping, Sequence
from concurrent.futures import ProcessPoolExecutor
from dataclasses import dataclass, field
from datetime import date, timedelta
from decimal import Decimal
from typing import Any, Required, TypedDict

import polars as pl

from mercado.config import Config, GregasConfig
from mercado.derivados.gravacao import gravar_por_ano
from mercado.derivados.precificacao import Americana, Gregas, Provento, Serie, gregas_europeias
from mercado.pit.base_em import BaseEm
from mercado.regras.ajuste import TIPOS_EM_DINHEIRO
from mercado.regras.calendario import Calendario, CalendarioIndisponivel
from mercado.regras.classes import TPMERC_LOTE
from mercado.regras.opcoes import dias_uteis_ate_vencimento, dividendo_ate_vencimento, moneyness, taxa_do_cdi
from mercado.tabelas.escrita import anos_gravados, caminho_particao
from mercado.tabelas.schemas import OPCOES_GREGAS, Modelo, Situacao, pior_qualidade

log = logging.getLogger(__name__)

FONTE = "derivados"
TABELA = "opcoes_gregas"

# Colunas de `opcoes_gregas` que vêm da precificação (por ticker); as demais vêm só dos insumos da série.
_COLUNAS_DO_CALCULO = ("vp_dividendos", "iv", "delta", "gama", "theta", "vega", "modelo", "situacao")
_SCHEMA_DO_CALCULO = pl.Schema({"ticker": pl.String(), **{c: OPCOES_GREGAS[c] for c in _COLUNAS_DO_CALCULO}})
_SCHEMA_DOS_INSUMOS = pl.Schema({c: t for c, t in OPCOES_GREGAS.items() if c not in _COLUNAS_DO_CALCULO})


@dataclass(frozen=True)
class Taxa:
    """O último CDI divulgado até D."""

    cdi: Decimal  # % ao dia (SGS 12)
    data_ref: date  # o dia a que o CDI se refere (a idade dele em D é conferida contra `gregas.cdi_defasagem_maxima`)
    qualidade: str


@dataclass(frozen=True)
class Spot:
    fechamento: Decimal
    isin: str
    qualidade: str


@dataclass(frozen=True)
class InsumosDoPregao:
    """O que `BaseEm(d)` mostra e o cálculo das gregas de d usa.

    - `opcoes`: ticker, objeto_ticker, tipo, estilo, strike, vencimento, fechamento, negocios, qualidade, carga_id;
    - `spots`: objeto -> fechamento do lote padrão em d;
    - `taxa`: o último CDI divulgado até d (None se nenhum);
    - `proventos`: isin, data_ex, valor, qualidade dos proventos em dinheiro liberados até d com data-ex depois de d.
    """

    d: date
    opcoes: pl.DataFrame
    spots: dict[str, Spot]
    taxa: Taxa | None
    proventos: pl.DataFrame


@dataclass
class ResumoGregas:
    pregoes: int = 0
    linhas: int = 0
    por_situacao: dict[str, int] = field(default_factory=dict)

    def somar(self, pregoes: Sequence[date], tabela: pl.DataFrame) -> None:
        """Acrescenta os pregões calculados e as linhas de `tabela` (por `situacao`)."""
        self.pregoes += len(pregoes)
        self.linhas += tabela.height
        for situacao, n in tabela.group_by("situacao").len().iter_rows():
            self.por_situacao[situacao] = self.por_situacao.get(situacao, 0) + n


class _LinhaDosInsumos(TypedDict):
    """As colunas de uma série que vêm só dos insumos (`_SCHEMA_DOS_INSUMOS`)."""

    data: date
    ticker: str
    objeto_ticker: str
    spot: Decimal | None  # nulo em `sem_objeto`
    du_venc: int | None  # nulo em `sem_calendario`
    taxa: float | None  # nulo em `sem_taxa`
    moneyness: float | None  # nulo em `sem_objeto`
    publicado_em: date
    liberado_em: date
    qualidade: str
    fonte: str
    carga_id: str


class _LinhaDoCalculo(TypedDict, total=False):
    """As colunas da precificação de uma série (`_COLUNAS_DO_CALCULO`); as ausentes ficam nulas."""

    ticker: Required[str]
    situacao: Required[Situacao]
    vp_dividendos: float  # só nas séries precificadas
    modelo: Modelo  # o modelo tentado (calculada ou sem_solucao)
    iv: float  # vol implícita e gregas: só nas calculadas
    delta: float
    gama: float
    theta: float
    vega: float


@dataclass(frozen=True)
class _Provento:
    data_ex: date
    valor: Decimal
    qualidade: str


@dataclass(frozen=True)
class _Precificavel:
    """Uma série pronta para precificar e a qualidade dos proventos que ela usa."""

    serie: Serie
    qualidades_proventos: tuple[str, ...]


def ler_insumos(base: BaseEm) -> InsumosDoPregao:
    """Os insumos das gregas do pregão `base.d` (sem objetos no Universo vigente, nenhuma série)."""
    d = base.d
    universo = base.universo()
    meses = universo["mes"].unique().to_list()
    if meses != [d.replace(day=1)]:
        log.warning("gregas de %s com o Universo de %s: o do mês de %s não está gravado", d, meses or "nenhum mês", d)
    objetos = universo.filter(pl.col("objeto_opcoes"))["ticker"].to_list()
    opcoes = base.sql(
        "SELECT ticker, objeto_ticker, tipo, estilo, strike, vencimento, fechamento, negocios, qualidade::VARCHAR AS "
        "qualidade, carga_id FROM opcoes WHERE data = ? AND list_contains(?::VARCHAR[], objeto_ticker) "
        "ORDER BY ticker",
        [d, objetos],
    )
    spots = {
        ticker: Spot(fechamento, isin, qualidade)
        for ticker, isin, fechamento, qualidade in base.sql(
            "SELECT ticker, isin, fechamento, qualidade::VARCHAR FROM precos "
            "WHERE data = ? AND tpmerc = ? AND list_contains(?::VARCHAR[], ticker)",
            [d, TPMERC_LOTE, objetos],
        ).iter_rows()
    }
    cdi = base.sql(
        "SELECT valor, data_ref, qualidade::VARCHAR FROM macro WHERE serie = ? ORDER BY data_ref DESC LIMIT 1", ["cdi"]
    )
    taxa = Taxa(*cdi.row(0)) if cdi.height else None
    proventos = base.sql(
        "SELECT isin, data_ex, valor, qualidade::VARCHAR AS qualidade FROM proventos "
        "WHERE list_contains(?::VARCHAR[], tipo) AND list_contains(?::VARCHAR[], isin) AND data_ex > ? "
        "AND valor IS NOT NULL ORDER BY isin, data_ex",
        [list(TIPOS_EM_DINHEIRO), [s.isin for s in spots.values()], d],
    )
    return InsumosDoPregao(d, opcoes, spots, taxa, proventos)


def calcular_gregas(insumos: InsumosDoPregao, cal: Calendario, params: GregasConfig) -> pl.DataFrame:
    """As linhas de `opcoes_gregas` do pregão (schema `OPCOES_GREGAS`), uma por série de `insumos.opcoes`, na ordem
    delas: as colunas dos insumos de cada série, e as da precificação juntadas pelo ticker."""
    d = insumos.d
    taxa = _taxa_vigente(insumos.taxa, d, cal, params)
    ao_ano = None if taxa is None else taxa_do_cdi(taxa.cdi)
    du_por_vencimento = {v: _dias_uteis(d, v, cal) for v in insumos.opcoes["vencimento"].unique().to_list()}
    proventos_por_isin: dict[str, list[_Provento]] = {}
    for isin, data_ex, valor, qualidade in insumos.proventos.iter_rows():
        proventos_por_isin.setdefault(isin, []).append(_Provento(data_ex, valor, qualidade))

    dos_insumos: list[_LinhaDosInsumos] = []
    do_calculo: list[_LinhaDoCalculo] = []
    europeias: list[tuple[str, Serie, float]] = []
    for opcao in insumos.opcoes.iter_rows(named=True):
        ticker = opcao["ticker"]
        spot = insumos.spots.get(opcao["objeto_ticker"])
        du = du_por_vencimento[opcao["vencimento"]]
        proventos = [] if spot is None else proventos_por_isin.get(spot.isin, [])
        preparo = _preparar(opcao, spot, du, ao_ano, proventos, d=d, cal=cal, params=params)
        usados = (opcao["qualidade"], *(x.qualidade for x in (spot, taxa) if x is not None))
        if isinstance(preparo, str):
            do_calculo.append({"ticker": ticker, "situacao": preparo})
        else:
            usados = (*usados, *preparo.qualidades_proventos)
            serie, preco = preparo.serie, float(opcao["fechamento"])
            if opcao["estilo"] == "americana" and serie.proventos:
                americana = Americana(serie, passos_tempo=params.passos_tempo, passos_preco=params.passos_preco)
                do_calculo.append(_colunas_do_calculo(ticker, serie, americana.gregas(preco), "quantlib_fd_dividendos"))
            else:
                europeias.append((ticker, serie, preco))
        dos_insumos.append(
            {
                "data": d,
                "ticker": ticker,
                "objeto_ticker": opcao["objeto_ticker"],
                "spot": None if spot is None else spot.fechamento,
                "du_venc": du,
                "taxa": ao_ano,
                "moneyness": None if spot is None else moneyness(opcao["strike"], spot.fechamento),
                "publicado_em": d,
                "liberado_em": d,
                "qualidade": pior_qualidade(usados),
                "fonte": FONTE,
                "carga_id": opcao["carga_id"],
            }
        )
    resultados = gregas_europeias([p for _, _, p in europeias], [s for _, s, _ in europeias])
    for (ticker, serie, _), gregas in zip(europeias, resultados, strict=True):
        do_calculo.append(_colunas_do_calculo(ticker, serie, gregas, "black_scholes"))
    return (
        _quadro(dos_insumos, _SCHEMA_DOS_INSUMOS)
        .join(_quadro(do_calculo, _SCHEMA_DO_CALCULO), on="ticker", how="left", maintain_order="left")
        .select(OPCOES_GREGAS.names())
    )


def _quadro(linhas: Sequence[Mapping[str, object]], schema: pl.Schema) -> pl.DataFrame:
    """As linhas no `schema`; valor fora de um `pl.Enum` é erro (construído direto no Enum, ele viraria nulo)."""
    como_texto = {c: pl.String() if isinstance(t, pl.Enum) else t for c, t in schema.items()}
    return pl.DataFrame(linhas, schema=como_texto).cast(schema)


def _taxa_vigente(taxa: Taxa | None, d: date, cal: Calendario, params: GregasConfig) -> Taxa | None:
    """O CDI usado em d: o último divulgado, se não tiver mais de `cdi_defasagem_maxima` pregões até d (None =
    `sem_taxa`). CDI anterior ao primeiro pregão conhecido conta a idade a partir dele (o mínimo que ela pode ter)."""
    if taxa is None:
        return None
    primeiro = cal.primeiro_pregao_conhecido
    inicio = taxa.data_ref if primeiro is None else max(taxa.data_ref, primeiro)
    return taxa if cal.dias_uteis(inicio, d) <= params.cdi_defasagem_maxima else None


def _dias_uteis(d: date, vencimento: date, cal: Calendario) -> int | None:
    try:
        return dias_uteis_ate_vencimento(d, vencimento, cal)
    except CalendarioIndisponivel:
        return None


def _preparar(
    opcao: dict[str, Any],
    spot: Spot | None,
    du: int | None,
    taxa: float | None,
    proventos: Iterable[_Provento],
    *,
    d: date,
    cal: Calendario,
    params: GregasConfig,
) -> _Precificavel | Situacao:
    """A série pronta para precificar, com os proventos até o vencimento, ou por que ela não tem vol implícita sem
    nem tentar."""
    if opcao["negocios"] < params.negocios_minimos:
        return "iliquida"
    if du is None:
        return "sem_calendario"
    if du == 0:
        return "no_vencimento"
    if spot is None:
        return "sem_objeto"
    if taxa is None:
        return "sem_taxa"
    usados = [p for p in proventos if dividendo_ate_vencimento(d, p.data_ex, opcao["vencimento"])]
    serie = Serie(
        tipo=opcao["tipo"],
        spot=float(spot.fechamento),
        strike=float(opcao["strike"]),
        du=du,
        taxa=taxa,
        proventos=_proventos_da_serie(d, usados, cal),
    )
    return _Precificavel(serie, tuple(p.qualidade for p in usados))


def _proventos_da_serie(d: date, usados: Iterable[_Provento], cal: Calendario) -> tuple[Provento, ...]:
    """Proventos somados por data-ex, com os dias úteis de d até cada data-ex."""
    por_data: dict[date, Decimal] = {}
    for p in usados:
        por_data[p.data_ex] = por_data.get(p.data_ex, Decimal(0)) + p.valor
    return tuple(Provento(cal.dias_uteis(d, data_ex), float(v)) for data_ex, v in sorted(por_data.items()) if v > 0)


def _colunas_do_calculo(ticker: str, serie: Serie, gregas: Gregas | None, modelo: Modelo) -> _LinhaDoCalculo:
    """As colunas da precificação de uma série pelo `modelo` (`sem_solucao` se o preço não tem vol implícita)."""
    if gregas is None:
        return {"ticker": ticker, "vp_dividendos": serie.vp_proventos, "modelo": modelo, "situacao": "sem_solucao"}
    return {
        "ticker": ticker,
        "vp_dividendos": serie.vp_proventos,
        "iv": gregas.iv,
        "delta": gregas.delta,
        "gama": gregas.gama,
        "theta": gregas.theta,
        "vega": gregas.vega,
        "modelo": modelo,
        "situacao": "calculada",
    }


def gregas_do_pregao(cfg: Config, cal: Calendario, d: date) -> pl.DataFrame:
    """As gregas de `d` a partir de `BaseEm(d)` (a base ainda pode não estar apta: os derivados vêm antes da
    qualidade na carga)."""
    with BaseEm(d, cfg=cfg, permitir_nao_apta=True) as base:
        insumos = ler_insumos(base)
    return calcular_gregas(insumos, cal, cfg.gregas)


def _silenciar_base_nao_apta() -> None:
    """Nos processos filhos, o aviso de base não apta de cada `BaseEm(d)` repetiria uma vez por pregão."""
    logging.getLogger("mercado.pit.base_em").setLevel(logging.ERROR)


def calcular_pregoes(cfg: Config, cal: Calendario, pregoes: Sequence[date]) -> pl.DataFrame:
    """As gregas de vários pregões, um pregão por tarefa em `gregas.processos` processos (1 = sem processos filhos)."""
    processos = cfg.gregas.processos or os.cpu_count() or 1
    if processos == 1 or len(pregoes) <= 1:
        partes = [gregas_do_pregao(cfg, cal, d) for d in pregoes]
    else:
        # "spawn": o polars usa threads, e um fork com threads ativas pode travar o filho.
        contexto = multiprocessing.get_context("spawn")
        with ProcessPoolExecutor(processos, mp_context=contexto, initializer=_silenciar_base_nao_apta) as pool:
            tarefas = max(1, len(pregoes) // (4 * processos))
            partes = list(
                pool.map(gregas_do_pregao, [cfg] * len(pregoes), [cal] * len(pregoes), pregoes, chunksize=tarefas)
            )
    return pl.concat(partes) if partes else pl.DataFrame(schema=OPCOES_GREGAS)


def _gravar_gregas(
    cfg: Config, cal: Calendario, pregoes_por_ano: Mapping[int, Sequence[date]], *, preservar_resto_do_ano: bool
) -> ResumoGregas:
    """Calcula as gregas dos pregões de cada ano de `pregoes_por_ano` e regrava a partição do ano
    (`gravar_por_ano`). Com `preservar_resto_do_ano`, as linhas já gravadas dos outros pregões do ano ficam."""
    resumo = ResumoGregas()

    def calcular_ano(ano: int) -> pl.DataFrame:
        pregoes = pregoes_por_ano[ano]
        novas = calcular_pregoes(cfg, cal, pregoes)
        resumo.somar(pregoes, novas)
        caminho = caminho_particao(cfg.parquet_dir, TABELA, ano)
        if not preservar_resto_do_ano or not caminho.is_file():
            return novas
        antigas = pl.read_parquet(caminho).select(OPCOES_GREGAS.names()).cast(OPCOES_GREGAS)
        return pl.concat([antigas.filter(~pl.col("data").is_in(pregoes)), novas])

    gravar_por_ano(cfg, TABELA, sorted(pregoes_por_ano), calcular_ano)
    return resumo


def _pregoes_conhecidos(cal: Calendario) -> tuple[date, date]:
    primeiro, ultimo = cal.primeiro_pregao_conhecido, cal.ultimo_pregao_conhecido
    if primeiro is None or ultimo is None:
        raise ValueError("calendário sem pregões: carregue o COTAHIST antes das gregas")
    return primeiro, ultimo


def carregar_gregas(cfg: Config, cal: Calendario, desde: date, ate: date) -> ResumoGregas:
    """Calcula e grava as gregas dos pregões dos anos de `desde` a `ate` (a partição é o ano inteiro: o ano de
    `desde` é refeito desde janeiro), até `ate` (só pregões já ocorridos). O Universo desses meses precisa estar
    gravado antes."""
    primeiro, ultimo = _pregoes_conhecidos(cal)
    pregoes_por_ano = {
        ano: cal.pregoes_entre(max(date(ano, 1, 1), primeiro), min(date(ano, 12, 31), ate, ultimo))
        for ano in range(desde.year, ate.year + 1)
    }
    return _gravar_gregas(cfg, cal, pregoes_por_ano, preservar_resto_do_ano=False)


def ultimo_pregao_com_gregas(cfg: Config) -> date | None:
    """O pregão mais recente já gravado em `opcoes_gregas` (lê a partição do último ano: é o escritor que confere o
    que já escreveu, não um consumidor da base)."""
    for ano in sorted(anos_gravados(cfg.parquet_dir, TABELA), reverse=True):
        caminho = caminho_particao(cfg.parquet_dir, TABELA, ano)
        maximo: date | None = pl.scan_parquet(caminho).select(pl.col("data").max()).collect().item()
        if maximo is not None:
            return maximo
    return None


def atualizar_gregas(cfg: Config, cal: Calendario, desde: date, ate: date) -> ResumoGregas:
    """Modo incremental (`mercado dados atualizar`): calcula só os pregões depois do último já gravado (ou desde
    `desde`, se nada foi gravado) até `ate` e os junta às linhas da partição do ano. Como as gregas de D dependem só de
    `BaseEm(D)`, o resultado é o mesmo da carga completa (`carregar_gregas`) dos mesmos pregões; nada a calcular não
    regrava nada."""
    primeiro, ultimo = _pregoes_conhecidos(cal)
    gravado = ultimo_pregao_com_gregas(cfg)
    inicio = max(desde, primeiro) if gravado is None else max(desde, primeiro, gravado + timedelta(days=1))
    pregoes_por_ano: dict[int, list[date]] = {}
    for d in cal.pregoes_entre(inicio, min(ate, ultimo)):
        pregoes_por_ano.setdefault(d.year, []).append(d)
    return _gravar_gregas(cfg, cal, pregoes_por_ano, preservar_resto_do_ano=True)
