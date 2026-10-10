"""Black-Scholes vetorizado sobre `S − VP(proventos)` e vol implícita do vollib (round-trip preço -> IV -> preço)."""

import math

import numpy as np
import pytest
from hypothesis import given, settings
from hypothesis import strategies as st
from vollib.black_scholes import black_scholes as bs_vollib
from vollib.black_scholes.greeks import analytical

from mercado.derivados.precificacao import (
    Provento,
    Serie,
    black_scholes,
    gregas_europeias,
    preco_europeia,
    vol_implicita_europeia,
)


def test_preco_e_gregas_vetorizados_conferem_com_o_vollib() -> None:
    call = np.array([True, False, True, False])
    spot = np.array([30.0, 30.0, 12.5, 48.0])
    strike = np.array([28.0, 32.0, 14.0, 40.0])
    t = np.array([0.1, 0.25, 0.05, 1.0])
    taxa = np.array([0.10, 0.12, 0.14, 0.06])
    vol = np.array([0.30, 0.45, 0.80, 0.20])
    r = black_scholes(call, spot, strike, t, taxa, vol)
    for i in range(4):
        f = "c" if call[i] else "p"
        args = (f, spot[i], strike[i], t[i], taxa[i], vol[i])
        assert r.preco[i] == pytest.approx(bs_vollib(*args), abs=1e-10)
        assert r.delta[i] == pytest.approx(analytical.delta(*args), abs=1e-10)
        assert r.gama[i] == pytest.approx(analytical.gamma(*args), abs=1e-10)
        assert r.vega[i] == pytest.approx(analytical.vega(*args), abs=1e-10)  # por 1 p.p. de vol, como o vollib
        # O vollib dá theta por dia corrido (/365); aqui é por dia útil (/252).
        assert r.theta[i] == pytest.approx(analytical.theta(*args) * 365 / 252, abs=1e-10)


@settings(max_examples=200, deadline=None)
@given(
    tipo=st.sampled_from(["call", "put"]),
    moneyness=st.floats(0.75, 1.3),
    du=st.integers(5, 400),
    taxa=st.floats(0.02, 0.15),
    vol=st.floats(0.10, 1.2),
    com_provento=st.booleans(),
)
def test_round_trip_preco_vol_preco(
    tipo: str, moneyness: float, du: int, taxa: float, vol: float, com_provento: bool
) -> None:
    proventos = (Provento(du_ex=max(1, du // 2), valor=0.8),) if com_provento else ()
    serie = Serie(tipo, spot=30.0, strike=30.0 * moneyness, du=du, taxa=taxa, proventos=proventos)  # type: ignore[arg-type]
    preco = preco_europeia(serie, vol)
    intrinseco = max(
        0.0, (1 if tipo == "call" else -1) * (serie.spot_sem_proventos - serie.strike * math.exp(-taxa * serie.t))
    )
    if preco - intrinseco < 1e-6:  # sem valor temporal mensurável: a vol não é identificável
        return
    iv = vol_implicita_europeia(preco, serie)
    assert iv is not None
    assert abs(iv - vol) < 1e-4
    assert preco_europeia(serie, iv) == pytest.approx(preco, abs=1e-8)


def test_proventos_entram_como_valor_presente_descontado_do_spot() -> None:
    serie = Serie("call", spot=30.0, strike=30.0, du=63, taxa=0.10, proventos=(Provento(21, 1.0), Provento(42, 0.5)))
    vp = 1.0 * math.exp(-0.10 * 21 / 252) + 0.5 * math.exp(-0.10 * 42 / 252)
    assert serie.vp_proventos == pytest.approx(vp)
    sem = Serie("call", spot=30.0 - vp, strike=30.0, du=63, taxa=0.10)
    assert preco_europeia(serie, 0.3) == pytest.approx(preco_europeia(sem, 0.3))
    assert preco_europeia(serie, 0.3) < preco_europeia(Serie("call", 30.0, 30.0, 63, 0.10), 0.3)


def test_preco_abaixo_do_intrinseco_ou_acima_do_maximo_fica_sem_vol() -> None:
    serie = Serie("call", spot=30.0, strike=20.0, du=21, taxa=0.10)
    assert vol_implicita_europeia(5.0, serie) is None  # abaixo do intrínseco (~10)
    assert vol_implicita_europeia(31.0, serie) is None  # call acima do spot
    assert vol_implicita_europeia(0.0, serie) is None


def test_gregas_europeias_por_serie_com_none_onde_nao_ha_solucao() -> None:
    series = [
        Serie("call", 30.0, 31.0, 42, 0.11),
        Serie("put", 30.0, 20.0, 42, 0.11),
        Serie("put", 30.0, 29.0, 42, 0.11),
    ]
    precos = [preco_europeia(series[0], 0.35), 25.0, preco_europeia(series[2], 0.5)]  # put acima do strike
    g = gregas_europeias(precos, series)
    assert g[1] is None
    assert g[0] is not None and abs(g[0].iv - 0.35) < 1e-4 and 0 < g[0].delta < 1 and g[0].theta < 0
    assert g[2] is not None and abs(g[2].iv - 0.5) < 1e-4 and -1 < g[2].delta < 0 and g[2].vega > 0


def test_serie_sem_tempo_ou_com_provento_fora_do_prazo_e_recusada() -> None:
    with pytest.raises(ValueError, match="du 0"):
        Serie("call", 30.0, 30.0, 0, 0.1)
    with pytest.raises(ValueError, match="proventos"):
        Serie("call", 30.0, 30.0, 10, 0.1, proventos=(Provento(11, 1.0),))
