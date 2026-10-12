"""Indicadores técnicos do Snapshot, em polars, com janelas que terminam em D (RF-04).

`calcular_tecnicos(precos, ibov, d)` recebe os preços (ajustados por proventos até D, como `BaseEm(D).precos(
ajustado=True)` entrega) e a série do IBOV e devolve uma linha por ticker, no schema `SCHEMA_TECNICOS`. Toda linha
com `data > d` é descartada antes de qualquer conta (a janela termina no último pregão com preço até D), então o
resultado não depende de nada posterior a D mesmo que o chamador passe mais dados.

`tecnicos_de_fechamentos(fechamentos)` calcula só o que depende do fechamento (médias, retornos, RSI e
volatilidades) e `tecnicos_da_serie(serie, d)` aplica isso a uma série de fechamentos (um índice, como o IBOV, que
não tem máxima, mínima nem volume).

Convenções (janela em pregões em que o ativo negociou; janela incompleta → nulo):

- médias móveis simples de 21, 50 e 200 fechamentos;
- retornos de 1, 3, 6 e 12 meses = 21, 63, 126 e 252 pregões: fechamento / fechamento N pregões antes − 1;
- RSI 14 de Cutler: médias simples das altas e das baixas das últimas 14 variações (100 se só houve altas; 50 se
  nada mudou). A versão de Wilder depende de onde a série começa; a de Cutler só da janela, o que mantém o
  Snapshot igual qualquer que seja o histórico carregado;
- ATR 14: média simples dos últimos 14 true ranges (max(máx − mín, |máx − fech. anterior|, |mín − fech. anterior|)),
  também em fração do fechamento (`atr14_pct`);
- volatilidade histórica de 21 e 63 pregões: desvio padrão amostral dos log-retornos × √252;
- distância da máxima e da mínima de 52 semanas (252 pregões, pela máxima e mínima de cada pregão): fechamento /
  extremo − 1;
- volume relativo: volume financeiro do último pregão / média dos 21 pregões anteriores;
- beta 252 contra o IBOV: cov/var dos retornos simples diários nos 252 pares de retornos mais recentes em que o
  ativo e o índice têm retorno de pregões consecutivos de ambos (precisa de 252 pares na janela dos últimos 253
  pregões do índice; ativo sem negócio em algum pregão dela fica sem beta).
"""

from __future__ import annotations

import math
from datetime import date

import polars as pl

MEDIAS = (21, 50, 200)
RETORNOS = {"ret_1m": 21, "ret_3m": 63, "ret_6m": 126, "ret_12m": 252}
JANELA_RSI = 14
JANELA_ATR = 14
VOLS = (21, 63)
JANELA_52S = 252
JANELA_VOLUME = 21
JANELA_BETA = 252
ANUALIZACAO = 252

PREGOES_DE_HISTORICO = max(max(MEDIAS), max(RETORNOS.values()) + 1, JANELA_52S, JANELA_BETA + 1) + 10
"""Pregões de histórico até D que bastam para todas as janelas (com folga para pregões sem negócio)."""

SCHEMA_TECNICOS = pl.Schema(
    {
        "ticker": pl.String(),
        "data": pl.Date(),  # último pregão com preço até D
        "fechamento": pl.Float64(),
        "mm21": pl.Float64(),
        "mm50": pl.Float64(),
        "mm200": pl.Float64(),
        "ret_1m": pl.Float64(),
        "ret_3m": pl.Float64(),
        "ret_6m": pl.Float64(),
        "ret_12m": pl.Float64(),
        "rsi14": pl.Float64(),
        "atr14": pl.Float64(),
        "atr14_pct": pl.Float64(),
        "vol21": pl.Float64(),
        "vol63": pl.Float64(),
        "dist_max_52s": pl.Float64(),
        "dist_min_52s": pl.Float64(),
        "volume_relativo": pl.Float64(),
        "beta252": pl.Float64(),
    }
)

_NUMERICAS = ("maxima", "minima", "fechamento", "vol_financeiro")


def calcular_tecnicos(precos: pl.DataFrame, ibov: pl.DataFrame, d: date) -> pl.DataFrame:
    """Indicadores de cada ticker de `precos` (colunas `data`, `ticker`, `maxima`, `minima`, `fechamento`,
    `vol_financeiro`) com janelas terminando no último pregão até `d`; `ibov` tem `data` e `valor`. Ordenado por
    ticker, no schema `SCHEMA_TECNICOS`."""
    precos = (
        precos.filter(pl.col("data") <= d)
        .select("data", "ticker", *(pl.col(c).cast(pl.Float64) for c in _NUMERICAS))
        .sort("ticker", "data")
    )
    retornos_ibov = _retornos_ibov(ibov, d)
    linhas = [
        _linha(ticker, grupo, retornos_ibov) for (ticker,), grupo in precos.group_by("ticker", maintain_order=True)
    ]
    return pl.DataFrame(linhas, schema=SCHEMA_TECNICOS, orient="row")


def _retornos_ibov(ibov: pl.DataFrame, d: date) -> pl.DataFrame:
    """Os retornos simples do IBOV nos últimos `JANELA_BETA` pregões do índice até `d`, com a data anterior."""
    serie = ibov.filter(pl.col("data") <= d).select("data", pl.col("valor").cast(pl.Float64)).sort("data")
    serie = serie.tail(JANELA_BETA + 1)
    return serie.select(
        "data",
        pl.col("data").shift(1).alias("anterior"),
        (pl.col("valor") / pl.col("valor").shift(1) - 1).alias("r_ibov"),
    ).drop_nulls()


def tecnicos_de_fechamentos(fech: list[float]) -> dict[str, float | None]:
    """Os indicadores que só dependem dos fechamentos (em ordem cronológica, o último é o de D): `mm21`, `mm50`,
    `mm200`, `ret_1m` a `ret_12m`, `rsi14`, `vol21` e `vol63` (janela incompleta → nulo)."""
    ultimo = fech[-1]
    saida: dict[str, float | None] = {f"mm{n}": _media(fech[-n:]) if len(fech) >= n else None for n in MEDIAS}
    for nome, n in RETORNOS.items():
        saida[nome] = ultimo / fech[-1 - n] - 1 if len(fech) > n and fech[-1 - n] else None
    saida[f"rsi{JANELA_RSI}"] = _rsi(fech)
    saida |= {f"vol{n}": _vol(fech, n) for n in VOLS}
    return saida


def tecnicos_da_serie(serie: pl.DataFrame, d: date) -> dict[str, object] | None:
    """`data` e `fechamento` do último ponto até `d` de `serie` (colunas `data` e `valor`) e os
    `tecnicos_de_fechamentos` dela; nulo sem ponto até `d`."""
    pontos = serie.filter(pl.col("data") <= d).sort("data")
    if pontos.is_empty():
        return None
    fech = pontos["valor"].cast(pl.Float64).to_list()
    return {"data": pontos["data"][-1], "fechamento": fech[-1], **tecnicos_de_fechamentos(fech)}


def _linha(ticker: str, grupo: pl.DataFrame, retornos_ibov: pl.DataFrame) -> tuple[object, ...]:
    fech = grupo["fechamento"].to_list()
    maximas = grupo["maxima"].to_list()
    minimas = grupo["minima"].to_list()
    volumes = grupo["vol_financeiro"].to_list()
    datas = grupo["data"].to_list()
    ultimo = fech[-1]
    t = tecnicos_de_fechamentos(fech)
    atr = _atr(fech, maximas, minimas)
    dist_max = dist_min = None
    if len(fech) >= JANELA_52S:
        maxima, minima = max(maximas[-JANELA_52S:]), min(minimas[-JANELA_52S:])
        dist_max = ultimo / maxima - 1 if maxima else None
        dist_min = ultimo / minima - 1 if minima else None
    volume_relativo = None
    if len(volumes) > JANELA_VOLUME:
        media_volume = _media(volumes[-1 - JANELA_VOLUME : -1])
        volume_relativo = volumes[-1] / media_volume if media_volume else None
    return (
        ticker,
        datas[-1],
        ultimo,
        *(t[f"mm{n}"] for n in MEDIAS),
        *(t[nome] for nome in RETORNOS),
        t[f"rsi{JANELA_RSI}"],
        atr,
        atr / ultimo if atr is not None and ultimo else None,
        *(t[f"vol{n}"] for n in VOLS),
        dist_max,
        dist_min,
        volume_relativo,
        _beta(grupo, retornos_ibov),
    )


def _media(valores: list[float]) -> float:
    return sum(valores) / len(valores)


def _rsi(fech: list[float]) -> float | None:
    if len(fech) <= JANELA_RSI:
        return None
    variacoes = [fech[i] - fech[i - 1] for i in range(len(fech) - JANELA_RSI, len(fech))]
    altas = sum(v for v in variacoes if v > 0)
    baixas = -sum(v for v in variacoes if v < 0)
    if altas + baixas == 0:
        return 50.0
    return 100 * altas / (altas + baixas)


def _atr(fech: list[float], maximas: list[float], minimas: list[float]) -> float | None:
    if len(fech) <= JANELA_ATR:
        return None
    faixas = [
        max(maximas[i] - minimas[i], abs(maximas[i] - fech[i - 1]), abs(minimas[i] - fech[i - 1]))
        for i in range(len(fech) - JANELA_ATR, len(fech))
    ]
    return _media(faixas)


def _vol(fech: list[float], n: int) -> float | None:
    if len(fech) <= n or any(f <= 0 for f in fech[-1 - n :]):
        return None
    logs = [math.log(fech[i] / fech[i - 1]) for i in range(len(fech) - n, len(fech))]
    media = _media(logs)
    variancia = sum((x - media) ** 2 for x in logs) / (n - 1)
    return math.sqrt(variancia) * math.sqrt(ANUALIZACAO)


def _beta(grupo: pl.DataFrame, retornos_ibov: pl.DataFrame) -> float | None:
    if retornos_ibov.height < JANELA_BETA:
        return None
    ativo = grupo.select(
        "data",
        pl.col("data").shift(1).alias("anterior"),
        (pl.col("fechamento") / pl.col("fechamento").shift(1) - 1).alias("r_ativo"),
    ).drop_nulls()
    # Só pares de retornos sobre o mesmo intervalo (pregões consecutivos do índice e do ativo).
    pares = retornos_ibov.join(ativo, on=["data", "anterior"], how="inner")
    if pares.height < JANELA_BETA:
        return None
    x = pares["r_ibov"].to_list()
    y = pares["r_ativo"].to_list()
    mx, my = _media(x), _media(y)
    var = sum((a - mx) ** 2 for a in x)
    if var == 0:
        return None
    cov = sum((a - mx) * (b - my) for a, b in zip(x, y, strict=True))
    return float(cov / var)
