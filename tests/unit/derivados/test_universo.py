"""Universo mensal: janela de pregões anteriores ao 1º do mês, elegibilidade por presença, deslistados e objetos de
opções, com o resultado calculado à mão."""

from datetime import date
from decimal import Decimal
from pathlib import Path

import polars as pl
import pytest
from fakes import linhas_canonicas as lc

from mercado.config import UniversoConfig
from mercado.derivados.universo import (
    Janela,
    calcular_universo,
    carregar_universo,
    pregoes_de_referencia,
    universo_do_mes,
)
from mercado.pit.base_em import BaseEm
from mercado.regras.calendario import Calendario, Feriados
from mercado.tabelas.schemas import UNIVERSO

D = Decimal
JANELA = (date(2024, 2, 23), date(2024, 2, 26), date(2024, 2, 27), date(2024, 2, 28), date(2024, 2, 29))
REFERENCIA = date(2024, 3, 1)
PARAMS = UniversoConfig(janela_pregoes=5, presenca_minima=0.8, acoes_etfs=2, objetos_opcoes=1)


def _janela(precos: list[dict], opcoes: list[dict]) -> Janela:
    p = lc.precos(precos).select("data", "ticker", "isin", "classe", "vol_financeiro", "qualidade", "carga_id")
    o = lc.opcoes(opcoes).select("data", "objeto_ticker", "vol_financeiro", "qualidade")
    return Janela(date(2024, 3, 1), REFERENCIA, JANELA, p, o)


def _dias(ticker: str, dias: tuple[date, ...], vol: str, **kw: object) -> list[dict]:
    return [lc.preco(d, ticker, "10", vol=vol, **kw) for d in dias]  # type: ignore[arg-type]


def _opcoes(objeto: str, dias: tuple[date, ...], vol: str, **kw: object) -> list[dict]:
    return [lc.opcao(d, f"{objeto[:4]}C{i}", objeto, vol=vol, **kw) for i, d in enumerate(dias)]  # type: ignore[arg-type]


def test_universo_calculado_a_mao() -> None:
    precos = [
        *_dias("AAAA3", JANELA, "100"),  # total 500, presença 1
        *_dias("BBBB4", JANELA[1:-1], "200"),  # total 800, presença 0,8 (elegível no limite)
        lc.preco(JANELA[-1], "BBBB4", "10", vol="200", qualidade="revisado"),  # um preço revisado na janela
        *_dias("CCCC3", JANELA[2:], "1000"),  # maior volume, mas presença 0,6: inelegível
        *_dias("ETFX11", JANELA, "50", classe="etf"),  # total 250
        *_dias("FIIX11", JANELA, "9999", classe="fii"),  # FII não entra
        *_dias("DLST3", JANELA, "150"),  # deslistado depois da janela: entra enquanto negociava
        lc.preco(REFERENCIA, "CCCC3", "10", vol="999999"),  # o próprio pregão de referência nunca entra
        lc.preco(REFERENCIA, "DLST3", "10", qualidade="aproximado"),  # nem a qualidade dele
    ]
    opcoes = [
        *_opcoes("AAAA3", JANELA[:-1], "10"),  # 50 em opções, presença 1: o objeto
        lc.opcao(JANELA[-1], "AAAAC9", "AAAA3", vol="10", qualidade="aproximado"),  # pior que os preços dele
        *_opcoes("ETFX11", JANELA[1:], "5"),  # 20, presença 0,8
        *_opcoes("CCCC3", JANELA[3:], "1000"),  # presença 0,4: inelegível
    ]
    df = calcular_universo(_janela(precos, opcoes), PARAMS)
    assert df.schema == UNIVERSO
    linhas = {r["ticker"]: r for r in df.iter_rows(named=True)}
    assert list(linhas) == ["AAAA3", "BBBB4", "DLST3"]
    assert (linhas["BBBB4"]["posicao"], linhas["DLST3"]["posicao"], linhas["AAAA3"]["posicao"]) == (1, 2, 3)
    assert [linhas[t]["acoes_etfs"] for t in linhas] == [False, True, True]
    assert [linhas[t]["objeto_opcoes"] for t in linhas] == [True, False, False]
    assert linhas["BBBB4"]["vol_medio"] == D("160.00") and linhas["BBBB4"]["presenca"] == pytest.approx(0.8)
    assert linhas["AAAA3"]["vol_medio"] == D("100.00") and linhas["AAAA3"]["vol_medio_opcoes"] == D("10.00")
    assert (linhas["AAAA3"]["posicao_opcoes"], linhas["AAAA3"]["presenca_opcoes"]) == (1, 1.0)
    assert linhas["DLST3"]["posicao_opcoes"] is None and linhas["DLST3"]["vol_medio_opcoes"] is None
    # a pior qualidade das linhas usadas na janela: as de preço e as das opções sobre o ticker
    assert [linhas[t]["qualidade"] for t in linhas] == ["aproximado", "revisado", "original"]
    assert set(df["mes"]) == {date(2024, 3, 1)}
    assert set(df["publicado_em"]) == set(df["liberado_em"]) == {REFERENCIA}


def test_empate_no_volume_desempata_pelo_ticker_e_classe_vem_do_ultimo_pregao() -> None:
    precos = [
        *_dias("ZZZZ3", JANELA, "100"),
        *_dias("YYYY3", JANELA, "100"),
        *_dias("XXXX11", JANELA[:-1], "100", classe="fundo"),
        lc.preco(JANELA[-1], "XXXX11", "10", vol="100", classe="etf"),  # reclassificado como ETF no fim da janela
    ]
    df = calcular_universo(_janela(precos, []), PARAMS)
    assert df.select("ticker", "posicao", "classe").rows() == [("XXXX11", 1, "etf"), ("YYYY3", 2, "acao")]


def test_objeto_de_opcoes_sem_negocio_a_vista_na_janela_fica_fora() -> None:
    df = calcular_universo(_janela(_dias("AAAA3", JANELA, "100"), _opcoes("SEMV3", JANELA, "999")), PARAMS)
    assert df["ticker"].to_list() == ["AAAA3"]
    assert not df["objeto_opcoes"].any()


def _calendario(pregoes: list[date]) -> Calendario:
    return Calendario(pregoes, Feriados({}))


def test_pregoes_de_referencia_sao_o_primeiro_pregao_de_cada_mes() -> None:
    pregoes = [date(2024, 1, 2), date(2024, 1, 3), date(2024, 2, 1), date(2024, 2, 2), date(2024, 3, 4)]
    cal = _calendario(pregoes)
    assert pregoes_de_referencia(cal, date(2024, 1, 1), date(2024, 3, 4)) == [date(2024, 2, 1), date(2024, 3, 4)]
    # janeiro começa antes do primeiro pregão conhecido (02/01): não dá para saber se 02/01 foi o primeiro do mês
    assert pregoes_de_referencia(cal, date(2024, 2, 2), date(2024, 3, 4)) == [date(2024, 3, 4)]
    # nem quando o primeiro pregão conhecido cai no dia 1: o calendário não sabe se houve pregão antes
    cal = _calendario([date(2024, 2, 1), date(2024, 2, 2), date(2024, 3, 1)])
    assert pregoes_de_referencia(cal, date(2024, 1, 1), date(2024, 3, 29)) == [date(2024, 3, 1)]
    assert pregoes_de_referencia(cal, date(2024, 1, 1), date(2024, 1, 31)) == []


# --- pela BaseEm --------------------------------------------------------------------------------


def _pregoes_uteis(inicio: date, fim: date) -> list[date]:
    dias = pl.date_range(inicio, fim, eager=True).to_list()
    return [d for d in dias if d.weekday() < 5]


@pytest.fixture
def base_dois_meses(tmp_path: Path):
    """Pregões de 01/2024 a 03/2024: AAAA3 negocia sempre; NOVO3 só começa em 01/03 (com volume enorme);
    SAIU3 negocia até 29/02 e é deslistada."""
    dias = _pregoes_uteis(date(2024, 1, 2), date(2024, 3, 29))  # 01/01 é feriado
    linhas = []
    for d in dias:
        linhas.append(lc.preco(d, "AAAA3", "10", vol="100", carga_id="c2" if d.month == 3 else "c1"))
        if d < date(2024, 3, 1):
            linhas.append(lc.preco(d, "SAIU3", "10", vol="300"))
        else:
            linhas.append(lc.preco(d, "NOVO3", "10", vol="99999"))
    cfg = lc.base(tmp_path, {"pregoes": lc.pregoes(dias), "precos": lc.precos(linhas)})
    return cfg, _calendario(dias)


def test_universo_pela_base_usa_so_pregoes_anteriores_a_referencia(base_dois_meses) -> None:
    cfg, cal = base_dois_meses
    cfg = cfg.model_copy(update={"universo": UniversoConfig(janela_pregoes=20, presenca_minima=0.9, acoes_etfs=2)})
    marco = universo_do_mes(cfg, cal, date(2024, 3, 1))
    assert marco is not None
    # NOVO3 (só negocia a partir de 01/03) não entra; SAIU3 (deslistada em março) entra
    assert marco["ticker"].to_list() == ["AAAA3", "SAIU3"]
    assert marco["carga_id"].unique().to_list() == ["c1"]  # nenhuma linha de março foi lida
    # janela de 20 pregões: em 01/02 só há 22 pregões antes; em 02/01, nenhum
    assert universo_do_mes(cfg, cal, date(2024, 2, 1)) is not None
    assert (
        universo_do_mes(cfg.model_copy(update={"universo": UniversoConfig(janela_pregoes=23)}), cal, date(2024, 2, 1))
        is None
    )


def test_carregar_universo_grava_os_meses_e_base_em_devolve_o_vigente(base_dois_meses) -> None:
    cfg, cal = base_dois_meses
    cfg = cfg.model_copy(update={"universo": UniversoConfig(janela_pregoes=20, presenca_minima=0.9, acoes_etfs=1)})
    resumo = carregar_universo(cfg, cal, date(2024, 1, 1), date(2024, 3, 29))
    assert resumo.meses == [date(2024, 2, 1), date(2024, 3, 1)]
    assert resumo.sem_janela == []  # janeiro começa antes do 1º pregão conhecido: nem é mês de referência
    with BaseEm(date(2024, 2, 29), cfg=cfg) as b:
        fev = b.universo()
    with BaseEm(date(2024, 3, 1), cfg=cfg) as b:
        mar = b.universo()
        todos = b.sql("SELECT DISTINCT mes FROM universo ORDER BY mes")["mes"].to_list()
    assert fev["mes"].unique().to_list() == [date(2024, 2, 1)] and fev["ticker"].to_list() == ["SAIU3"]
    assert mar["mes"].unique().to_list() == [date(2024, 3, 1)]
    assert todos == [date(2024, 2, 1), date(2024, 3, 1)]
    with BaseEm(date(2024, 1, 31), cfg=cfg) as b:
        assert b.universo().height == 0  # antes do primeiro Universo liberado
