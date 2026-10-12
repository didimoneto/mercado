import csv
import math
from datetime import date, timedelta
from decimal import Decimal
from pathlib import Path
from typing import get_args

import polars as pl
import pytest

from mercado.regras.calendario import Calendario, Feriados
from mercado.regras.opcoes import (
    DIAS_UTEIS_ANO,
    Estilo,
    TipoOpcao,
    anos_uteis,
    dias_uteis_ate_vencimento,
    dividendo_ate_vencimento,
    eh_vencimento_mensal,
    eh_vencimento_mensal_aproximado,
    eh_vencimento_trimestral,
    exercicio_antecipado_por_dividendo,
    exercicio_no_vencimento,
    expr_eh_opcao_de_acao,
    expr_estilo,
    expr_moneyness,
    expr_tipo,
    moneyness,
    regra_vencimento,
    taxa_do_cdi,
    ultimo_pregao_negociacao,
    valor_intrinseco,
    vencimento_nominal,
    vencimento_padrao,
)

FIXTURES = Path(__file__).parents[2] / "fixtures" / "cotahist"


def estilo(nomres: str, ticker: str) -> str | None:
    """Avalia `expr_estilo` numa linha."""
    valor = pl.select(expr_estilo(pl.lit(nomres, pl.String), pl.lit(ticker, pl.String))).item()
    assert valor is None or valor in get_args(Estilo)
    return None if valor is None else str(valor)


@pytest.mark.parametrize(
    ("nomres", "ticker", "esperado"),
    [
        ("PETR", "PETRJ31", "americana"),
        ("PETRE", "PETRJ383", "europeia"),
        ("PETRE  FM", "PETRW601", "europeia"),
        ("PETR    /EJ", "PETRB22", "americana"),
        ("PETRE    /ED", "PETRO360", "europeia"),
        ("VALE", "VALEA450", "americana"),  # raiz terminada em E continua americana
        ("VALEE", "VALEM500", "europeia"),
        ("BRAVA", "BRAVD45", "americana"),  # raiz de 5 letras no NOMRES (2024)
        ("BRAVAE", "BRAVM281", "europeia"),
        ("AZZASE 21", "AZZAV540", "europeia"),
    ],
)
def test_estilo_pelo_nomres(nomres: str, ticker: str, esperado: str) -> None:
    assert estilo(nomres, ticker) == esperado


def test_estilo_vazio_e_nulo() -> None:
    assert estilo("", "PETRJ31") is None


def test_estilo_confere_com_o_optnstyle_da_b3() -> None:
    # Evidência: InstrumentsConsolidated de 2026-10-08 (OptnStyle) para as opções da fixture diária.
    with (FIXTURES / "b3_instrumentos_20261008.csv").open(encoding="utf-8") as arquivo:
        b3 = {linha["ticker"]: linha["estilo"] for linha in csv.DictReader(arquivo, delimiter=";")}
    linhas = (FIXTURES / "COTAHIST_D08102026.TXT").read_text(encoding="ascii").splitlines()[1:-1]
    opcoes = [(linha[12:24].strip(), linha[27:39]) for linha in linhas if linha[10:12] in ("78", "82")]
    assert len(opcoes) >= 9
    mapa = {"AMER": "americana", "EURO": "europeia"}
    for ticker, nomres in opcoes:
        assert estilo(nomres, ticker) == mapa[b3[ticker]], ticker


def test_expr_estilo_e_tipo_vetorizados() -> None:
    df = pl.DataFrame({"nomres": ["PETR", "PETRE  FM"], "ticker": ["PETRJ31", "PETRW601"], "tpmerc": ["070", "080"]})
    out = df.select(e=expr_estilo(pl.col("nomres"), pl.col("ticker")), t=expr_tipo(pl.col("tpmerc")))
    assert out["e"].to_list() == ["americana", "europeia"]
    assert out["t"].to_list() == ["call", "put"]


def test_tipo_por_mercado_e_nulo_fora_das_opcoes() -> None:
    df = pl.DataFrame({"tpmerc": ["070", "080", "010"]})
    tipos = df.select(t=expr_tipo(pl.col("tpmerc")))["t"].to_list()
    assert tipos == ["call", "put", None]
    assert set(tipos[:2]) == set(get_args(TipoOpcao))


def test_so_opcoes_sobre_acoes_e_etfs_entram() -> None:
    df = pl.DataFrame(
        {
            "tpmerc": ["070", "080", "070", "080", "010", "070"],
            "codbdi": ["78", "82", "74", "75", "78", None],
        }
    )
    out = df.select(o=expr_eh_opcao_de_acao(pl.col("tpmerc"), pl.col("codbdi")))["o"].to_list()
    # índice (74/75) fica fora; mercado à vista com CODBDI 78 não é opção
    assert [bool(v) for v in out] == [True, True, False, False, False, False]


def test_dias_uteis_ate_o_vencimento_atravessando_feriado() -> None:
    cal = Calendario([date(2026, 10, 30)], Feriados({2026: frozenset({date(2026, 11, 2), date(2026, 11, 20)})}))
    # Sexta 30/10 -> vencimento sexta 06/11: 03, 04, 05, 06 (02/11 é Finados)
    assert dias_uteis_ate_vencimento(date(2026, 10, 30), date(2026, 11, 6), cal) == 4
    # Vencimento num feriado (20/11): conta até o pregão anterior
    assert dias_uteis_ate_vencimento(date(2026, 11, 16), date(2026, 11, 20), cal) == 3
    assert dias_uteis_ate_vencimento(date(2026, 11, 6), date(2026, 11, 6), cal) == 0
    with pytest.raises(ValueError, match="vencida"):
        dias_uteis_ate_vencimento(date(2026, 11, 9), date(2026, 11, 6), cal)


def test_tempo_ate_o_vencimento_em_anos_de_252_dias_uteis() -> None:
    assert DIAS_UTEIS_ANO == 252
    assert anos_uteis(252) == 1.0
    assert anos_uteis(21) == pytest.approx(1 / 12)
    with pytest.raises(ValueError):
        anos_uteis(-1)


def test_taxa_do_cdi_desconta_como_o_cdi_composto_por_dia_util() -> None:
    # CDI de 0,040168% ao dia (~10,65% ao ano): exp(-r * du/252) = (1 + cdi)^-du
    r = taxa_do_cdi(Decimal("0.040168"))
    assert math.exp(-r * anos_uteis(63)) == pytest.approx((1 + 0.00040168) ** -63, rel=1e-12)
    assert pytest.approx(math.exp(r) - 1, rel=1e-12) == (1 + 0.00040168) ** 252 - 1
    assert taxa_do_cdi(Decimal(0)) == 0.0
    with pytest.raises(ValueError):
        taxa_do_cdi(Decimal(-100))


def test_dividendo_entra_so_com_data_ex_depois_de_d_ate_o_vencimento() -> None:
    d, venc = date(2024, 3, 1), date(2024, 3, 15)
    assert not dividendo_ate_vencimento(d, date(2024, 3, 1), venc)  # data-ex em D: o fechamento de D já é ex
    assert dividendo_ate_vencimento(d, date(2024, 3, 4), venc)
    assert dividendo_ate_vencimento(d, venc, venc)  # o objeto do vencimento já sai sem o provento
    assert not dividendo_ate_vencimento(d, date(2024, 3, 18), venc)


def test_moneyness_e_strike_sobre_spot() -> None:
    assert moneyness(Decimal("38.5"), Decimal("35")) == pytest.approx(1.1)
    with pytest.raises(ValueError):
        moneyness(Decimal(10), Decimal(0))


def test_expr_moneyness_vetorizado_e_spot_positivo() -> None:
    df = pl.DataFrame({"strike": [28.0, 35.0, 38.5]})
    assert df.select(expr_moneyness(pl.col("strike"), Decimal("35")))["strike"].to_list() == pytest.approx(
        [0.8, 1.0, 1.1]
    )
    for spot in (Decimal(0), Decimal(-1)):
        with pytest.raises(ValueError, match="positivo"):
            expr_moneyness(pl.col("strike"), spot)


# --- Vencimento e exercício por época (backtest, Tarefa 1.0) ---------------------------------------------

# Dias de semana sem pregão usados nos casos abaixo (feriados reais).
_SEM_PREGAO = {
    date(2010, 2, 15),  # carnaval
    date(2010, 2, 16),
    date(2012, 2, 20),  # carnaval
    date(2012, 2, 21),
    date(2014, 4, 18),  # Sexta-feira Santa
    date(2014, 4, 21),  # Tiradentes (3ª segunda)
    date(2015, 2, 16),  # carnaval
    date(2015, 2, 17),
    date(2021, 2, 15),  # carnaval
    date(2021, 2, 16),
    date(2022, 4, 15),  # Sexta-feira Santa (3ª sexta)
    date(2026, 11, 20),  # Consciência Negra (3ª sexta)
}


@pytest.fixture(scope="module")
def cal_historico() -> Calendario:
    inicio, fim = date(2010, 1, 4), date(2026, 12, 31)
    dias = [inicio + timedelta(days=i) for i in range((fim - inicio).days + 1)]
    pregoes = [d for d in dias if d.weekday() < 5 and d not in _SEM_PREGAO]
    return Calendario(pregoes, Feriados({}))


@pytest.mark.parametrize(
    ("ano", "mes", "esperado"),
    [
        (2010, 1, date(2010, 1, 18)),  # 3ª segunda
        (2021, 4, date(2021, 4, 19)),  # último vencimento na segunda
        (2021, 5, date(2021, 5, 21)),  # primeiro na 3ª sexta
        (2026, 10, date(2026, 10, 16)),
    ],
)
def test_vencimento_nominal_por_epoca(ano: int, mes: int, esperado: date) -> None:
    assert vencimento_nominal(ano, mes) == esperado


@pytest.mark.parametrize(
    ("ano", "mes", "esperado"),
    [
        (2020, 6, date(2020, 6, 15)),  # sem feriado: a própria 3ª segunda
        (2014, 4, date(2014, 4, 22)),  # 3ª segunda feriado: pregão seguinte (DATVEN real)
        (2022, 4, date(2022, 4, 14)),  # 3ª sexta feriado: pregão anterior (DATVEN real)
        (2026, 11, date(2026, 11, 19)),
        (2010, 2, date(2010, 2, 8)),  # carnaval: exceções da B3 conferidas no DATVEN
        (2012, 2, date(2012, 2, 13)),
        (2015, 2, date(2015, 2, 9)),
        (2021, 2, date(2021, 2, 22)),
    ],
)
def test_vencimento_padrao_com_feriado(cal_historico: Calendario, ano: int, mes: int, esperado: date) -> None:
    assert vencimento_padrao(ano, mes, cal_historico) == esperado


@pytest.mark.parametrize(
    ("vencimento", "mensal"),
    [
        (date(2020, 6, 15), True),  # 3ª segunda sem feriado
        (date(2014, 4, 22), True),  # 3ª segunda feriado: o pregão seguinte
        (date(2014, 4, 21), False),  # a data nominal sem pregão não é o vencimento
        (date(2022, 4, 14), True),  # 3ª sexta feriado: o pregão anterior
        (date(2021, 2, 22), True),  # exceção de carnaval da B3
        (date(2021, 2, 15), False),
        (date(2023, 6, 16), True),  # 3ª sexta
        (date(2023, 6, 9), False),  # semanal (2ª sexta)
        (date(2023, 6, 23), False),  # semanal (4ª sexta)
    ],
)
def test_eh_vencimento_mensal(cal_historico: Calendario, vencimento: date, mensal: bool) -> None:
    assert eh_vencimento_mensal(vencimento, cal_historico) is mensal


@pytest.mark.parametrize(
    ("vencimento", "mensal"),
    [
        (date(2020, 6, 15), True),  # 3ª segunda sem feriado
        (date(2014, 4, 22), True),  # 3ª segunda feriado (Tiradentes): o pregão seguinte, DATVEN real
        (date(2022, 4, 14), True),  # 3ª sexta feriado (Sexta-feira Santa): o pregão anterior, DATVEN real
        (date(2017, 2, 22), True),  # caso hipotético: nominal + 2 dias continua dentro da tolerância
        (date(2021, 2, 22), True),  # exceção de carnaval da B3 (adiado uma semana)
        (date(2021, 2, 15), False),  # no mês da exceção, a data nominal não é o mensal
        (date(2010, 2, 8), True),  # exceção (antecipado uma semana)
        (date(2023, 6, 16), True),  # 3ª sexta
        (date(2024, 3, 15), True),
        (date(2024, 3, 22), False),  # semanal depois do mensal (4ª sexta)
        (date(2024, 3, 8), False),  # semanal antes do mensal (2ª sexta)
        (date(2025, 8, 22), False),
        (date(2024, 2, 9), False),  # semanal na semana anterior ao carnaval
    ],
)
def test_eh_vencimento_mensal_aproximado(vencimento: date, mensal: bool) -> None:
    assert eh_vencimento_mensal_aproximado(vencimento) is mensal


def test_mensal_aproximado_bate_com_o_exato_no_calendario_historico(cal_historico: Calendario) -> None:
    for ano, mes in [(2014, 4), (2020, 6), (2021, 2), (2022, 4), (2023, 6)]:
        exato = vencimento_padrao(ano, mes, cal_historico)
        assert eh_vencimento_mensal_aproximado(exato)
        assert not eh_vencimento_mensal_aproximado(exato + timedelta(days=7))
        assert not eh_vencimento_mensal_aproximado(exato - timedelta(days=7))


@pytest.mark.parametrize(
    ("vencimento", "trimestral"),
    [
        (date(2015, 9, 21), True),
        (date(2024, 6, 21), True),
        (date(2024, 12, 20), True),
        (date(2024, 3, 22), False),  # semanal de março
        (date(2024, 4, 19), False),  # mensal fora de mar/jun/set/dez
    ],
)
def test_eh_vencimento_trimestral(vencimento: date, trimestral: bool) -> None:
    assert eh_vencimento_trimestral(vencimento) is trimestral


def test_excecao_de_carnaval_nao_contraria_o_calendario() -> None:
    # Num calendário sintético em que a 3ª segunda de fev/2015 é pregão, vale a data nominal.
    cal = Calendario([date(2015, 1, 2) + timedelta(days=i) for i in range(60)], Feriados({}))
    assert vencimento_padrao(2015, 2, cal) == date(2015, 2, 16)


def test_excecao_de_carnaval_sem_pregao_segue_a_regra_geral() -> None:
    # A 3ª segunda (16/02/2015) e a data da exceção (09/02/2015) sem pregão: vale o pregão seguinte.
    sem_pregao = {date(2015, 2, 9), date(2015, 2, 16)}
    dias = [date(2015, 1, 2) + timedelta(days=i) for i in range(60)]
    cal = Calendario([d for d in dias if d not in sem_pregao], Feriados({}))
    assert vencimento_padrao(2015, 2, cal) == date(2015, 2, 17)


def test_regra_por_epoca_do_vencimento() -> None:
    antiga = regra_vencimento(date(2021, 4, 19))
    assert antiga.epoca == "segunda"
    assert antiga.exercicio_automatico is False  # manual, modelado como "exerce se ITM"
    assert antiga.negocia_no_vencimento is False
    nova = regra_vencimento(date(2021, 5, 21))
    assert nova.epoca == "sexta"
    assert nova.exercicio_automatico is True
    assert nova.negocia_no_vencimento is True
    # Até mar/2013 o COTAHIST tem negócios no próprio vencimento.
    assert regra_vencimento(date(2013, 3, 18)).negocia_no_vencimento is True
    assert regra_vencimento(date(2013, 4, 15)).negocia_no_vencimento is False
    # A época vem do mês-calendário da data: qualquer data de abr/2021 é da regra antiga e qualquer de
    # mai/2021 é da nova, mesmo que fosse um vencimento de abril empurrado para maio.
    assert regra_vencimento(date(2021, 4, 30)).epoca == "segunda"
    assert regra_vencimento(date(2021, 5, 3)).epoca == "sexta"


@pytest.mark.parametrize(
    ("vencimento", "esperado"),
    [
        (date(2013, 3, 18), date(2013, 3, 18)),
        (date(2013, 4, 15), date(2013, 4, 12)),  # segunda: último negócio na sexta anterior
        (date(2014, 4, 22), date(2014, 4, 17)),  # terça depois de Tiradentes; 18/04 foi Sexta-feira Santa
        (date(2021, 4, 19), date(2021, 4, 16)),
        (date(2021, 5, 21), date(2021, 5, 21)),
    ],
)
def test_ultimo_pregao_de_negociacao(cal_historico: Calendario, vencimento: date, esperado: date) -> None:
    assert ultimo_pregao_negociacao(vencimento, cal_historico) == esperado


@pytest.mark.parametrize(
    ("tipo", "strike", "objeto", "intrinseco", "exerce"),
    [
        ("call", "10.00", "10.01", "0.01", True),  # ≥ R$ 0,01 dentro do dinheiro
        ("call", "10.00", "10.005", "0.005", False),
        ("call", "10.00", "10.00", "0", False),  # no dinheiro: vira pó
        ("call", "10.00", "9.00", "0", False),
        ("put", "10.00", "9.99", "0.01", True),
        ("put", "10.00", "10.50", "0", False),
    ],
)
def test_exercicio_no_vencimento(tipo: TipoOpcao, strike: str, objeto: str, intrinseco: str, exerce: bool) -> None:
    for vencimento in (date(2019, 6, 17), date(2024, 6, 21)):
        decisao = exercicio_no_vencimento(tipo, Decimal(strike), Decimal(objeto), vencimento)
        assert decisao.exerce is exerce
        assert decisao.intrinseco == Decimal(intrinseco)
        assert decisao.automatico is (vencimento >= date(2021, 5, 1))
    assert valor_intrinseco(tipo, Decimal(strike), Decimal(objeto)) == Decimal(intrinseco)


def test_exercicio_recusa_tipo_desconhecido() -> None:
    with pytest.raises(ValueError, match="tipo"):
        valor_intrinseco("futuro", Decimal(1), Decimal(1))  # type: ignore[arg-type]


@pytest.mark.parametrize(
    ("provento", "preco", "strike", "objeto", "exerce"),
    [
        ("0.50", "3.20", "28.00", "31.00", True),  # extrínseco 0,20 < 0,50
        ("0.50", "3.60", "28.00", "31.00", False),  # extrínseco 0,60 > 0,50
        ("0.60", "3.60", "28.00", "31.00", False),  # igual não exerce
        ("1.00", "0.40", "31.00", "30.00", False),  # fora do dinheiro nunca
        ("0.50", "0.00", "30.00", "30.00", False),  # no dinheiro (intrínseco 0) não exerce
        ("0.50", "2.90", "28.00", "31.00", True),  # preço abaixo do intrínseco: extrínseco 0
    ],
)
def test_exercicio_antecipado_por_dividendo(provento: str, preco: str, strike: str, objeto: str, exerce: bool):
    assert (
        exercicio_antecipado_por_dividendo(Decimal(provento), Decimal(preco), Decimal(strike), Decimal(objeto))
        is exerce
    )
