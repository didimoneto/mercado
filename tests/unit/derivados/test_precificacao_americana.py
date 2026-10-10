"""Americanas com proventos discretos no QuantLib (diferença finita): round-trip e coerência com a europeia."""

import pytest

from mercado.derivados.precificacao import Americana, Provento, Serie, preco_europeia

MALHA = {"passos_tempo": 50, "passos_preco": 100}


@pytest.mark.parametrize(
    ("tipo", "strike", "du", "vol", "proventos"),
    [
        ("call", 30.0, 60, 0.30, (Provento(20, 1.0),)),
        ("call", 26.0, 120, 0.25, (Provento(10, 0.4), Provento(70, 0.6))),
        ("call", 34.0, 15, 0.55, (Provento(14, 0.3),)),
        ("put", 31.0, 90, 0.40, (Provento(45, 0.8),)),
    ],
)
def test_round_trip_preco_vol_preco(
    tipo: str, strike: float, du: int, vol: float, proventos: tuple[Provento, ...]
) -> None:
    serie = Serie(tipo, spot=30.0, strike=strike, du=du, taxa=0.11, proventos=proventos)  # type: ignore[arg-type]
    am = Americana(serie, **MALHA)
    preco = am.preco(vol)
    g = am.gregas(preco)
    assert g is not None
    assert abs(g.iv - vol) < 1e-4
    assert am.preco(g.iv) == pytest.approx(preco, abs=1e-7)
    assert g.vega > 0 and g.gama > 0 and g.theta < 0
    assert (0 < g.delta < 1) if tipo == "call" else (-1 < g.delta < 0)


def test_americana_vale_pelo_menos_a_europeia_sobre_o_spot_sem_proventos() -> None:
    serie = Serie("call", spot=30.0, strike=28.0, du=60, taxa=0.11, proventos=(Provento(30, 1.5),))
    am = Americana(serie, **MALHA)
    europeia = preco_europeia(serie, 0.3)
    assert am.preco(0.3) >= europeia - 1e-3
    # Provento grande perto do vencimento: exercer antes da data-ex vale a pena e a americana fica bem acima.
    assert am.preco(0.3) > europeia + 0.05


def test_americana_sem_provento_e_recusada_porque_vale_como_europeia() -> None:
    with pytest.raises(ValueError, match="europeia"):
        Americana(Serie("call", 30.0, 30.0, 60, 0.11), **MALHA)


def test_preco_fora_da_faixa_do_modelo_fica_sem_vol() -> None:
    am = Americana(Serie("call", 30.0, 20.0, 40, 0.11, proventos=(Provento(10, 0.5),)), **MALHA)
    assert am.gregas(5.0) is None  # abaixo do intrínseco (10)
    assert am.gregas(40.0) is None
    assert am.gregas(0.0) is None
