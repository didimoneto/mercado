import csv
import math
from datetime import date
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
    expr_eh_opcao_de_acao,
    expr_estilo,
    expr_tipo,
    moneyness,
    taxa_do_cdi,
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
