"""Cada linha da tabela "Cálculo de liberado_em" da techspec, caso a caso."""

from datetime import date, time, timedelta

import polars as pl
import pytest

from mercado.regras.calendario import Calendario, CalendarioIndisponivel, Feriados
from mercado.regras.liberacao import (
    DEFASAGEM_IBGE,
    FECHAMENTO,
    FIM_DO_DIA,
    HORA_FOCUS,
    HORA_IBGE,
    PREGAO_DIVULGACAO_IPCA,
    ProdutoIbge,
    divulgacao_aproximada_ibge,
    expr_liberado_no_pregao,
    fim_do_mes,
    liberacoes_por_data,
    liberado_em,
    liberado_entrega_cvm,
    liberado_ibge,
    liberado_meta_selic,
    liberado_provento,
    provento_liberado_depois_da_data_com,
    publicacao_focus,
)

# Datas de 2026 usadas (semana de 2026-02-09 a 2026-02-20 tem Carnaval na segunda e na terça 16–17).
SEG, TER, QUA, QUI, SEX, SAB, DOM = (date(2026, 1, 5) + timedelta(n) for n in range(7))


def _dias_uteis(inicio: date, fim: date) -> list[date]:
    return [inicio + timedelta(n) for n in range((fim - inicio).days + 1) if (inicio + timedelta(n)).weekday() < 5]


@pytest.fixture
def cal() -> Calendario:
    """Pregões passados de 05/01 a 30/01/2026 (COTAHIST fictício, sem 08/01: dia útil sem pregão) e a
    projeção de 2026 com Carnaval (16–17/02), Tiradentes (21/04) e o fim de ano."""
    feriados = Feriados(
        {
            2026: frozenset(
                {date(2026, 2, 16), date(2026, 2, 17), date(2026, 4, 21), date(2026, 12, 24), date(2026, 12, 25)}
            ),
            2027: frozenset({date(2027, 1, 1)}),
        }
    )
    passados = [d for d in _dias_uteis(date(2026, 1, 5), date(2026, 1, 30)) if d != QUI]
    return Calendario(passados, feriados)


# --- regra geral -------------------------------------------------------------------------------


def test_fechamento_e_17h() -> None:
    assert time(17, 0) == FECHAMENTO


@pytest.mark.parametrize(
    ("publicado", "esperado"),
    [
        (SEG, TER),  # dia útil -> pregão seguinte
        (QUA, SEX),  # 08/01 não teve pregão no COTAHIST: pula para sexta
        (SEX, date(2026, 1, 12)),  # sexta -> segunda
        (SAB, date(2026, 1, 12)),  # sábado -> segunda
        (DOM, date(2026, 1, 12)),
        (date(2026, 2, 13), date(2026, 2, 18)),  # sexta antes do Carnaval -> quarta-feira de cinzas
        (date(2026, 4, 20), date(2026, 4, 22)),  # véspera de Tiradentes -> dia seguinte ao feriado
        (date(2026, 12, 23), date(2026, 12, 28)),  # véspera de Natal sem pregão: 24, 25 e fim de semana
        (date(2026, 1, 30), date(2026, 2, 2)),  # último pregão do COTAHIST -> primeiro pregão projetado
    ],
)
def test_data_sem_hora_libera_no_proximo_pregao_apos_a_publicacao(
    cal: Calendario, publicado: date, esperado: date
) -> None:
    """Demonstrações, IPE, avisos, proventos e IBGE antes de 2017: só a data, sem hora."""
    assert liberado_em(publicado, None, cal) == esperado


def test_hora_ate_o_fechamento_num_pregao_libera_no_proprio_pregao(cal: Calendario) -> None:
    assert liberado_em(TER, time(9, 0), cal) == TER
    assert liberado_em(TER, FECHAMENTO, cal) == TER


def test_hora_depois_do_fechamento_libera_no_proximo_pregao(cal: Calendario) -> None:
    assert liberado_em(TER, time(17, 0, 1), cal) == QUA
    assert liberado_em(TER, time(21, 45), cal) == QUA


def test_hora_conhecida_fora_de_pregao_libera_no_proximo_pregao(cal: Calendario) -> None:
    assert liberado_em(SAB, time(9, 0), cal) == date(2026, 1, 12)
    assert liberado_em(QUI, time(9, 0), cal) == SEX  # dia útil sem pregão no COTAHIST
    assert liberado_em(date(2026, 2, 16), time(9, 0), cal) == date(2026, 2, 18)  # feriado projetado


def test_antes_do_primeiro_pregao_conhecido_nao_ha_calendario(cal: Calendario) -> None:
    with pytest.raises(CalendarioIndisponivel):
        liberado_em(date(2026, 1, 2), None, cal)
    with pytest.raises(CalendarioIndisponivel):
        liberado_em(date(2026, 1, 2), time(9, 0), cal)


def test_ano_sem_feriados_cadastrados_nao_e_projetado(cal: Calendario) -> None:
    with pytest.raises(CalendarioIndisponivel):
        liberado_em(date(2028, 3, 1), None, cal)


# --- uma linha da tabela por teste ------------------------------------------------------------


def test_precos_opcoes_e_indices_liberados_no_proprio_pregao(cal: Calendario) -> None:
    datas = pl.Series("data", [SEG, TER, date(2026, 1, 30)])
    liberados = pl.select(expr_liberado_no_pregao(pl.lit(datas))).to_series()
    assert liberados.to_list() == datas.to_list()
    # Equivale à regra geral com hora = fechamento num pregão.
    assert all(liberado_em(d, FECHAMENTO, cal) == d for d in datas)


def test_demonstracoes_ipe_e_avisos_sem_hora(cal: Calendario) -> None:
    # DT_RECEB numa sexta: só entra na segunda, mesmo que tenha sido entregue antes das 17h.
    assert liberado_em(SEX, None, cal) == date(2026, 1, 12)


def test_entrega_na_cvm_libera_no_pregao_seguinte(cal: Calendario) -> None:
    assert liberado_entrega_cvm(QUA, cal) == SEX  # quinta (QUI) não teve pregão
    assert liberado_entrega_cvm(SEX, cal) == date(2026, 1, 12)
    assert liberado_entrega_cvm(SAB, cal) == date(2026, 1, 12)
    assert liberado_entrega_cvm(date(2026, 2, 13), cal) == date(2026, 2, 18)  # projeção: pula o Carnaval
    # antes do primeiro pregão conhecido: o primeiro pregão (conservador, como nos proventos)
    assert liberado_entrega_cvm(date(2025, 12, 20), cal) == SEG


def test_liberacoes_por_data_aplica_a_regra_uma_vez_por_data_e_preserva_nulos(cal: Calendario) -> None:
    chamadas: list[date] = []

    def regra(d: date) -> date:
        chamadas.append(d)
        return liberado_entrega_cvm(d, cal)

    datas = pl.Series("publicado_em", [SEX, SEX, None, QUA, SEX], dtype=pl.Date())
    liberadas = liberacoes_por_data(datas, regra)
    assert liberadas.name == "publicado_em" and liberadas.dtype == pl.Date()
    assert liberadas.to_list() == [date(2026, 1, 12), date(2026, 1, 12), None, SEX, date(2026, 1, 12)]
    assert sorted(chamadas) == [QUA, SEX]
    assert liberacoes_por_data(pl.Series("x", [], dtype=pl.Date()), regra).to_list() == []


def test_proventos_pela_aprovacao_com_alerta_se_liberado_depois_da_data_com(cal: Calendario) -> None:
    aprovacao = TER
    liberado = liberado_em(aprovacao, None, cal)
    assert liberado == QUA
    assert provento_liberado_depois_da_data_com(liberado, data_com=TER)
    assert not provento_liberado_depois_da_data_com(liberado, data_com=QUA)
    assert not provento_liberado_depois_da_data_com(liberado, data_com=date(2026, 1, 20))


def test_liberado_provento_e_o_pregao_seguinte_a_aprovacao(cal: Calendario) -> None:
    assert liberado_provento(TER, cal) == QUA
    assert liberado_provento(SEX, cal) == date(2026, 1, 12)
    assert liberado_provento(date(2026, 2, 13), cal) == date(2026, 2, 18)  # projeção: pula o Carnaval


def test_aprovacao_antes_do_primeiro_pregao_libera_no_primeiro_pregao(cal: Calendario) -> None:
    """Conservador: o pregão seguinte à aprovação nunca é depois do primeiro pregão conhecido."""
    assert liberado_provento(date(2025, 12, 20), cal) == SEG
    assert liberado_provento(date(2026, 1, 4), cal) == SEG
    with pytest.raises(CalendarioIndisponivel):
        liberado_em(date(2025, 12, 20), None, cal)


@pytest.mark.parametrize(
    ("coleta", "publicacao"),
    [
        (SEX, date(2026, 1, 12)),  # coleta de sexta, publicada na segunda
        (SEG, date(2026, 1, 12)),  # qualquer dia da semana de coleta -> 1º pregão da semana seguinte
        (date(2026, 2, 13), date(2026, 2, 18)),  # segunda e terça de Carnaval: quarta
        (date(2026, 1, 9), date(2026, 1, 12)),
    ],
)
def test_focus_publicado_no_primeiro_pregao_da_semana_seguinte(cal: Calendario, coleta: date, publicacao: date) -> None:
    assert publicacao_focus(coleta, cal) == publicacao
    # 8h30 é antes do fechamento: liberado no próprio pregão da publicação.
    assert liberado_em(publicacao, HORA_FOCUS, cal) == publicacao


def test_focus_da_semana_com_dia_util_sem_pregao(cal: Calendario) -> None:
    # Semana de 05/01 tem 08/01 sem pregão; a publicação continua na segunda seguinte.
    assert publicacao_focus(QUA, cal) == date(2026, 1, 12)


def test_ibge_com_calendario_libera_no_pregao_da_divulgacao(cal: Calendario) -> None:
    assert liberado_em(TER, HORA_IBGE, cal) == TER
    # Divulgação num feriado (raro) só vale no pregão seguinte.
    assert liberado_em(date(2026, 4, 21), HORA_IBGE, cal) == date(2026, 4, 22)


def test_ibge_aproximado_antes_de_2017_e_sem_hora(cal: Calendario) -> None:
    # A defasagem fixa (RF-18a) dá só uma data: vale a regra geral.
    assert liberado_em(SEG, None, cal) == TER


def test_meta_selic_liberada_na_data_e_descartada_se_futura() -> None:
    hoje = date(2026, 10, 9)
    assert liberado_meta_selic(date(2026, 9, 18), hoje=hoje) == date(2026, 9, 18)
    assert liberado_meta_selic(hoje, hoje=hoje) == hoje
    assert liberado_meta_selic(hoje + timedelta(days=1), hoje=hoje) is None  # vigência futura: descartar
    # Sábado: a série SGS 432 é diária; vale a própria data (a vigência não depende de pregão).
    assert liberado_meta_selic(date(2026, 10, 3), hoje=hoje) == date(2026, 10, 3)


@pytest.mark.parametrize("publicado", [SEG, SEX, date(2026, 12, 23)])
def test_cdi_selic_diaria_ptax_tesouro_e_anbima_no_fim_do_dia(cal: Calendario, publicado: date) -> None:
    assert liberado_em(publicado, FIM_DO_DIA, cal) == liberado_em(publicado, None, cal)
    assert liberado_em(publicado, FIM_DO_DIA, cal) > publicado


def test_fim_do_dia_e_depois_do_fechamento() -> None:
    assert FIM_DO_DIA > FECHAMENTO
    assert FECHAMENTO > HORA_IBGE > HORA_FOCUS


# --- IBGE: calendário oficial ou defasagem fixa (RF-18a) ---------------------------------------


def test_defasagens_fixas_do_rf18a() -> None:
    assert PREGAO_DIVULGACAO_IPCA == 15
    assert {
        ProdutoIbge.PIB: timedelta(days=70),
        ProdutoIbge.PNAD_MENSAL: timedelta(days=45),
        ProdutoIbge.PNAD_TRIMESTRAL: timedelta(days=70),
    } == DEFASAGEM_IBGE


def test_ipca_aproximado_no_15o_pregao_do_mes_seguinte(cal: Calendario) -> None:
    # Fevereiro de 2026 (projetado) tem Carnaval em 16–17: 2–6, 9–13, 18–20, 23, 24 -> 24/02 é o 15º.
    assert divulgacao_aproximada_ibge(ProdutoIbge.IPCA, date(2026, 1, 31), cal) == date(2026, 2, 24)


def test_ipca_aproximado_de_dezembro_cai_em_janeiro_do_ano_seguinte(cal: Calendario) -> None:
    # Janeiro de 2027: só 01/01 é feriado cadastrado -> 4–8 (5), 11–15 (10), 18–22 (15).
    assert divulgacao_aproximada_ibge(ProdutoIbge.IPCA, date(2026, 12, 31), cal) == date(2027, 1, 22)


@pytest.mark.parametrize(
    ("produto", "fim_periodo", "esperado"),
    [
        (ProdutoIbge.PIB, date(2025, 12, 31), date(2026, 3, 11)),  # 70 dias depois do trimestre
        (ProdutoIbge.PNAD_MENSAL, date(2025, 12, 31), date(2026, 2, 14)),  # 45 dias depois do trimestre móvel
        (ProdutoIbge.PNAD_TRIMESTRAL, date(2025, 12, 31), date(2026, 3, 11)),
    ],
)
def test_pib_e_pnad_aproximados_por_dias_corridos(
    cal: Calendario, produto: ProdutoIbge, fim_periodo: date, esperado: date
) -> None:
    assert divulgacao_aproximada_ibge(produto, fim_periodo, cal) == esperado


def test_fim_de_periodo_que_nao_e_fim_de_mes_e_recusado(cal: Calendario) -> None:
    with pytest.raises(ValueError, match="último dia"):
        divulgacao_aproximada_ibge(ProdutoIbge.PIB, date(2025, 12, 30), cal)


def test_liberado_ibge_do_calendario_vale_no_pregao_da_divulgacao(cal: Calendario) -> None:
    assert liberado_ibge(TER, aproximada=False, cal=cal) == TER  # 9h, antes do fechamento
    assert liberado_ibge(SAB, aproximada=False, cal=cal) == date(2026, 1, 12)
    assert liberado_ibge(date(2026, 2, 16), aproximada=False, cal=cal) == date(2026, 2, 18)


def test_liberado_ibge_aproximado_vale_no_pregao_seguinte(cal: Calendario) -> None:
    """A data da defasagem fixa não tem hora: regra geral das datas sem hora."""
    assert liberado_ibge(TER, aproximada=True, cal=cal) == QUA
    assert liberado_ibge(date(2026, 2, 24), aproximada=True, cal=cal) == date(2026, 2, 25)


def test_fim_do_mes() -> None:
    assert fim_do_mes(2024, 2) == date(2024, 2, 29)
    assert fim_do_mes(2025, 2) == date(2025, 2, 28)
    assert fim_do_mes(2025, 12) == date(2025, 12, 31)
