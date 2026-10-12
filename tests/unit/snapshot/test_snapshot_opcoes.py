"""Opções no Snapshot (`snapshot.opcoes`) em cadeias sintéticas montadas aqui: filtro (liquidez, prazo, moneyness,
objeto sem séries), IV ATM, skew 25Δ, estrutura a termo, IV de referência e percentil."""

from __future__ import annotations

from datetime import date, timedelta
from decimal import Decimal
from typing import Any

import polars as pl
import pytest

from mercado.snapshot import opcoes as o


def _dias_uteis(inicio: date, n: int) -> list[date]:
    dias, d = [], inicio
    while len(dias) < n:
        if d.weekday() < 5:
            dias.append(d)
        d += timedelta(days=1)
    return dias


PREGOES = _dias_uteis(date(2015, 5, 4), 30)
D = PREGOES[-1]  # 2015-06-12
SPOT = Decimal("100.00")
JUL, AGO, SET = date(2015, 7, 20), date(2015, 8, 17), date(2015, 9, 21)
OUT, DEZ = date(2015, 10, 19), date(2015, 12, 21)


def _linha(
    ticker: str,
    tipo: str = "call",
    strike: float = 100.0,
    vencimento: date = JUL,
    data: date = D,
    *,
    fechamento: float = 2.0,
    negocios: int = 10,
    du: int | None = 25,
    iv: float | None = 0.30,
    delta: float | None = 0.5,
    situacao: str | None = "calculada",
) -> dict[str, Any]:
    return {
        "data": data, "ticker": ticker, "tipo": tipo, "estilo": "americana" if tipo == "call" else "europeia",
        "strike": strike, "vencimento": vencimento, "fechamento": fechamento, "negocios": negocios, "du_venc": du,
        "iv": iv, "delta": delta, "gama": 0.05, "theta": -0.02, "vega": 0.1, "situacao": situacao,
    }  # fmt: skip


def _linhas(*linhas: dict[str, Any]) -> pl.DataFrame:
    return pl.DataFrame(list(linhas), schema=o.SCHEMA_LINHAS)


def _series(*linhas: dict[str, Any], spot: Decimal | None = SPOT) -> pl.DataFrame:
    return o.series_liquidas(_linhas(*linhas), D, PREGOES, spot)


def _lida(linhas: pl.DataFrame, proventos: list[dict[str, Any]] | None = None, spot: Decimal | None = SPOT):
    return o.CadeiaLida(
        objeto="PETR4",
        spot=spot,
        data_spot=D if spot else None,
        linhas=linhas,
        historico=pl.DataFrame(schema=o.SCHEMA_HISTORICO),
        proventos=pl.DataFrame(proventos or [], schema=o.SCHEMA_PROVENTOS),
        vol21=0.25,
        vol63=None,
    )


# --- filtro -------------------------------------------------------------------------------------------------------


def test_liquidez_janela_de_5_pregoes():
    s = _series(
        _linha("NA_BORDA", data=PREGOES[-5], negocios=3),
        _linha("FORA", data=PREGOES[-6], negocios=50),
        _linha("EM_D", data=PREGOES[-6], negocios=7, fechamento=1.0),
        _linha("EM_D", data=D, negocios=2, fechamento=1.5),
        _linha("SEM_NEGOCIO", negocios=0),
    )
    assert s["ticker"].to_list() == ["NA_BORDA", "EM_D"]  # mais líquidas primeiro, só os negócios da janela
    linhas = {r["ticker"]: r for r in s.iter_rows(named=True)}
    assert linhas["NA_BORDA"]["pregoes_sem_negocio"] == 4 and linhas["NA_BORDA"]["negocios"] == 3
    assert linhas["EM_D"]["pregoes_sem_negocio"] == 0
    assert linhas["EM_D"]["negocios"] == 2 and linhas["EM_D"]["fechamento"] == 1.5  # o último negócio


def test_pregoes_ate_o_vencimento_descontam_os_pregoes_sem_negocio():
    s = _series(_linha("A", data=PREGOES[-3], du=15), _linha("B", du=13), _linha("C", du=None))
    assert dict(zip(s["ticker"], s["pregoes_ate_vencimento"], strict=True)) == {"A": 13, "B": 13, "C": None}


def test_vencimento_em_d_ou_antes_fica_fora():
    s = _series(_linha("VENCE_EM_D", vencimento=D), _linha("VENCEU", vencimento=PREGOES[-2]), _linha("OK"))
    assert s["ticker"].to_list() == ["OK"]


def test_pregoes_precisam_terminar_em_d():
    with pytest.raises(ValueError, match="terminar em D"):
        o.series_liquidas(_linhas(_linha("A")), PREGOES[-2], PREGOES, SPOT)


@pytest.mark.parametrize(
    ("mensais", "esperado"),
    [
        ([JUL, AGO, SET, OUT, DEZ], (JUL, AGO, SET)),
        ([JUL, SET, OUT, DEZ], (JUL, SET, DEZ)),  # o 2º já é trimestral: o trimestral é o seguinte
        ([OUT, JUL, AGO], (JUL, AGO)),  # sem trimestral depois dos 2 próximos
        ([JUL], (JUL,)),
        ([], ()),
    ],
)
def test_escolher_vencimentos(mensais: list[date], esperado: tuple[date, ...]):
    assert o.escolher_vencimentos(mensais) == esperado


def test_vencimento_semanal_fica_fora():
    semanal = date(2015, 7, 10)
    s = _series(
        _linha("M1", vencimento=JUL), _linha("M2", "put", vencimento=JUL), _linha("W1", vencimento=semanal),
        _linha("W2", vencimento=semanal), _linha("W3", "put", vencimento=semanal), _linha("A1", vencimento=AGO),
    )  # fmt: skip
    assert sorted(o.filtrar_cadeia(s)["ticker"].to_list()) == ["A1", "M1", "M2"]  # mesmo com mais séries


def _pregoes_ate(d: date) -> list[date]:
    return [x for x in (d - timedelta(days=i) for i in range(14, -1, -1)) if x.weekday() < 5]


def _vencimentos_da_cadeia(d: date, vencimentos: list[date]) -> list[date]:
    linhas = _linhas(*(_linha(f"S{i}", vencimento=v, data=d) for i, v in enumerate(vencimentos)))
    analise = o.analisar(_lida(linhas), d, _pregoes_ate(d))
    return [v.data for v in analise.vencimentos]


def test_depois_do_mensal_as_semanais_do_mes_nao_viram_mensal():
    """Em 2024-03-18 o mensal de março (2024-03-15) já venceu e só sobram semanais no mês (bug da 1ª versão: a
    semanal de 03-22 virava o "mensal" de março e o mensal de maio sumia)."""
    d = date(2024, 3, 18)
    semanais = [date(2024, 3, 22), date(2024, 3, 28), date(2024, 4, 5), date(2024, 4, 26), date(2024, 5, 24)]
    mensais = [date(2024, 4, 19), date(2024, 5, 17), date(2024, 6, 21), date(2024, 7, 19)]
    assert _vencimentos_da_cadeia(d, semanais + mensais) == [date(2024, 4, 19), date(2024, 5, 17), date(2024, 6, 21)]


@pytest.mark.parametrize(
    ("d", "vencimentos", "esperado"),
    [
        # 3ª sexta feriado (Sexta-feira Santa): o mensal de abr/2022 é a quinta, 2022-04-14
        (date(2022, 3, 21), [date(2022, 4, 14), date(2022, 5, 20), date(2022, 6, 17)],
         [date(2022, 4, 14), date(2022, 5, 20), date(2022, 6, 17)]),
        # 3ª segunda feriado (Tiradentes): o mensal de abr/2014 é a terça, 2014-04-22
        (date(2014, 3, 24), [date(2014, 4, 22), date(2014, 5, 19), date(2014, 6, 16)],
         [date(2014, 4, 22), date(2014, 5, 19), date(2014, 6, 16)]),
        # carnaval: a B3 antecipou o de fev/2015 para 2015-02-09 (exceção), e o trimestral é o de junho
        (date(2015, 1, 20), [date(2015, 2, 9), date(2015, 3, 16), date(2015, 4, 20), date(2015, 6, 15)],
         [date(2015, 2, 9), date(2015, 3, 16), date(2015, 6, 15)]),
    ],
)  # fmt: skip
def test_vencimento_mensal_com_feriado_e_excecao_de_carnaval(d: date, vencimentos: list[date], esperado: list[date]):
    assert _vencimentos_da_cadeia(d, vencimentos) == esperado


def test_moneyness_entre_80_e_120_inclusive():
    s = _series(*(_linha(f"K{k}", strike=k) for k in (79.99, 80.0, 100.0, 120.0, 120.01)))
    assert sorted(o.filtrar_cadeia(s)["ticker"].to_list()) == ["K100.0", "K120.0", "K80.0"]


def test_vencimento_so_com_series_fora_do_moneyness_nao_conta():
    s = _series(
        _linha("J", vencimento=JUL), _linha("A_LONGE", strike=150.0, vencimento=AGO), _linha("S", vencimento=SET)
    )
    cadeia = o.filtrar_cadeia(s)
    assert sorted(set(cadeia["vencimento"].to_list())) == [JUL, SET]


def test_moneyness_vetorizado_e_spot_nao_positivo_recusado():
    s = _series(_linha("K80", strike=80.0), _linha("K120", strike=120.0))
    assert dict(zip(s["ticker"], s["moneyness"], strict=True)) == {"K80": 0.8, "K120": 1.2}
    assert _series(_linha("A"), spot=None)["moneyness"].to_list() == [None]
    with pytest.raises(ValueError, match="positivo"):
        _series(_linha("A"), spot=Decimal(0))


def test_cadeia_sintetica_gera_exatamente_as_series_esperadas():
    linhas = _linhas(
        _linha("PETRG100", vencimento=JUL), _linha("PETRS100", "put", vencimento=JUL, delta=-0.5),
        _linha("PETRG110", strike=110.0, vencimento=JUL, data=PREGOES[-4]),
        _linha("PETRG130", strike=130.0, vencimento=JUL),  # fora do moneyness
        _linha("PETRG090", strike=90.0, vencimento=JUL, data=PREGOES[-7]),  # sem negócio na janela
        _linha("PETRH100", vencimento=AGO), _linha("PETRT095", "put", strike=95.0, vencimento=AGO),
        _linha("PETRI100", vencimento=SET),  # 1º trimestral depois dos 2 próximos
        _linha("PETRJ100", vencimento=OUT),  # depois: fora
        _linha("PETRL100", vencimento=DEZ),  # 2º trimestral: fora
        _linha("PETRG100W", vencimento=date(2015, 7, 3)),  # semanal: fora
    )  # fmt: skip
    analise = o.analisar(_lida(linhas), D, PREGOES)
    assert [v.data for v in analise.vencimentos] == [JUL, AGO, SET]
    assert [v.trimestral for v in analise.vencimentos] == [False, False, True]
    assert {v.data: sorted(v.series["ticker"].to_list()) for v in analise.vencimentos} == {
        JUL: ["PETRG100", "PETRG110", "PETRS100"],
        AGO: ["PETRH100", "PETRT095"],
        SET: ["PETRI100"],
    }
    assert not analise.sem_series


def test_objeto_sem_series_liquidas():
    vazio = o.analisar(_lida(_linhas()), D, PREGOES)
    assert vazio.sem_series and vazio.vencimentos == () and vazio.proventos.is_empty()
    so_antigas = o.analisar(_lida(_linhas(_linha("A", data=PREGOES[-6]))), D, PREGOES)
    assert so_antigas.sem_series


def test_objeto_sem_negocio_na_janela_nao_tem_spot_nem_cadeia():
    analise = o.analisar(_lida(_linhas(_linha("A")), spot=None), D, PREGOES)
    assert analise.sem_series and analise.spot is None


def test_proventos_ate_o_ultimo_vencimento_mostrado():
    provs = [
        {"tipo": "dividendo", "data_com": date(2015, 6, 20), "data_ex": date(2015, 6, 22), "valor": 0.5},
        {"tipo": "jcp", "data_com": date(2015, 7, 30), "data_ex": None, "valor": 0.2},  # sem data-ex: data-com
        {"tipo": "dividendo", "data_com": date(2015, 8, 30), "data_ex": date(2015, 8, 31), "valor": 0.9},  # depois
    ]
    analise = o.analisar(_lida(_linhas(_linha("J", vencimento=JUL), _linha("A", vencimento=AGO)), provs), D, PREGOES)
    assert analise.proventos["valor"].to_list() == [0.5, 0.2]
    assert (analise.vol21, analise.vol63) == (0.25, None)  # a volatilidade histórica passa pela análise
    sem_vencimento = o.analisar(_lida(_linhas(), provs), D, PREGOES)
    assert sem_vencimento.proventos.is_empty()


# --- volatilidade -------------------------------------------------------------------------------------------------


def test_iv_atm_do_strike_mais_proximo_media_de_call_e_put():
    s = _series(
        _linha("C95", strike=95.0, iv=0.40), _linha("C100", strike=100.0, iv=0.30),
        _linha("P100", "put", strike=100.0, iv=0.32), _linha("C105", strike=105.0, iv=0.20),
        _linha("C101_VELHA", strike=101.0, iv=0.99, data=PREGOES[-2]),  # sem negócio em D: não entra
        _linha("C101_ILIQ", strike=101.0, iv=None, situacao="iliquida"),
    )  # fmt: skip
    strike, iv = o.iv_atm(s, Decimal("101.00"))  # type: ignore[misc]
    assert strike == 100.0 and iv == pytest.approx(0.31)


def test_iv_atm_empate_fica_com_o_menor_strike_e_sem_calculo_e_nulo():
    s = _series(_linha("C98", strike=98.0, iv=0.4), _linha("C102", strike=102.0, iv=0.2))
    assert o.iv_atm(s, SPOT) == (98.0, 0.4)
    assert o.iv_atm(_series(_linha("X", iv=None, situacao="sem_solucao")), SPOT) is None
    assert o.iv_atm(s, None) is None


def test_iv_atm_recusa_mais_de_um_vencimento():
    s = _series(_linha("CJ", vencimento=JUL, iv=0.30), _linha("CA", vencimento=AGO, du=44, iv=0.28))
    with pytest.raises(ValueError, match="único vencimento"):
        o.iv_atm(s, SPOT)


def test_skew_25_delta():
    s = _series(
        _linha("P1", "put", strike=90.0, delta=-0.22, iv=0.35), _linha("P2", "put", strike=93.0, delta=-0.30, iv=0.33),
        _linha("C1", strike=110.0, delta=0.26, iv=0.28), _linha("C2", strike=105.0, delta=0.40, iv=0.29),
    )  # fmt: skip
    assert o.skew_25d(s) == pytest.approx(0.35 - 0.28)


def test_skew_nulo_fora_da_tolerancia_de_delta():
    s = _series(_linha("P1", "put", delta=-0.50, iv=0.35), _linha("C1", delta=0.26, iv=0.28))
    assert o.skew_25d(s) is None


def test_estrutura_a_termo_e_pregoes_por_vencimento():
    linhas = _linhas(
        _linha("J", vencimento=JUL, du=25, iv=0.30), _linha("JP", "put", vencimento=JUL, du=25, iv=0.34),
        _linha("A", vencimento=AGO, du=44, iv=0.28), _linha("S", vencimento=SET, du=68, iv=0.27),
    )  # fmt: skip
    analise = o.analisar(_lida(linhas), D, PREGOES)
    assert [(v.data, v.pregoes) for v in analise.vencimentos] == [(JUL, 25), (AGO, 44), (SET, 68)]
    assert [v.iv_atm for v in analise.vencimentos] == pytest.approx([0.32, 0.28, 0.27])


def _historico(linhas: list[tuple[date, str, date, float, float, float, int]]) -> pl.DataFrame:
    colunas = ["data", "ticker", "vencimento", "strike", "spot", "iv", "du_venc"]
    return pl.DataFrame([dict(zip(colunas, x, strict=True)) for x in linhas], schema=o.SCHEMA_HISTORICO)


def test_iv_de_referencia_troca_de_vencimento_perto_do_vencimento():
    d1, d2 = PREGOES[-2], PREGOES[-1]
    h = _historico([
        (d1, "J100", JUL, 100.0, 100.0, 0.30, 12), (d1, "J105", JUL, 105.0, 100.0, 0.25, 12),
        (d1, "A100", AGO, 100.0, 100.0, 0.40, 30),
        (d2, "J100", JUL, 100.0, 103.0, 0.31, 9),  # menos de 10 pregões: a referência passa a agosto
        (d2, "A100", AGO, 100.0, 103.0, 0.41, 29), (d2, "A105", AGO, 105.0, 103.0, 0.39, 29),
        (d2, "A105P", AGO, 105.0, 103.0, 0.43, 29),
    ])  # fmt: skip
    diaria = o.iv_referencia_diaria(h)
    assert diaria["data"].to_list() == [d1, d2]
    assert diaria["iv"].to_list() == pytest.approx([0.30, 0.41])  # em d2, 105 está a 2 e 100 a 3


def test_iv_de_referencia_ignora_semanal_mesmo_sem_o_mensal_do_mes():
    dia = date(2024, 3, 4)
    h = _historico([
        (dia, "W100", date(2024, 3, 22), 100.0, 100.0, 0.50, 13),  # semanal, sem o mensal de março no histórico
        (dia, "W100P", date(2024, 3, 22), 100.0, 100.0, 0.52, 13),
        (dia, "A100", date(2024, 4, 19), 100.0, 100.0, 0.30, 33),
    ])  # fmt: skip
    assert o.iv_referencia_diaria(h)["iv"].to_list() == pytest.approx([0.30])


def test_percentil():
    assert o.percentil(0.30, [0.1 * (i % 5) for i in range(20)]) is None  # histórico curto
    historico = [i / 100 for i in range(40)]
    assert o.percentil(0.099, historico) == pytest.approx(25.0)
    assert o.percentil(0.39, historico) == 100.0


def test_historico_iv_com_d_e_resumo():
    h = _historico([(p, "J100", JUL, 100.0, 100.0, 0.20 + i / 100, 30) for i, p in enumerate(PREGOES)])
    r = o.historico_iv(h, D)
    assert r.pregoes == 30 and r.atual == pytest.approx(0.49) and r.percentil == 100.0
    assert r.minimo == pytest.approx(0.20) and r.maximo == pytest.approx(0.49)  # a janela inclui D
    assert r.mediana == pytest.approx(0.345)
    vazio = o.historico_iv(h.head(0), D)
    assert (vazio.pregoes, vazio.atual, vazio.minimo, vazio.mediana, vazio.maximo) == (0, None, None, None, None)
    sem_d = o.historico_iv(h.filter(pl.col("data") < D), D)
    assert sem_d.atual is None and sem_d.percentil is None and sem_d.pregoes == 29
