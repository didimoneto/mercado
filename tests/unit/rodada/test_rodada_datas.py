"""Datas de decisão da Rodada (`mercado.rodada.datas`): amostrada = `pregoes[3::10]`, completa = todos, iguais entre
Versões (só dependem dos pregões do Split) e com o hash gravado no `rodada.yaml`."""

from __future__ import annotations

from datetime import date, timedelta

import pytest
from hypothesis import given
from hypothesis import strategies as st

from mercado.rodada.datas import DESLOCAMENTO, PASSO, datas_de_decisao, hash_das_datas, validar_tipo


def _pregoes(n: int, inicio: date = date(2012, 1, 2)) -> tuple[date, ...]:
    dias: list[date] = []
    d = inicio
    while len(dias) < n:
        if d.weekday() < 5:
            dias.append(d)
        d += timedelta(days=1)
    return tuple(dias)


def test_amostrada_a_cada_10_pregoes_com_deslocamento_3() -> None:
    p = _pregoes(60)
    datas = datas_de_decisao(p, "amostrada")
    assert (DESLOCAMENTO, PASSO) == (3, 10)
    assert datas == (p[3], p[13], p[23], p[33], p[43], p[53])


def test_completa_e_todos_os_pregoes() -> None:
    p = _pregoes(25)
    assert datas_de_decisao(p, "completa") == p


def test_poucos_pregoes_e_tipo_invalido() -> None:
    assert datas_de_decisao(_pregoes(3), "amostrada") == ()
    assert datas_de_decisao(_pregoes(4), "amostrada") == (_pregoes(4)[3],)
    with pytest.raises(ValueError, match="tipo"):
        datas_de_decisao(_pregoes(10), "semanal")  # type: ignore[arg-type]
    assert validar_tipo("completa") == "completa"
    with pytest.raises(ValueError, match="tipo"):
        validar_tipo("semanal")


def test_pregoes_fora_de_ordem_ou_repetidos_sao_recusados() -> None:
    p = _pregoes(12)
    with pytest.raises(ValueError, match="ordem"):
        datas_de_decisao((p[1], p[0], *p[2:]), "amostrada")
    with pytest.raises(ValueError, match="ordem"):
        datas_de_decisao((p[0], p[0], *p[1:]), "completa")


def test_hash_muda_com_qualquer_data_e_e_estavel() -> None:
    p = _pregoes(40)
    datas = datas_de_decisao(p, "amostrada")
    assert hash_das_datas(datas) == hash_das_datas(tuple(datas))
    assert len(hash_das_datas(datas)) == 64
    assert hash_das_datas(datas) != hash_das_datas(datas[:-1])
    assert hash_das_datas(datas) != hash_das_datas((datas[0] + timedelta(days=1), *datas[1:]))


@given(n=st.integers(min_value=0, max_value=400), inicio=st.dates(date(2005, 1, 1), date(2030, 1, 1)))
def test_propriedade_datas_so_dependem_dos_pregoes(n: int, inicio: date) -> None:
    """Duas Versões no mesmo Split recebem os mesmos pregões e, logo, as mesmas datas; a amostrada é um subconjunto
    dos pregões, espaçada de exatamente 10."""
    p = _pregoes(n, inicio)
    a, b = datas_de_decisao(p, "amostrada"), datas_de_decisao(tuple(p), "amostrada")
    assert a == b and hash_das_datas(a) == hash_das_datas(b)
    assert set(a) <= set(p)
    indices = [p.index(d) for d in a]
    assert indices == list(range(3, n, 10))
