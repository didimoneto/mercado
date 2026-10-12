"""Indicadores técnicos do Snapshot (`snapshot.tecnicos`) em séries de valor conhecido, calculado à mão.

Convenções testadas: janelas de N pregões terminando no último pregão com preço até D; retorno de N pregões =
fechamento / fechamento de N pregões antes − 1; RSI de Cutler (médias simples das altas e baixas das últimas 14
variações); ATR = média simples dos últimos 14 true ranges; vol histórica = desvio padrão amostral dos log-retornos
× √252; distância da máxima/mínima de 52 semanas (252 pregões) pela máxima/mínima do pregão; volume relativo = volume
do último pregão / média dos 21 anteriores; beta = cov/var dos retornos simples diários contra o IBOV nos últimos 252
pares de retornos. Janela incompleta → nulo.
"""

from __future__ import annotations

import math
from datetime import date, timedelta

import polars as pl
import pytest

from mercado.snapshot import tecnicos as t

D0 = date(2010, 1, 4)


def _datas(n: int) -> list[date]:
    return [D0 + timedelta(days=i) for i in range(n)]


def _precos(
    fechamentos: list[float], ticker: str = "AAAA3", *, maximas=None, minimas=None, volumes=None
) -> pl.DataFrame:
    n = len(fechamentos)
    return pl.DataFrame(
        {
            "data": _datas(n),
            "ticker": [ticker] * n,
            "maxima": maximas if maximas is not None else [f + 1 for f in fechamentos],
            "minima": minimas if minimas is not None else [f - 1 for f in fechamentos],
            "fechamento": fechamentos,
            "vol_financeiro": volumes if volumes is not None else [1000.0] * n,
        }
    )


def _ibov(valores: list[float]) -> pl.DataFrame:
    return pl.DataFrame({"data": _datas(len(valores)), "valor": valores})


def _um(precos: pl.DataFrame, d: date, ibov: pl.DataFrame | None = None) -> dict:
    saida = t.calcular_tecnicos(precos, ibov if ibov is not None else _ibov([]), d)
    assert saida.height == 1
    return saida.row(0, named=True)


def test_medias_moveis_em_serie_linear():
    # fechamento i = 1..250: a média dos últimos n termina em 250 → (250 + 250 − n + 1) / 2
    fech = [float(i) for i in range(1, 251)]
    r = _um(_precos(fech), _datas(250)[-1])
    assert r["mm21"] == pytest.approx((250 + 230) / 2)
    assert r["mm50"] == pytest.approx((250 + 201) / 2)
    assert r["mm200"] == pytest.approx((250 + 51) / 2)
    assert r["fechamento"] == 250.0
    assert r["data"] == _datas(250)[-1]


def test_janela_incompleta_vira_nulo():
    fech = [float(i) for i in range(1, 41)]  # 40 pregões
    r = _um(_precos(fech), _datas(40)[-1])
    assert r["mm21"] is not None
    assert r["mm50"] is None and r["mm200"] is None
    assert r["ret_3m"] is None and r["ret_12m"] is None
    assert r["vol63"] is None
    assert r["dist_max_52s"] is None and r["dist_min_52s"] is None
    assert r["beta252"] is None


def test_retornos_por_pregoes():
    fech = [100.0 * (1.01**i) for i in range(260)]  # cresce 1% por pregão
    r = _um(_precos(fech), _datas(260)[-1])
    assert r["ret_1m"] == pytest.approx(1.01**21 - 1)
    assert r["ret_3m"] == pytest.approx(1.01**63 - 1)
    assert r["ret_6m"] == pytest.approx(1.01**126 - 1)
    assert r["ret_12m"] == pytest.approx(1.01**252 - 1)


def test_rsi_de_cutler_valor_conhecido():
    # últimas 14 variações: 10 altas de +2 e 4 baixas de −1 → ganho médio 20/14, perda média 4/14 → RSI = 100·20/24
    variacoes = [2.0] * 10 + [-1.0] * 4
    fech = [50.0]
    for v in [0.5] * 6 + variacoes:  # 6 variações antes da janela não contam
        fech.append(fech[-1] + v)
    r = _um(_precos(fech), _datas(len(fech))[-1])
    assert r["rsi14"] == pytest.approx(100 * 20 / 24)


def test_rsi_so_altas_e_serie_parada():
    alta = _um(_precos([float(i) for i in range(30)]), _datas(30)[-1])
    assert alta["rsi14"] == pytest.approx(100.0)
    parada = _um(_precos([10.0] * 30), _datas(30)[-1])
    assert parada["rsi14"] == pytest.approx(50.0)


def test_atr_true_range_com_gap():
    # 15 pregões: fechamento 10, máx 11, mín 9 (TR = 2), exceto o último com gap: mín 14, máx 15, fechamento 14,5
    fech = [10.0] * 14 + [14.5]
    maxs = [11.0] * 14 + [15.0]
    mins = [9.0] * 14 + [14.0]
    r = _um(_precos(fech, maximas=maxs, minimas=mins), _datas(15)[-1])
    # TR do último = max(15 − 14, |15 − 10|, |14 − 10|) = 5; os 13 anteriores = 2 → (13·2 + 5) / 14
    assert r["atr14"] == pytest.approx((13 * 2 + 5) / 14)
    assert r["atr14_pct"] == pytest.approx((13 * 2 + 5) / 14 / 14.5)


def test_vol_historica_anualizada():
    # log-retornos alternando +a e −a: desvio amostral de 21 valores com média a/21
    a = 0.01
    fech = [100.0]
    for i in range(70):
        fech.append(fech[-1] * math.exp(a if i % 2 == 0 else -a))
    r = _um(_precos(fech), _datas(len(fech))[-1])
    logs = [math.log(fech[i] / fech[i - 1]) for i in range(1, len(fech))]
    for n, chave in ((21, "vol21"), (63, "vol63")):
        janela = logs[-n:]
        media = sum(janela) / n
        desvio = math.sqrt(sum((x - media) ** 2 for x in janela) / (n - 1))
        assert r[chave] == pytest.approx(desvio * math.sqrt(252))


def test_distancia_da_maxima_e_minima_52_semanas():
    n = 300
    fech = [100.0] * n
    maxs = [101.0] * n
    mins = [99.0] * n
    maxs[n - 100] = 150.0  # dentro da janela de 252
    mins[n - 260] = 10.0  # fora da janela: não conta
    mins[n - 10] = 80.0
    r = _um(_precos(fech, maximas=maxs, minimas=mins), _datas(n)[-1])
    assert r["dist_max_52s"] == pytest.approx(100 / 150 - 1)
    assert r["dist_min_52s"] == pytest.approx(100 / 80 - 1)


def test_volume_relativo():
    vols = [1000.0] * 21 + [3000.0]
    r = _um(_precos([10.0] * 22, volumes=vols), _datas(22)[-1])
    assert r["volume_relativo"] == pytest.approx(3.0)


def test_beta_contra_ibov():
    n = 260
    ibov = [1000.0]
    for i in range(n - 1):
        ibov.append(ibov[-1] * (1 + (0.01 if i % 3 == 0 else -0.004)))
    r_ibov = [ibov[i] / ibov[i - 1] - 1 for i in range(1, n)]
    # ativo = 2 × retorno do IBOV + 0,001: beta exatamente 2
    fech = [50.0]
    for r_ in r_ibov:
        fech.append(fech[-1] * (1 + 2 * r_ + 0.001))
    r = _um(_precos(fech), _datas(n)[-1], _ibov(ibov))
    assert r["beta252"] == pytest.approx(2.0)


def test_beta_alinha_pelas_datas_e_exige_janela_cheia():
    n = 260
    ibov = [1000.0 + (i % 7) for i in range(n)]
    precos = _precos([50.0 + (i % 5) for i in range(n)])
    # ativo sem negócio em 10 pregões da janela: menos de 252 pares de retornos → nulo
    buracos = precos.filter(~pl.col("data").is_in(_datas(n)[-20:-10]))
    assert _um(buracos, _datas(n)[-1], _ibov(ibov))["beta252"] is None


def test_nada_depois_de_d_entra_na_conta():
    fech = [float(i) for i in range(1, 251)]
    precos = _precos(fech)
    d = _datas(250)[200]
    antes = _um(precos.filter(pl.col("data") <= d), d)
    # dados depois de D com valores absurdos não mudam nada
    futuro = precos.with_columns(
        pl.when(pl.col("data") > d).then(pl.col(c) * 1000).otherwise(pl.col(c)).alias(c)
        for c in ("maxima", "minima", "fechamento", "vol_financeiro")
    )
    ibov = _ibov([1000.0 + i for i in range(250)])
    ibov_futuro = ibov.with_columns(pl.when(pl.col("data") > d).then(pl.col("valor") * 1000).otherwise("valor"))
    assert _um(futuro, d) == antes
    assert t.calcular_tecnicos(futuro, ibov_futuro, d).equals(t.calcular_tecnicos(precos, ibov, d))


def test_ultimo_pregao_com_preco_quando_nao_negocia_em_d():
    fech = [float(i) for i in range(1, 31)]
    precos = _precos(fech).filter(pl.col("data") != _datas(30)[-1])
    r = _um(precos, _datas(30)[-1])
    assert r["data"] == _datas(30)[-2]
    assert r["fechamento"] == 29.0


def test_varios_tickers_ordenados_e_decimais_aceitos():
    a = _precos([10.0 + i for i in range(30)], "BBBB3")
    b = _precos([20.0 + i for i in range(30)], "AAAA3")
    juntos = pl.concat([a, b]).with_columns(
        pl.col(c).cast(pl.Decimal(20, 10)) for c in ("maxima", "minima", "fechamento")
    )
    saida = t.calcular_tecnicos(juntos, _ibov([]), _datas(30)[-1])
    assert saida["ticker"].to_list() == ["AAAA3", "BBBB3"]
    assert saida.schema == t.SCHEMA_TECNICOS


def test_sem_precos_devolve_quadro_vazio_no_schema():
    vazio = _precos([]).clear()
    saida = t.calcular_tecnicos(vazio, _ibov([]), D0)
    assert saida.is_empty() and saida.schema == t.SCHEMA_TECNICOS


def test_pregoes_de_historico_cobre_a_maior_janela():
    assert t.PREGOES_DE_HISTORICO >= 253
