import csv
from pathlib import Path
from typing import get_args

import polars as pl
import pytest

from mercado.regras.classes import (
    TPMERC_FRACIONARIO,
    TPMERC_LOTE,
    Classe,
    carregar_etfs,
    expr_classe,
    expr_codbdi_referencia,
    expr_emissor_do_ticker,
    ticker_da_especie,
)

FIXTURES = Path(__file__).parents[2] / "fixtures" / "cotahist"
ETFS = carregar_etfs()


def classe(codbdi: str, especi: str, isin: str) -> str:
    """Avalia `expr_classe` numa linha (os testes descrevem a regra caso a caso)."""
    valor = pl.select(
        expr_classe(pl.lit(codbdi, pl.String), pl.lit(especi, pl.String), pl.lit(isin, pl.String), ETFS)
    ).item()
    assert valor in get_args(Classe)
    return str(valor)


@pytest.mark.parametrize(
    ("codbdi", "especi", "isin", "esperado"),
    [
        # Ações: lote padrão e situações especiais (recuperação judicial, "outros")
        ("02", "PN      N2", "BRPETRACNPR6", "acao"),
        ("02", "ON      N2", "BRPETRACNOR9", "acao"),
        ("02", "UNT     N2", "BRTAEECDAM10", "acao"),
        ("02", "PNB*    MB", "BRPMETACNPB7", "acao"),
        ("07", "PNA     N1", "BRBRKMACNPA4", "acao"),
        ("08", "UNT", "BRRNEWCDAM11", "acao"),
        ("58", "PN      N2", "BRGOLLACNPR4", "acao"),
        ("96", "ON      NM", "BRABEVACNOR1", "acao"),  # fracionário
        # FII e fundos
        ("12", "CI  ER", "BRHGLGCTF004", "fii"),
        ("12", "CI", "BRXPMLCTF000", "fii"),
        ("13", "CI  ER", "BRKNCACTF006", "fundo"),  # FIAGRO (CODBDI 13 em 2024)
        ("14", "CI  ER", "BRKNCACTF006", "fundo"),  # o mesmo FIAGRO no CODBDI 14 (2026)
        ("14", "CI  ER", "BRJUROCTF002", "fundo"),  # FI-Infra
        ("14", "CI  ER", "BRKDIFCTF003", "fundo"),  # FI-Infra
        ("14", "CI *", "BRFNAMCTF013", "fundo"),  # FINAM
        ("14", "FIDCEA", "BRCAUTCTF002", "fundo"),
        # ETFs: CODBDI 14 + ISIN na lista da B3
        ("14", "CI", "BRBOVACTF003", "etf"),
        ("14", "CI", "BRIVVBCTF001", "etf"),
        ("96", "CI", "BRBOVACTF003", "etf"),  # BOVA11F
        # BDRs: pelo CODBDI (34/35/36) ou pela ESPECI (até ~2012 vinham no CODBDI 02)
        ("34", "DRN", "BRAAPLBDR004", "bdr"),
        ("35", "DR3", "BRAURABDR001", "bdr"),
        ("35", "UNT", "BRPPLABDR004", "bdr"),
        ("36", "DRE", "BRBBMCBDR001", "bdr"),
        ("02", "DR3", "BRAGENBDR001", "bdr"),
        ("02", "DRN", "BRAAPLBDR004", "bdr"),
        # Outros: índice, direitos, recibos, bônus, CEPAC
        ("02", "IBO/", "BRIBOVINDM18", "outro"),
        ("02", "SML)", "BRSMLLINDM10", "outro"),
        ("10", "ON  REC N1", "BRBBDCR14OR9", "outro"),
        ("10", "DIR     N2", "BRBIOMR11OR1", "outro"),
        ("12", "DIR", "BRKNCRR11M10", "outro"),
        ("22", "BNS ORD NM", "BRAMERBNS001", "outro"),
        ("58", "CPA     MB", "BRCTBACPA003", "outro"),
    ],
)
def test_classe_por_codbdi_especi_e_lista_de_etfs(codbdi: str, especi: str, isin: str, esperado: str) -> None:
    assert classe(codbdi, especi, isin) == esperado


def test_lista_de_etfs_versionada_contem_etfs_conhecidos_e_nao_contem_outros_fundos() -> None:
    conhecidos = {"BRBOVACTF003", "BRIVVBCTF001", "BRSMALCTF002", "BRPIBBCTF005", "BRDIVOCTF002", "BRHASHCTF018"}
    assert conhecidos <= ETFS
    nao_etfs = {"BRHGLGCTF004", "BRKNCACTF006", "BRJUROCTF002", "BRKDIFCTF003", "BRFNAMCTF013"}
    assert not (nao_etfs & ETFS)
    assert len(ETFS) > 150


def test_classe_confere_com_as_categorias_da_b3_na_fixture_diaria() -> None:
    with (FIXTURES / "b3_instrumentos_20261008.csv").open(encoding="utf-8") as arquivo:
        categoria = {linha["ticker"]: linha["categoria"] for linha in csv.DictReader(arquivo, delimiter=";")}
    esperado_por_categoria = {
        "SHARES": {"acao"},
        "ETF EQUITIES": {"etf"},
        "ETF FOREIGN INDEX": {"etf"},
        "BDR": {"bdr"},
        "FUNDS": {"fii", "fundo"},
        "RECEIPTS": {"outro"},
        "INDEX": {"outro"},
    }
    linhas = (FIXTURES / "COTAHIST_D08102026.TXT").read_text(encoding="ascii").splitlines()[1:-1]
    vistas = [linha for linha in linhas if linha[24:27] == "010"]
    assert len(vistas) >= 14
    for linha in vistas:
        ticker = linha[12:24].strip()
        obtida = classe(linha[10:12], linha[39:49], linha[230:242])
        assert obtida in esperado_por_categoria[categoria[ticker]], ticker


def test_expr_classe_vetorizada() -> None:
    df = pl.DataFrame(
        {"codbdi": ["02", "14", "14"], "especi": ["ON      NM", "CI", "CI"], "isin": ["X", "BRBOVACTF003", "Y"]}
    )
    out = df.select(c=expr_classe(pl.col("codbdi"), pl.col("especi"), pl.col("isin"), ETFS))["c"]
    assert out.to_list() == ["acao", "etf", "fundo"]


def test_carregar_etfs_recusa_isin_invalido(tmp_path: Path) -> None:
    arquivo = tmp_path / "etfs.yaml"
    arquivo.write_text("fonte: teste\netfs:\n  - {isin: BOVA11, ticker: BOVA11}\n")
    with pytest.raises(ValueError, match="BOVA11"):
        carregar_etfs(arquivo)


def test_codbdi_de_referencia_do_fracionario_e_o_do_lote_quando_houver() -> None:
    df = pl.DataFrame(
        {
            "tpmerc": [TPMERC_LOTE, TPMERC_FRACIONARIO, TPMERC_FRACIONARIO, "070"],
            "codbdi": ["12", "96", "96", "78"],
            "codbdi_lote": ["12", "12", None, "02"],
        }
    )
    out = df.select(r=expr_codbdi_referencia(pl.col("tpmerc"), pl.col("codbdi"), pl.col("codbdi_lote")))["r"]
    # lote: o próprio; fracionário: o do lote, ou o 96 se o lote ainda não negociou; outro mercado: o próprio
    assert out.to_list() == ["12", "12", "96", "78"]


def test_ticker_da_especie_segue_a_convencao_da_b3() -> None:
    casos = [("PETR", "ON"), ("PETR", "PN"), ("USIM", "PNA"), ("USIM", "pnb "), ("TAEE", "UNT"), ("XPTO", "DRN")]
    obtido = [ticker_da_especie(emissor, especie) for emissor, especie in casos]
    assert obtido == ["PETR3", "PETR4", "USIM5", "USIM6", "TAEE11", None]


def test_emissor_do_ticker_usa_os_sufixos_das_especies() -> None:
    tickers = ["PETR3", "PETR4", "USIM8", "TAEE11", "PETR4F", "PETR9", "PETR", "AB3", "PETR12"]
    obtido = pl.DataFrame({"t": tickers}).select(expr_emissor_do_ticker(pl.col("t")))["t"].to_list()
    assert obtido == ["PETR", "PETR", "USIM", "TAEE", None, None, None, None, None]
