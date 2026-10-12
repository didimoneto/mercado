"""Leitura de `BaseEm(D)` para o Snapshot: tudo o que o gerador mostra, por domínio, sem formatar nada.

`ler(base, d, conta)` devolve os `Dados` do Snapshot de D, montados por leitores menores:

- `ler_selecao`: quem entra (Universo de ações/ETFs ranqueado, objetos de opções e os ativos com detalhe, que somam
  as posições abertas da Conta);
- `ler_mercado`: preços ajustados por proventos até D, técnicos (inclusive do IBOV), indicadores fundamentalistas e
  cadastro das companhias;
- `ler_agenda`: Eventos (IPE) recentes das companhias do Universo e da carteira, proventos recentes e anunciados e
  os próximos vencimentos de opções de **qualquer tipo** (semanais inclusive, sem filtro de moneyness: a agenda do
  que vence; a cadeia de `ler_opcoes` só mostra vencimentos mensais e é outra pergunta);
- `ler_macro`: séries macro, Focus (último e `DIAS_FOCUS_ANTERIOR` dias antes) e a curva do Tesouro;
- `ler_opcoes`: para cada objeto de opções, uma leitura de `BaseEm.opcoes` (com as gregas do pregão) desde
  `opcoes.PREGOES_HISTORICO_IV` pregões antes, dividida em polars nas séries negociadas nos últimos
  `opcoes.PREGOES_NEGOCIO_OPCOES` pregões com vencimento depois de D e nas vols calculadas perto do dinheiro da
  janela inteira; mais o fechamento bruto do objeto, os proventos em dinheiro anunciados e a volatilidade histórica
  dos técnicos; a análise (filtro e volatilidade) é de `snapshot.opcoes`.

Toda leitura é da `base` (que só vê o liberado até D) e nada vem do relógio do sistema. `pregoes_ate(base)` é a
lista de pregões da base até D (o último precisa ser D: a Data de decisão é o fechamento de um pregão). Os
auxiliares de célula dos renderizadores ficam em `snapshot.celulas`, as tabelas compartilhadas em `snapshot.tabelas`.
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass
from datetime import date, timedelta
from decimal import Decimal

import polars as pl

from mercado.pit.base_em import BaseEm
from mercado.regras import opcoes as regras_opcoes
from mercado.regras.ajuste import TIPOS_EM_DINHEIRO
from mercado.regras.calendario import DataNaoEPregao
from mercado.snapshot import opcoes as op
from mercado.snapshot.conta import ContaView
from mercado.snapshot.tecnicos import PREGOES_DE_HISTORICO, calcular_tecnicos, tecnicos_da_serie

PREGOES_EVENTOS = 21
"""Janela dos Eventos (IPE) de `eventos.md`, em pregões até D."""
VENCIMENTOS_POR_OBJETO = 3
DIAS_PROVENTOS_RECENTES = 365
"""Proventos com data-com nesta janela (dias corridos até D) entram, além dos anunciados (alguma data depois de D)."""
DIAS_FOCUS_ANTERIOR = 28
"""O Focus de comparação é a última coleta até 4 semanas antes da mais recente."""
MESES_IPCA_12M = 12
SERIES_MACRO_SNAPSHOT = ("cdi", "selic_meta", "ipca", "ptax_venda", "pib_var_trimestral", "desemprego_movel")
TITULOS_CURVA = ("Tesouro Prefixado", "Tesouro IPCA+")
CATEGORIAS_EVENTOS_IGNORADAS = ("Valores Mobiliários negociados e detidos",)
"""Formulários mensais de posição de administradores: volume alto, quase nada para a Decisão."""


@dataclass(frozen=True)
class Selecao:
    """Quem entra no Snapshot."""

    acoes: tuple[str, ...]
    """O Universo de ações/ETFs, na ordem do ranking (volume financeiro médio)."""
    objetos: tuple[str, ...]
    """Os objetos de opções, na ordem do ranking das opções."""
    ativos: tuple[str, ...]
    """Os ativos com `ativos/<TICKER>.md` (Universo, objetos e posições abertas), em ordem alfabética."""


@dataclass(frozen=True)
class Mercado:
    precos: pl.DataFrame
    """Preços diários dos `ativos`, ajustados por proventos até D, desde `PREGOES_DE_HISTORICO` pregões antes."""
    tecnicos: pl.DataFrame
    """`tecnicos.SCHEMA_TECNICOS`, uma linha por ativo com preço."""
    tecnicos_ibov: dict[str, object] | None
    """`tecnicos.tecnicos_da_serie` do IBOV (nulo sem IBOV até D)."""
    indicadores: pl.DataFrame
    empresas: pl.DataFrame
    """Uma linha por ticker: `ticker`, `cnpj`, `denominacao`, `setor`."""

    def setores(self) -> dict[str, object]:
        return {str(r["ticker"]): r["setor"] for r in self.empresas.iter_rows(named=True)}


@dataclass(frozen=True)
class Agenda:
    eventos: pl.DataFrame
    """Eventos (IPE) dos últimos `PREGOES_EVENTOS` pregões, das companhias dos `ativos`, os mais recentes primeiro."""
    proventos: pl.DataFrame
    """Proventos dos `ativos` com data-com nos últimos `DIAS_PROVENTOS_RECENTES` dias ou alguma data depois de D."""
    vencimentos: pl.DataFrame
    """Os próximos `VENCIMENTOS_POR_OBJETO` vencimentos (depois de D) de cada objeto com séries negociadas nos últimos
    `opcoes.PREGOES_NEGOCIO_OPCOES` pregões, de qualquer tipo (semanais inclusive; coluna `mensal` pela
    `regras.opcoes.eh_vencimento_mensal_aproximado`)."""


@dataclass(frozen=True)
class Macro:
    series: pl.DataFrame
    focus: pl.DataFrame
    focus_anterior: pl.DataFrame
    curva: pl.DataFrame
    data_curva: date | None

    def ultimos(self, serie: str, n: int) -> list[tuple[date, Decimal]]:
        """Os últimos `n` pontos de `serie` (referência, valor), em ordem cronológica."""
        linhas = self.series.filter(pl.col("serie") == serie).sort("data_ref").tail(n)
        return list(zip(linhas["data_ref"].to_list(), linhas["valor"].to_list(), strict=True))

    def ipca_12m(self) -> tuple[date, float] | None:
        """O IPCA acumulado nos últimos 12 meses divulgados (referência do último, fração), ou nulo com menos."""
        ultimos = self.ultimos("ipca", MESES_IPCA_12M)
        if len(ultimos) < MESES_IPCA_12M:
            return None
        acumulado = 1.0
        for _, valor in ultimos:
            acumulado *= 1 + float(valor) / 100
        return ultimos[-1][0], acumulado - 1


@dataclass(frozen=True)
class Dados:
    d: date
    pregoes: tuple[date, ...]
    selecao: Selecao
    mercado: Mercado
    agenda: Agenda
    macro: Macro
    opcoes: dict[str, op.OpcoesObjeto]
    """A análise das opções de cada objeto (`selecao.objetos`, na mesma ordem)."""


# --- auxiliares ----------------------------------------------------------------------------------------------------


def pregoes_ate(base: BaseEm) -> tuple[date, ...]:
    """Os pregões da base até D, em ordem."""
    return tuple(base.sql("SELECT data FROM pregoes ORDER BY data")["data"].to_list())


def inicio_janela(pregoes: Sequence[date], n: int) -> date:
    """O primeiro dos últimos `n` pregões (o primeiro pregão se houver menos)."""
    return pregoes[max(0, len(pregoes) - n)]


# --- leitores ------------------------------------------------------------------------------------------------------


def ler_selecao(base: BaseEm, conta: ContaView) -> Selecao:
    universo = base.universo()
    acoes = tuple(universo.filter(pl.col("acoes_etfs")).sort("posicao", "ticker")["ticker"].to_list())
    objetos = tuple(
        universo.filter(pl.col("objeto_opcoes")).sort("posicao_opcoes", "ticker", nulls_last=True)["ticker"].to_list()
    )
    ativos = tuple(sorted(set(acoes) | set(objetos) | {p.ativo for p in conta.posicoes}))
    return Selecao(acoes=acoes, objetos=objetos, ativos=ativos)


def ler_mercado(base: BaseEm, d: date, pregoes: Sequence[date], selecao: Selecao) -> Mercado:
    desde = inicio_janela(pregoes, PREGOES_DE_HISTORICO)
    precos = base.precos(list(selecao.ativos), desde=desde, ajustado=True)
    ibov = base.sql(
        "SELECT data, valor FROM indices WHERE indice = 'IBOV' AND data >= ? ORDER BY data", [desde]
    ).with_columns(pl.col("valor").cast(pl.Float64))
    empresas = base.sql("SELECT ticker, cnpj, denominacao, setor FROM empresas ORDER BY ticker, cnpj").unique(
        "ticker", keep="first", maintain_order=True
    )
    return Mercado(
        precos=precos,
        tecnicos=calcular_tecnicos(precos, ibov, d),
        tecnicos_ibov=tecnicos_da_serie(ibov, d),
        indicadores=base.indicadores(list(selecao.ativos)),
        empresas=empresas,
    )


def ler_agenda(base: BaseEm, d: date, pregoes: Sequence[date], selecao: Selecao, empresas: pl.DataFrame) -> Agenda:
    ativos = list(selecao.ativos)
    inicio_proventos = d - timedelta(days=DIAS_PROVENTOS_RECENTES)
    proventos = (
        base.proventos(ativos)
        .filter((pl.col("data_com") >= inicio_proventos) | (pl.col("data_ex") > d) | (pl.col("data_pagamento") > d))
        .sort("ticker", "data_com", "tipo", "parcela")
    )
    cnpjs = empresas.filter(pl.col("ticker").is_in(ativos)).select("ticker", "cnpj")
    eventos = (
        base.eventos(desde=inicio_janela(pregoes, PREGOES_EVENTOS))
        .filter(~pl.col("categoria").is_in(list(CATEGORIAS_EVENTOS_IGNORADAS)))
        .join(cnpjs.group_by("cnpj").agg(pl.col("ticker").sort().first()), on="cnpj", how="inner")
        .sort(["data_entrega", "ticker", "num_protocolo"], descending=[True, False, False])
    )
    vencimentos = base.sql(
        "SELECT objeto_ticker AS objeto, vencimento, count(DISTINCT ticker) AS series FROM opcoes "
        "WHERE list_contains(?::VARCHAR[], objeto_ticker) AND data >= ? AND vencimento > ? "
        "GROUP BY objeto_ticker, vencimento "
        "QUALIFY row_number() OVER (PARTITION BY objeto_ticker ORDER BY vencimento) <= ? "
        "ORDER BY objeto_ticker, vencimento",
        [list(selecao.objetos), inicio_janela(pregoes, op.PREGOES_NEGOCIO_OPCOES), d, VENCIMENTOS_POR_OBJETO],
    ).with_columns(  # até len(objetos) × VENCIMENTOS_POR_OBJETO linhas: a regra em Python por linha é barata
        pl.col("vencimento")
        .map_elements(regras_opcoes.eh_vencimento_mensal_aproximado, return_dtype=pl.Boolean)
        .alias("mensal")
    )
    return Agenda(eventos=eventos, proventos=proventos, vencimentos=vencimentos)


def ler_macro(base: BaseEm) -> Macro:
    focus = base.sql("SELECT * FROM focus WHERE data_coleta = (SELECT max(data_coleta) FROM focus)")
    focus_anterior = pl.DataFrame()
    if not focus.is_empty():
        coleta = focus["data_coleta"][0]
        focus_anterior = base.sql(
            "SELECT * FROM focus WHERE data_coleta = (SELECT max(data_coleta) FROM focus WHERE data_coleta <= ?)",
            [coleta - timedelta(days=DIAS_FOCUS_ANTERIOR)],
        )
    curva = base.sql(
        "SELECT data, titulo, vencimento, taxa_compra FROM curva WHERE data = (SELECT max(data) FROM curva) "
        "AND list_contains(?::VARCHAR[], titulo) ORDER BY titulo, vencimento",
        [list(TITULOS_CURVA)],
    )
    return Macro(
        series=base.macro(list(SERIES_MACRO_SNAPSHOT)),
        focus=focus,
        focus_anterior=focus_anterior,
        curva=curva,
        data_curva=curva["data"][0] if not curva.is_empty() else None,
    )


def _cadeia_lida(
    base: BaseEm, d: date, pregoes: Sequence[date], objeto: str, vols: tuple[float | None, float | None]
) -> op.CadeiaLida:
    inicio = inicio_janela(pregoes, op.PREGOES_NEGOCIO_OPCOES)
    spot = base.precos([objeto], desde=inicio).sort("data").tail(1)
    proventos = base.proventos([objeto]).filter(
        pl.col("tipo").is_in(list(TIPOS_EM_DINHEIRO))
        & ((pl.col("data_ex") > d) | (pl.col("data_ex").is_null() & (pl.col("data_com") >= d)))
    )
    opcoes = base.opcoes(objeto, desde=inicio_janela(pregoes, op.PREGOES_HISTORICO_IV))
    linhas = opcoes.filter((pl.col("data") >= inicio) & (pl.col("vencimento") > d))
    historico = opcoes.filter(
        (pl.col("situacao") == op.SITUACAO_CALCULADA)
        & pl.col("iv").is_not_null()
        & pl.col("moneyness").is_between(op.MONEYNESS_MINIMO, op.MONEYNESS_MAXIMO, closed="both")
    )
    return op.CadeiaLida(
        objeto=objeto,
        spot=spot["fechamento"][0] if spot.height else None,
        data_spot=spot["data"][0] if spot.height else None,
        linhas=linhas.select(op.SCHEMA_LINHAS.names()).cast(op.SCHEMA_LINHAS),
        historico=historico.select(op.SCHEMA_HISTORICO.names()).cast(op.SCHEMA_HISTORICO),
        proventos=proventos.select(op.SCHEMA_PROVENTOS.names()).cast(op.SCHEMA_PROVENTOS),
        vol21=vols[0],
        vol63=vols[1],
    )


def ler_opcoes(
    base: BaseEm, d: date, pregoes: Sequence[date], selecao: Selecao, tecnicos: pl.DataFrame
) -> dict[str, op.OpcoesObjeto]:
    """A análise das opções (`snapshot.opcoes.analisar`) de cada objeto de `selecao.objetos`, na mesma ordem, com a
    volatilidade histórica de `tecnicos` (`tecnicos.SCHEMA_TECNICOS`)."""
    vols = {r["ticker"]: (r["vol21"], r["vol63"]) for r in tecnicos.iter_rows(named=True)}
    return {
        obj: op.analisar(_cadeia_lida(base, d, pregoes, obj, vols.get(obj, (None, None))), d, pregoes)
        for obj in selecao.objetos
    }


def ler(base: BaseEm, d: date, conta: ContaView) -> Dados:
    """Os `Dados` do Snapshot de `d` (`DataNaoEPregao` se `d` não é o último pregão da base)."""
    pregoes = pregoes_ate(base)
    if not pregoes or pregoes[-1] != d:
        raise DataNaoEPregao(f"{d.isoformat()} não é pregão da base: a Data de decisão é o fechamento de um pregão")
    selecao = ler_selecao(base, conta)
    mercado = ler_mercado(base, d, pregoes, selecao)
    return Dados(
        d=d,
        pregoes=pregoes,
        selecao=selecao,
        mercado=mercado,
        agenda=ler_agenda(base, d, pregoes, selecao, mercado.empresas),
        macro=ler_macro(base),
        opcoes=ler_opcoes(base, d, pregoes, selecao, mercado.tecnicos),
    )
