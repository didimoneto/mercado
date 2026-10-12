"""Opções no Snapshot (RF-03; techspec `snapshot/opcoes.py`): a cadeia filtrada de cada objeto de opções do
Universo e o resumo de volatilidade, em funções puras sobre os quadros que `snapshot.leitura.ler_opcoes` lê de
`BaseEm(D)` (`CadeiaLida`). A renderização fica em `snapshot.opcoes_md`.

**Filtro da cadeia** (`filtrar_cadeia`):

- liquidez: a série negociou em pelo menos um dos últimos `PREGOES_NEGOCIO_OPCOES` pregões até D (inclusive). Preço,
  vol implícita e gregas mostrados são os do último pregão com negócio da série (`pregoes_sem_negocio` diz há quantos
  pregões foi; 0 = em D);
- prazo: vencimento depois de D, só vencimentos **mensais** pela regra de mercado sem calendário
  (`regras.opcoes.eh_vencimento_mensal_aproximado`: perto do vencimento nominal do mês, ou a exceção de carnaval da
  B3; as semanais, que só existem desde 2024, ficam de fora, inclusive as que sobram no mês depois do mensal): os
  `VENCIMENTOS_PROXIMOS` mais próximos e o primeiro trimestral (`regras.opcoes.eh_vencimento_trimestral`) depois
  deles (`escolher_vencimentos`);
- moneyness (`regras.opcoes.expr_moneyness`): strike / fechamento bruto do objeto no último pregão com negócio da
  janela entre `MONEYNESS_MINIMO` e `MONEYNESS_MAXIMO` (inclusive). Os vencimentos são escolhidos entre as séries que
  passam na liquidez e no moneyness (todo vencimento mostrado tem séries).

**Pregões até o vencimento**: `du_venc` de `opcoes_gregas` (pregões depois do pregão do cálculo até o vencimento, com
o calendário da B3) menos os pregões entre o último negócio da série e D. O Snapshot não projeta pregões futuros.

**Resumo de volatilidade** (só séries com situação `calculada` em D, de todos os strikes do vencimento):

- IV ATM do vencimento (`iv_atm`): a média das vols implícitas (call e put) do strike mais próximo do fechamento;
- skew 25Δ (`skew_25d`): IV da put de delta mais próximo de −0,25 menos IV da call de delta mais próximo de +0,25,
  em pontos percentuais; nulo se alguma das duas fica a mais de `TOLERANCIA_DELTA` do alvo;
- estrutura a termo: a IV ATM de cada vencimento mostrado;
- IV de referência (`iv_referencia_diaria`): a IV ATM do primeiro vencimento mensal com pelo menos
  `PREGOES_MINIMOS_REFERENCIA` pregões até ele, em cada pregão dos últimos `PREGOES_HISTORICO_IV`; a de D comparada
  com a janela inteira, **D incluído**, pelo percentil (`percentil`: fração dos pregões da janela com IV de
  referência ≤ a de D; por isso nunca é 0), só com pelo menos `MINIMO_PREGOES_PERCENTIL` pregões; mínima, mediana e
  máxima também são da janela com D;
- volatilidade histórica do objeto (21 e 63 pregões, dos técnicos do Snapshot), para comparar com as implícitas;
- proventos em dinheiro anunciados até D com data-ex depois de D e até o último vencimento mostrado.

Tudo determinístico: ordenações com chave completa, nada do relógio do sistema.
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass
from datetime import date
from decimal import Decimal

import polars as pl

from mercado.regras import opcoes as regras_opcoes

PREGOES_NEGOCIO_OPCOES = 5
"""Séries de opções negociadas nesta janela (pregões até D) entram na cadeia e nos vencimentos de `eventos.md`."""
VENCIMENTOS_PROXIMOS = 2
MONEYNESS_MINIMO = 0.8
MONEYNESS_MAXIMO = 1.2
PREGOES_HISTORICO_IV = 252
PREGOES_MINIMOS_REFERENCIA = 10
"""O vencimento da IV de referência tem pelo menos estes pregões até ele (evita a semana do vencimento)."""
MINIMO_PREGOES_PERCENTIL = 21
DELTA_SKEW = 0.25
TOLERANCIA_DELTA = 0.10
SITUACAO_CALCULADA = "calculada"

SCHEMA_LINHAS = pl.Schema(
    {
        "data": pl.Date(),
        "ticker": pl.String(),
        "tipo": pl.String(),
        "estilo": pl.String(),
        "strike": pl.Float64(),
        "vencimento": pl.Date(),
        "fechamento": pl.Float64(),
        "negocios": pl.Int64(),
        "du_venc": pl.Int32(),
        "iv": pl.Float64(),
        "delta": pl.Float64(),
        "gama": pl.Float64(),
        "theta": pl.Float64(),
        "vega": pl.Float64(),
        "situacao": pl.String(),
    }
)
"""As linhas de `opcoes` (com as colunas de `opcoes_gregas` do mesmo pregão, nulas sem cálculo) lidas para a cadeia."""

SCHEMA_HISTORICO = pl.Schema(
    {
        "data": pl.Date(),
        "ticker": pl.String(),
        "vencimento": pl.Date(),
        "strike": pl.Float64(),
        "spot": pl.Float64(),
        "iv": pl.Float64(),
        "du_venc": pl.Int32(),
    }
)
"""As vols implícitas calculadas (`opcoes_gregas` com o strike e o vencimento de `opcoes`) da janela do histórico."""

SCHEMA_PROVENTOS = pl.Schema({"tipo": pl.String(), "data_com": pl.Date(), "data_ex": pl.Date(), "valor": pl.Float64()})

SCHEMA_SERIES = pl.Schema(
    {
        "ticker": pl.String(),
        "tipo": pl.String(),
        "estilo": pl.String(),
        "strike": pl.Float64(),
        "vencimento": pl.Date(),
        "moneyness": pl.Float64(),
        "fechamento": pl.Float64(),
        "negocios": pl.Int64(),
        "data": pl.Date(),
        "pregoes_sem_negocio": pl.Int64(),
        "pregoes_ate_vencimento": pl.Int64(),
        "iv": pl.Float64(),
        "delta": pl.Float64(),
        "gama": pl.Float64(),
        "theta": pl.Float64(),
        "vega": pl.Float64(),
        "situacao": pl.String(),
    }
)
"""Uma linha por série líquida: o último negócio na janela, `negocios` somados na janela."""


@dataclass(frozen=True)
class CadeiaLida:
    """O que `snapshot.leitura.ler_opcoes` leu de `BaseEm(D)` para um objeto."""

    objeto: str
    spot: Decimal | None
    """Fechamento bruto do objeto no último pregão com negócio da janela de liquidez (nulo sem negócio nela)."""
    data_spot: date | None
    linhas: pl.DataFrame
    """`SCHEMA_LINHAS`: séries do objeto negociadas na janela de liquidez, com vencimento depois de D."""
    historico: pl.DataFrame
    """`SCHEMA_HISTORICO`: vols calculadas dos últimos `PREGOES_HISTORICO_IV` pregões perto do dinheiro."""
    proventos: pl.DataFrame
    """`SCHEMA_PROVENTOS`: proventos em dinheiro do objeto liberados até D com data-ex depois de D."""
    vol21: float | None
    """Volatilidade histórica do objeto em 21 pregões (`tecnicos.SCHEMA_TECNICOS`; nula sem histórico)."""
    vol63: float | None


@dataclass(frozen=True)
class Vencimento:
    data: date
    pregoes: int | None
    """Pregões depois de D até o vencimento (nulo sem cálculo de gregas)."""
    trimestral: bool
    series: pl.DataFrame
    """`SCHEMA_SERIES`: as séries da cadeia filtrada deste vencimento, mais líquidas primeiro."""
    strike_atm: float | None
    iv_atm: float | None
    skew_25d: float | None
    """IV(put −25Δ) − IV(call +25Δ), em fração (0.031 = 3,1 p.p.)."""


@dataclass(frozen=True)
class HistoricoIV:
    atual: float | None
    """A IV de referência de D (nula sem cálculo em D)."""
    pregoes: int
    """Pregões da janela com IV de referência."""
    percentil: float | None
    minimo: float | None
    mediana: float | None
    maximo: float | None


@dataclass(frozen=True)
class OpcoesObjeto:
    objeto: str
    spot: Decimal | None
    data_spot: date | None
    vencimentos: tuple[Vencimento, ...]
    historico: HistoricoIV
    proventos: pl.DataFrame
    """`SCHEMA_PROVENTOS`: os de data-ex (ou data-com, sem data-ex) até o último vencimento mostrado."""
    vol21: float | None
    vol63: float | None

    @property
    def sem_series(self) -> bool:
        return not self.vencimentos


# --- filtro -----------------------------------------------------------------------------------------------------


def series_liquidas(linhas: pl.DataFrame, d: date, pregoes: Sequence[date], spot: Decimal | None) -> pl.DataFrame:
    """Uma linha por série negociada nos últimos `PREGOES_NEGOCIO_OPCOES` pregões até `d` com vencimento depois de
    `d` (`SCHEMA_SERIES`, sem filtro de moneyness), mais líquidas primeiro (negócios na janela, depois ticker)."""
    janela = list(pregoes[-PREGOES_NEGOCIO_OPCOES:])
    if not janela or janela[-1] != d:
        raise ValueError(f"os pregões precisam terminar em D ({d.isoformat()})")
    atraso = pl.DataFrame(
        {"data": janela, "pregoes_sem_negocio": list(range(len(janela) - 1, -1, -1))},
        schema={"data": pl.Date(), "pregoes_sem_negocio": pl.Int64()},
    )
    validas = linhas.cast(SCHEMA_LINHAS).filter(
        pl.col("data").is_in(janela) & (pl.col("vencimento") > d) & (pl.col("negocios") > 0)
    )
    ultimas = (
        validas.sort("ticker", "data")
        .group_by("ticker", maintain_order=True)
        .agg(pl.all().last(), pl.col("negocios").sum().alias("negocios_janela"))
        .drop("negocios")
        .rename({"negocios_janela": "negocios"})
        .join(atraso, on="data", how="left")
    )
    moneyness = pl.lit(None, pl.Float64) if spot is None else regras_opcoes.expr_moneyness(pl.col("strike"), spot)
    return (
        ultimas.with_columns(
            moneyness.alias("moneyness"),
            (pl.col("du_venc").cast(pl.Int64) - pl.col("pregoes_sem_negocio")).alias("pregoes_ate_vencimento"),
        )
        .select(SCHEMA_SERIES.names())
        .cast(SCHEMA_SERIES)
        .sort(["negocios", "ticker"], descending=[True, False])
    )


def _mensais(vencimentos: pl.Series) -> list[date]:
    """Os vencimentos mensais (`regras.opcoes.eh_vencimento_mensal_aproximado`) entre `vencimentos`, em ordem."""
    return sorted(v for v in vencimentos.unique().to_list() if regras_opcoes.eh_vencimento_mensal_aproximado(v))


def escolher_vencimentos(mensais: Sequence[date]) -> tuple[date, ...]:
    """Os `VENCIMENTOS_PROXIMOS` primeiros de `mensais` (em ordem) e o primeiro trimestral depois deles."""
    ordenados = sorted(mensais)
    escolhidos = ordenados[:VENCIMENTOS_PROXIMOS]
    if len(escolhidos) == VENCIMENTOS_PROXIMOS:
        depois = ordenados[VENCIMENTOS_PROXIMOS:]
        trimestral = next((v for v in depois if regras_opcoes.eh_vencimento_trimestral(v)), None)
        if trimestral is not None:
            escolhidos.append(trimestral)
    return tuple(escolhidos)


def filtrar_cadeia(series: pl.DataFrame) -> pl.DataFrame:
    """As séries de `series_liquidas` dentro do moneyness e nos vencimentos escolhidos (mesma ordem)."""
    na_faixa = series.filter(pl.col("moneyness").is_between(MONEYNESS_MINIMO, MONEYNESS_MAXIMO, closed="both"))
    escolhidos = escolher_vencimentos(_mensais(na_faixa["vencimento"]))
    return na_faixa.filter(pl.col("vencimento").is_in(escolhidos))


# --- volatilidade -------------------------------------------------------------------------------------------------


def _calculadas_em_d(series: pl.DataFrame) -> pl.DataFrame:
    return series.filter(
        (pl.col("pregoes_sem_negocio") == 0) & (pl.col("situacao") == SITUACAO_CALCULADA) & pl.col("iv").is_not_null()
    )


def _iv_atm_por(df: pl.DataFrame, chaves: list[str], spot: pl.Expr) -> pl.DataFrame:
    """A IV ATM de cada grupo de `chaves` em `df`: a média das IVs do strike mais próximo de `spot` (empate: o menor
    strike). Colunas `*chaves`, `strike`, `iv`."""
    com_distancia = df.with_columns((pl.col("strike") - spot).abs().alias("_distancia"))
    mais_perto = com_distancia.group_by(chaves).agg(pl.col("_distancia").min())
    atm = com_distancia.join(mais_perto, on=[*chaves, "_distancia"], how="inner")
    strike = atm.group_by(chaves).agg(pl.col("strike").min())  # empate de distância: o menor strike
    return (
        atm.join(strike, on=[*chaves, "strike"], how="inner")
        .group_by([*chaves, "strike"])
        .agg(pl.col("iv").mean())
        .select(*chaves, "strike", "iv")
    )


def iv_atm(series: pl.DataFrame, spot: Decimal | None) -> tuple[float, float] | None:
    """(strike, IV) ATM de um vencimento: a média das IVs calculadas em D do strike mais próximo do `spot` (empate:
    o menor strike); nulo sem série calculada em D."""
    calculadas = _calculadas_em_d(series)
    if calculadas.is_empty() or spot is None:
        return None
    atm = _iv_atm_por(calculadas, ["vencimento"], pl.lit(float(spot)))
    if atm.height != 1:
        raise ValueError(f"iv_atm espera um único vencimento, recebeu {atm.height}")
    _, strike, iv = atm.row(0)
    return float(strike), float(iv)


def _iv_no_delta(calculadas: pl.DataFrame, tipo: str, alvo: float) -> float | None:
    candidatas = (
        calculadas.filter((pl.col("tipo") == tipo) & pl.col("delta").is_not_null())
        .with_columns((pl.col("delta") - alvo).abs().alias("_distancia"))
        .filter(pl.col("_distancia") <= TOLERANCIA_DELTA)
        .sort("_distancia", "strike", "ticker")
    )
    return None if candidatas.is_empty() else float(candidatas["iv"][0])


def skew_25d(series: pl.DataFrame) -> float | None:
    """IV da put de delta mais próximo de −0,25 menos IV da call de delta mais próximo de +0,25 (ver o módulo)."""
    calculadas = _calculadas_em_d(series)
    put = _iv_no_delta(calculadas, "put", -DELTA_SKEW)
    call = _iv_no_delta(calculadas, "call", DELTA_SKEW)
    return None if put is None or call is None else put - call


def iv_referencia_diaria(historico: pl.DataFrame) -> pl.DataFrame:
    """A IV de referência de cada pregão do `historico` (`SCHEMA_HISTORICO`): IV ATM (média das IVs do strike mais
    próximo do spot do dia) do primeiro vencimento mensal com pelo menos `PREGOES_MINIMOS_REFERENCIA` pregões até
    ele. Colunas `data`, `iv`, em ordem de data."""
    vazio = pl.DataFrame(schema={"data": pl.Date(), "iv": pl.Float64()})
    if historico.is_empty():
        return vazio
    h = historico.cast(SCHEMA_HISTORICO).filter(pl.col("iv").is_not_null() & pl.col("spot").is_not_null())
    mensais = _mensais(h["vencimento"])
    referencia = (
        h.filter(pl.col("vencimento").is_in(mensais) & (pl.col("du_venc") >= PREGOES_MINIMOS_REFERENCIA))
        .group_by("data")
        .agg(pl.col("vencimento").min())
    )
    do_vencimento = h.join(referencia, on=["data", "vencimento"], how="inner")
    return (
        _iv_atm_por(do_vencimento, ["data"], pl.col("spot"))
        .sort("data")
        .select("data", "iv")
        .cast({"iv": pl.Float64()})
    )


def percentil(atual: float, historico: Sequence[float]) -> float | None:
    """Percentil de `atual` no `historico` (100 × fração ≤ `atual`); nulo com menos de `MINIMO_PREGOES_PERCENTIL`."""
    if len(historico) < MINIMO_PREGOES_PERCENTIL:
        return None
    return 100 * sum(1 for x in historico if x <= atual) / len(historico)


def historico_iv(historico: pl.DataFrame, d: date) -> HistoricoIV:
    """A IV de referência de `d` e a posição dela na janela do `historico` (D incluído; ver o módulo)."""
    diaria = iv_referencia_diaria(historico)
    valores = diaria["iv"].to_list()
    em_d = diaria.filter(pl.col("data") == d)["iv"].to_list()
    atual = em_d[0] if em_d else None
    minimo, mediana, maximo = diaria.select(
        pl.col("iv").min().alias("minimo"), pl.col("iv").median().alias("mediana"), pl.col("iv").max().alias("maximo")
    ).row(0)
    return HistoricoIV(
        atual=atual,
        pregoes=len(valores),
        percentil=None if atual is None else percentil(atual, valores),
        minimo=minimo,
        mediana=mediana,
        maximo=maximo,
    )


# --- análise ------------------------------------------------------------------------------------------------------


def _vencimento(data: date, cadeia: pl.DataFrame, todas: pl.DataFrame, spot: Decimal | None) -> Vencimento:
    mostradas = cadeia.filter(pl.col("vencimento") == data)
    do_vencimento = todas.filter(pl.col("vencimento") == data)
    pregoes = do_vencimento.select(pl.col("pregoes_ate_vencimento").max()).item()
    atm = iv_atm(do_vencimento, spot)
    return Vencimento(
        data=data,
        pregoes=pregoes,
        trimestral=regras_opcoes.eh_vencimento_trimestral(data),
        series=mostradas,
        strike_atm=None if atm is None else atm[0],
        iv_atm=None if atm is None else atm[1],
        skew_25d=skew_25d(do_vencimento),
    )


def _proventos_ate(proventos: pl.DataFrame, limite: date | None) -> pl.DataFrame:
    """Os `proventos` com data-ex (ou data-com, sem data-ex) até `limite` (nenhum sem `limite`), em ordem."""
    ex = pl.coalesce("data_ex", "data_com")
    return proventos.cast(SCHEMA_PROVENTOS).filter(ex <= pl.lit(limite, pl.Date())).sort(ex, "tipo", "valor")


def analisar(lida: CadeiaLida, d: date, pregoes: Sequence[date]) -> OpcoesObjeto:
    """A cadeia filtrada e o resumo de volatilidade de um objeto em `d` (ver o módulo)."""
    todas = series_liquidas(lida.linhas, d, pregoes, lida.spot)
    cadeia = filtrar_cadeia(todas)
    datas = sorted(set(cadeia["vencimento"].to_list()))
    return OpcoesObjeto(
        objeto=lida.objeto,
        spot=lida.spot,
        data_spot=lida.data_spot,
        vencimentos=tuple(_vencimento(v, cadeia, todas, lida.spot) for v in datas),
        historico=historico_iv(lida.historico, d),
        proventos=_proventos_ate(lida.proventos, datas[-1] if datas else None),
        vol21=lida.vol21,
        vol63=lida.vol63,
    )
