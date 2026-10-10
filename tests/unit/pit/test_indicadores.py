"""`BaseEm(D).indicadores()`: empresa sintética com 5 trimestres e resultado calculado à mão.

Companhia A (CNPJ 11111111000111; AAAA3 ON, AAAA4 PN, AAAA11 unit), plano das companhias industriais, em R$ mil:

| documento | liberado | receita | resultado bruto | EBIT | lucro controladora | D&A (DVA) |
|---|---|---|---|---|---|---|
| ITR 30/09/2024 (9 meses) | 11/11/2024 | 900 | 360 | 180 | 90 | -45 |
| DFP 31/12/2024 (12 meses) | 05/03/2025 | 1.300 | 520 | 260 | 130 | -60 |
| ITR 31/03/2025 (3 meses) | 12/05/2025 | 350 | 140 | 70 | 35 | -16 |
| ITR 30/06/2025 (6 meses) | 11/08/2025 | 720 | 290 | 150 | 75 | -33 |
| ITR 30/09/2025 (9 meses) | 11/11/2025 | 1.110 | 450 | 240 | 120 | -51 |

Trimestres isolados: 4T24 = DFP − 9M = 400 / 160 / 80 / 40 / 15; 1T25 = 350 / 140 / 70 / 35 / 16;
2T25 = 370 / 150 / 80 / 40 / 17; 3T25 = 390 / 160 / 90 / 45 / 18. Em 14/11/2025, TTM = 1.510 / 610 / 320 / 160 / 66
(EBITDA 386). Balanço de 30/09/2025: PL consolidado 1.000 com 100 de não controladores (PL 900), dívida 200 + 300,
caixa 50 + 150 (dívida líquida 300). Capital (em milhares de ações): ON 1.000, PN 2.000 com 100 em tesouraria.
Fechamentos de 14/11/2025: AAAA3 R$ 1,00 e AAAA4 R$ 0,50 -> valor de mercado 1,0 mi × 1,00 + 1,9 mi × 0,50 =
R$ 1,95 mi. Proventos de AAAA3 com data-ex nos 12 meses: R$ 0,05 + R$ 0,03.

Banco B (BBBB3, plano dos bancos): lucro em 3.09 (controladora 3.09.01), PL em 2.07, sem receita/EBITDA/dívida.
"""

from datetime import date, timedelta
from decimal import Decimal
from pathlib import Path

import polars as pl
import pytest

from mercado.config import Config, carregar_config
from mercado.pit.base_em import BaseEm
from mercado.tabelas.escrita import escrever_tabelas
from mercado.tabelas.registro import REGISTRO
from mercado.tabelas.schemas import INDICADORES

D = Decimal
CNPJ_A, CNPJ_B = "11111111000111", "22222222000122"
ISIN_ON, ISIN_PN, ISIN_UNIT, ISIN_B = "BRAAAAACNOR0", "BRAAAAACNPR0", "BRAAAAACDAM0", "BRBBBBACNOR0"
HOJE = date(2025, 11, 14)

# (tipo, dt_refer, publicado, liberado, receita, bruto, ebit, lucro, depreciação)
DOCUMENTOS_A = [
    ("ITR", date(2024, 9, 30), date(2024, 11, 8), date(2024, 11, 11), 900, 360, 180, 90, -45),
    ("DFP", date(2024, 12, 31), date(2025, 2, 28), date(2025, 3, 5), 1300, 520, 260, 130, -60),
    ("ITR", date(2025, 3, 31), date(2025, 5, 9), date(2025, 5, 12), 350, 140, 70, 35, -16),
    ("ITR", date(2025, 6, 30), date(2025, 8, 8), date(2025, 8, 11), 720, 290, 150, 75, -33),
    ("ITR", date(2025, 9, 30), date(2025, 11, 10), date(2025, 11, 11), 1110, 450, 240, 120, -51),
]


def _conta(cnpj, tipo, dt_refer, pub, lib, demonstracao, cd, ds, valor, *, consolidado=True, qualidade="original"):
    saldo = demonstracao in ("BPA", "BPP")
    return {
        "cnpj": cnpj, "tipo": tipo, "dt_refer": dt_refer, "versao": 1, "demonstracao": demonstracao,
        "consolidado": consolidado, "cd_conta": cd, "periodo": "saldo" if saldo else "acumulado",
        "dt_ini_exerc": None if saldo else date(dt_refer.year, 1, 1), "dt_fim_exerc": dt_refer, "ds_conta": ds,
        "vl_conta": D(valor), "escala": "MIL", "conta_fixa": True, "id_doc": int(dt_refer.strftime("%Y%m%d")),
        "publicado_em": pub, "liberado_em": lib, "qualidade": qualidade, "fonte": "teste", "carga_id": "c1",
    }  # fmt: skip


def _demonstracoes(qualidade_ultimo: str = "original") -> pl.DataFrame:
    linhas = []
    for i, (tipo, ref, pub, lib, receita, bruto, ebit, lucro, da) in enumerate(DOCUMENTOS_A):
        q = qualidade_ultimo if i == len(DOCUMENTOS_A) - 1 else "original"

        def c(dem, cd, ds, v, consolidado=True, doc=(tipo, ref, pub, lib), q=q):
            return _conta(CNPJ_A, *doc, dem, cd, ds, v, consolidado=consolidado, qualidade=q)

        linhas += [
            c("DRE", "3.01", "Receita de Venda de Bens e/ou Serviços", receita),
            c("DRE", "3.03", "Resultado Bruto", bruto),
            c("DRE", "3.05", "Resultado Antes do Resultado Financeiro e dos Tributos", ebit),
            c("DRE", "3.11", "Lucro/Prejuízo Consolidado do Período", lucro + 10),
            c("DRE", "3.11.01", "Atribuído a Sócios da Empresa Controladora", lucro),
            c("DVA", "7.04.01", "Depreciação, Amortização e Exaustão", da),
            c("DRE", "3.11", "Lucro/Prejuízo do Período", 999, consolidado=False),  # individual: ignorado
            c("BPP", "2.03", "Patrimônio Líquido Consolidado", 1000),
            c("BPP", "2.03.09", "Participação dos Acionistas Não Controladores", 100),
            c("BPP", "2.01.04", "Empréstimos e Financiamentos", 200),
            c("BPP", "2.02.01", "Empréstimos e Financiamentos", 300),
            c("BPA", "1.01.01", "Caixa e Equivalentes de Caixa", 50),
            c("BPA", "1.01.02", "Aplicações Financeiras", 150),
        ]
    # Banco B (plano dos bancos, como o Itaú): 3.05 é o resultado antes dos tributos, o lucro está em 3.09 (com a
    # controladora em 3.09.01), há um "lucro antes das participações" em 3.10 que não é o lucro, e o PL em 2.07.
    for tipo, ref, pub, lib, lucro, controladora in [
        ("ITR", date(2024, 9, 30), date(2024, 11, 4), date(2024, 11, 5), 450, 405),
        ("DFP", date(2024, 12, 31), date(2025, 2, 4), date(2025, 2, 5), 600, 540),
        ("ITR", date(2025, 3, 31), date(2025, 5, 5), date(2025, 5, 6), 160, 144),
        ("ITR", date(2025, 6, 30), date(2025, 8, 4), date(2025, 8, 5), 330, 297),
        ("ITR", date(2025, 9, 30), date(2025, 11, 4), date(2025, 11, 5), 500, 450),
    ]:

        def b(dem, cd, ds, v, doc=(tipo, ref, pub, lib)):
            return _conta(CNPJ_B, *doc, dem, cd, ds, v)

        linhas += [
            b("DRE", "3.01", "Receitas de Intermediação Financeira", 5000),
            b("DRE", "3.05", "Resultado antes dos Tributos sobre o Lucro", 800),
            b("DRE", "3.09", "Lucro/Prejuízo Consolidado do Período", lucro),
            b("DRE", "3.09.01", "Atribuído a Sócios da Empresa Controladora", controladora),
            b("DRE", "3.10", "Lucro ou Prejuízo antes das Participações e Contribuições Estatutárias", 99999),
            b("BPP", "2.03", "Provisões", 7000),
            b("BPP", "2.07", "Patrimônio Líquido Consolidado", 4000),
        ]
    return pl.DataFrame(linhas, schema=REGISTRO["demonstracoes"].schema)


def _linha_capital(cnpj, ref, pub, lib, on, pn, t_pn, escala, qualidade="original", *, tipo="ITR", versao=1):
    return {
        "cnpj": cnpj, "tipo": tipo, "dt_refer": ref, "versao": versao, "qtd_on": on, "qtd_pn": pn,
        "qtd_total": on + pn, "tesouraria_on": 0, "tesouraria_pn": t_pn, "tesouraria_total": t_pn,
        "escala_qtd": escala, "id_doc": 1, "publicado_em": pub, "liberado_em": lib, "qualidade": qualidade,
        "fonte": "t", "carga_id": "c1",
    }  # fmt: skip


def _capital(
    escala_a: str | None = "MIL",
    qualidade_a: str = "original",
    *,
    escala_antiga: str | None = "UNIDADE",
    extras: tuple[dict[str, object], ...] = (),
) -> pl.DataFrame:
    def linha(cnpj, ref, lib, on, pn, t_pn, escala, qualidade="original"):
        return _linha_capital(cnpj, ref, lib - timedelta(days=1), lib, on, pn, t_pn, escala, qualidade)

    return pl.DataFrame(
        [
            linha(CNPJ_A, date(2025, 6, 30), date(2025, 8, 11), 1, 1, 0, escala_antiga),  # antiga: ignorada
            linha(CNPJ_A, date(2025, 9, 30), date(2025, 11, 11), 1000, 2000, 100, escala_a, qualidade_a),
            linha(CNPJ_B, date(2025, 9, 30), date(2025, 11, 5), 2_000_000, 0, 0, "UNIDADE"),
            *extras,
        ],
        schema=REGISTRO["capital"].schema,
    )


def _empresas(classe_on: str = "Ações Ordinárias", qualidade_on: str = "original") -> pl.DataFrame:
    def linha(cnpj, ticker, vm, qualidade="original"):
        return {
            "cnpj": cnpj, "ticker": ticker, "id_documento": 7, "dt_refer": date(2025, 1, 1), "denominacao": "X",
            "valor_mobiliario": vm, "classe_pn": None, "inicio": date(2000, 1, 3), "fim": None, "segmento": "NM",
            "setor": "S", "publicado_em": date(2025, 5, 30), "liberado_em": date(2025, 6, 2), "qualidade": qualidade,
            "fonte": "t", "carga_id": "c1",
        }  # fmt: skip

    return pl.DataFrame(
        [
            linha(CNPJ_A, "AAAA3", classe_on, qualidade_on),
            linha(CNPJ_A, "AAAA4", "Ações Preferenciais"),
            linha(CNPJ_A, "AAAA11", "Units"),
            linha(CNPJ_B, "BBBB3", "Ações Ordinárias"),
        ],
        schema=REGISTRO["empresas"].schema,
    )


def _precos() -> pl.DataFrame:
    schema = REGISTRO["precos"].schema
    linhas = []
    for data, ticker, isin, fechamento in [
        (date(2025, 8, 11), "AAAA3", ISIN_ON, D("0.70")),
        (date(2025, 8, 11), "AAAA4", ISIN_PN, D("0.35")),
        (date(2025, 11, 7), "AAAA3", ISIN_ON, D("0.80")),
        (date(2025, 11, 7), "AAAA4", ISIN_PN, D("0.40")),
        (date(2025, 11, 13), "AAAA3", ISIN_ON, D("0.90")),
        (HOJE, "AAAA3", ISIN_ON, D("1.00")),
        (HOJE, "AAAA4", ISIN_PN, D("0.50")),
        (HOJE, "AAAA11", ISIN_UNIT, D("2.10")),
        (date(2025, 11, 12), "BBBB3", ISIN_B, D("10.00")),
        (date(2025, 11, 17), "AAAA3", ISIN_ON, D("9.99")),  # depois de D
    ]:
        registro: dict[str, object] = dict.fromkeys(schema)
        registro |= {
            "data": data, "ticker": ticker, "classe": "acao", "codbdi": "02", "tpmerc": "010", "especi": "ON",
            "nomres": ticker[:4], "isin": isin, "negocios": 10, "quantidade": 1000, "vol_financeiro": D("1000.00"),
            "fatcot": 1, "publicado_em": data, "liberado_em": data, "qualidade": "original", "fonte": "t",
            "carga_id": "c1",
        }  # fmt: skip
        for coluna in ("abertura", "maxima", "minima", "medio", "fechamento", "oferta_compra", "oferta_venda"):
            registro[coluna] = fechamento
        linhas.append(registro)
    return pl.DataFrame(linhas, schema=schema)


def _proventos() -> pl.DataFrame:
    def linha(tipo, data_ex, valor, liberado):
        return {
            "emissor": "AAAA", "ticker": "AAAA3", "isin": ISIN_ON, "tipo": tipo,
            "data_aprovacao": liberado - timedelta(1),
            "data_com": data_ex - timedelta(1), "data_ex": data_ex, "data_pagamento": None, "valor": D(valor),
            "fator": None, "parcela": 1, "liberado_apos_data_com": False, "publicado_em": liberado - timedelta(1),
            "liberado_em": liberado, "qualidade": "original", "fonte": "t", "carga_id": "c1",
        }  # fmt: skip

    return pl.DataFrame(
        [
            linha("dividendo", date(2025, 4, 1), "0.05", date(2025, 3, 20)),
            linha("jcp", date(2025, 10, 1), "0.03", date(2025, 9, 20)),
            linha("dividendo", date(2024, 11, 13), "0.10", date(2024, 11, 1)),  # data-ex há mais de 12 meses
            linha("dividendo", date(2025, 12, 1), "0.20", date(2025, 11, 3)),  # data-ex depois de D
            linha("jcp", date(2025, 11, 14), "0.40", date(2025, 11, 17)),  # ainda não liberado em D
        ],
        schema=REGISTRO["proventos"].schema,
    )


def _base(tmp_path: Path, capital: pl.DataFrame | None = None, **kwargs: str | None) -> Config:
    cfg = carregar_config(data_dir=tmp_path)
    escala = kwargs.get("escala_a", "MIL")
    qualidade = kwargs.get("qualidade_ultimo") or "original"
    classe_on = kwargs.get("classe_on") or "Ações Ordinárias"
    escrever_tabelas(
        {
            "demonstracoes": _demonstracoes(qualidade),
            "capital": _capital(escala, kwargs.get("qualidade_capital") or "original") if capital is None else capital,
            "empresas": _empresas(classe_on, kwargs.get("qualidade_fca") or "original"),
            "precos": _precos(),
            "proventos": _proventos(),
        },
        cfg.parquet_dir,
    )
    return cfg


def _indicadores(cfg: Config, d: date = HOJE, tickers: list[str] | None = None) -> dict[str, dict[str, object]]:
    with BaseEm(d, cfg=cfg, permitir_nao_apta=True) as b:
        df = b.indicadores(tickers)
    assert df.schema == INDICADORES
    return {linha["ticker"]: linha for linha in df.iter_rows(named=True)}


@pytest.fixture
def cfg(tmp_path: Path) -> Config:
    return _base(tmp_path)


def test_indicadores_da_empresa_sintetica_iguais_aos_calculados_a_mao(cfg: Config) -> None:
    on = _indicadores(cfg)["AAAA3"]
    assert (on["cnpj"], on["data_preco"], on["preco"], on["dt_refer"]) == (CNPJ_A, HOJE, D("1.00"), date(2025, 9, 30))
    esperado = {
        "valor_mercado": 1_950_000.0,
        "receita_ttm": 1_510_000.0,
        "ebitda_ttm": 386_000.0,
        "lucro_ttm": 160_000.0,
        "patrimonio_liquido": 900_000.0,
        "divida_liquida": 300_000.0,
        "p_l": 1_950_000 / 160_000,
        "p_vp": 1_950_000 / 900_000,
        "ev_ebitda": 2_250_000 / 386_000,
        "roe": 160_000 / 900_000,
        "roic": 320_000 * 0.66 / 1_200_000,
        "margem_bruta": 610 / 1510,
        "margem_liquida": 160 / 1510,
        "divida_liquida_ebitda": 300_000 / 386_000,
        "dy_12m": 0.08,
    }
    for coluna, valor in esperado.items():
        assert on[coluna] == pytest.approx(valor, rel=1e-12), coluna
    assert (on["publicado_em"], on["liberado_em"], on["qualidade"]) == (HOJE, HOJE, "original")


def test_classes_compartilham_os_fundamentos_e_o_dy_e_por_ticker(cfg: Config) -> None:
    indicadores = _indicadores(cfg)
    assert set(indicadores) == {"AAAA3", "AAAA4", "AAAA11", "BBBB3"}
    pn, unit = indicadores["AAAA4"], indicadores["AAAA11"]
    assert pn["valor_mercado"] == unit["valor_mercado"] == 1_950_000.0
    assert pn["p_l"] == pytest.approx(1_950_000 / 160_000)
    assert pn["dy_12m"] == unit["dy_12m"] == 0.0  # proventos só do ISIN da ON


def test_plano_de_banco_nao_vira_receita_ebitda_nem_divida(cfg: Config) -> None:
    banco = _indicadores(cfg)["BBBB3"]
    for coluna in (
        "receita_ttm",
        "ebitda_ttm",
        "divida_liquida",
        "ev_ebitda",
        "roic",
        "margem_bruta",
        "margem_liquida",
    ):
        assert banco[coluna] is None, coluna
    # lucro da controladora em 3.09.01: 4T24 = 540 − 405 = 135; 1T25 144; 2T25 297 − 144 = 153; 3T25 450 − 297 = 153
    assert banco["lucro_ttm"] == 585_000.0
    assert banco["p_l"] == pytest.approx(20_000_000 / 585_000)
    assert banco["roe"] == pytest.approx(585_000 / 4_000_000)
    assert banco["patrimonio_liquido"] == 4_000_000.0  # 2.07 pela descrição (2.03 dos bancos são provisões)
    assert banco["p_vp"] == pytest.approx(20_000_000 / 4_000_000)
    assert banco["data_preco"] == date(2025, 11, 12)  # sem negócio em D: o último fechamento até D


def test_sem_um_dos_quatro_trimestres_o_ttm_e_nulo(cfg: Config) -> None:
    """Em 11/08/2025 o último documento é o 2T25; o 3T24 isolado precisaria do 2T24, que não existe."""
    on = _indicadores(cfg, date(2025, 8, 11))["AAAA3"]
    assert (on["dt_refer"], on["preco"]) == (date(2025, 6, 30), D("0.70"))
    assert on["receita_ttm"] is None and on["lucro_ttm"] is None and on["p_l"] is None
    assert on["patrimonio_liquido"] == 900_000.0  # o balanço do último documento continua valendo


def test_nada_liberado_depois_de_d_entra_no_calculo(cfg: Config) -> None:
    """Em 10/11/2025 o 3T25 foi entregue mas só é liberado em 11/11: valem o 2T25, o capital de 30/06 (1 ON e
    1 PN, em unidades) e os fechamentos de 07/11 (os de 13 e 14/11 ainda não existem)."""
    on = _indicadores(cfg, date(2025, 11, 10))["AAAA3"]
    assert (on["dt_refer"], on["data_preco"], on["preco"]) == (date(2025, 6, 30), date(2025, 11, 7), D("0.80"))
    assert on["valor_mercado"] == pytest.approx(1 * 0.80 + 1 * 0.40)
    assert on["liberado_em"] == date(2025, 11, 7)
    assert on["dy_12m"] == pytest.approx((0.05 + 0.03 + 0.10) / 0.80)  # a data-ex de 13/11/2024 ainda está na janela


def test_escala_desconhecida_deixa_o_valor_de_mercado_nulo(tmp_path: Path) -> None:
    """Nenhum capital da companhia liberado até D tem escala: as quantidades ficam nulas."""
    on = _indicadores(_base(tmp_path, _capital(None, escala_antiga=None)))["AAAA3"]
    assert on["valor_mercado"] is None and on["p_l"] is None and on["ev_ebitda"] is None
    assert on["roe"] == pytest.approx(160_000 / 900_000)  # o que não depende do preço continua


def test_escala_desconhecida_herda_a_do_capital_liberado_da_companhia(tmp_path: Path) -> None:
    """O 3T25 sem escala usa a do 2T25 (UNIDADE), liberado antes de D: 1.000 ON e 1.900 PN em unidades. Herdar a
    escala é uma inferência (a companhia pode mudar de unidade): o indicador fica 'aproximado' (RF-32)."""
    on = _indicadores(_base(tmp_path, _capital(None)))["AAAA3"]
    assert on["valor_mercado"] == pytest.approx(1000 * 1.00 + 1900 * 0.50)
    assert on["qualidade"] == "aproximado"


def test_escala_herdada_so_depois_da_liberacao_do_documento_que_a_informa(tmp_path: Path) -> None:
    """Reapresentação tardia de um documento mais antigo: a DFP 31/12/2024 v2 (escala MIL) é entregue em 12/11/2025
    e liberada em 13/11, depois do ITR 30/09/2025 (sem escala, liberado em 11/11). A ordem de entrega não é a da
    data de referência: em 12/11 a escala ainda não é conhecida (nulo); em 13/11 ela vale, e as datas do indicador
    passam a citar a DFP v2."""
    reapresentacao = _linha_capital(
        CNPJ_A, date(2024, 12, 31), date(2025, 11, 12), date(2025, 11, 13), 1, 1, 0, "MIL", tipo="DFP", versao=2
    )
    cfg = _base(tmp_path, _capital(None, escala_antiga=None, extras=(reapresentacao,)))
    antes = _indicadores(cfg, date(2025, 11, 12))
    assert antes["AAAA3"]["valor_mercado"] is None and antes["AAAA3"]["p_l"] is None
    depois = _indicadores(cfg, date(2025, 11, 13))
    assert depois["AAAA3"]["valor_mercado"] == pytest.approx(1_000_000 * 0.90 + 1_900_000 * 0.40)
    # AAAA4 sem preço desde 07/11: as datas do indicador vêm do capital (a DFP v2 que deu a escala)
    pn = depois["AAAA4"]
    assert (pn["data_preco"], pn["publicado_em"], pn["liberado_em"]) == (
        date(2025, 11, 7),
        date(2025, 11, 12),
        date(2025, 11, 13),
    )
    assert pn["qualidade"] == "aproximado"  # a escala é herdada de outro documento


def test_documento_revisado_marca_o_indicador(tmp_path: Path) -> None:
    assert _indicadores(_base(tmp_path, qualidade_ultimo="revisado"))["AAAA3"]["qualidade"] == "revisado"


@pytest.mark.parametrize("insumo", ["qualidade_capital", "qualidade_fca"])
def test_capital_ou_fca_revisado_tambem_marca_o_indicador(tmp_path: Path, insumo: str) -> None:
    """O valor de mercado usa a composição do capital e o ticker vem do FCA: a pior qualidade entre todos os
    insumos vale para o indicador (RF-32). O FCA revisado é só o da AAAA3; as outras classes ficam originais."""
    indicadores = _indicadores(_base(tmp_path, **{insumo: "revisado"}))
    assert indicadores["AAAA3"]["qualidade"] == "revisado"
    assert indicadores["BBBB3"]["qualidade"] == "original"
    if insumo == "qualidade_capital":
        assert indicadores["AAAA4"]["qualidade"] == "revisado"


def test_aproximado_e_pior_que_revisado(tmp_path: Path) -> None:
    on = _indicadores(_base(tmp_path, qualidade_ultimo="revisado", qualidade_capital="aproximado"))["AAAA3"]
    assert on["qualidade"] == "aproximado"


def test_filtro_de_tickers_nao_tira_as_outras_classes_do_valor_de_mercado(cfg: Config) -> None:
    so_pn = _indicadores(cfg, tickers=["AAAA4", "ZZZZ3"])
    assert set(so_pn) == {"AAAA4"}
    assert so_pn["AAAA4"]["valor_mercado"] == 1_950_000.0  # a ON (AAAA3) entra no cálculo mesmo fora do filtro


def test_classe_vem_do_sufixo_do_ticker_e_nao_do_valor_mobiliario_do_fca(tmp_path: Path) -> None:
    """A Magalu registra MGLU3 como "Ações Preferenciais" no FCA: o valor de mercado não pode depender disso."""
    on = _indicadores(_base(tmp_path, classe_on="Ações Preferenciais"))["AAAA3"]
    assert on["valor_mercado"] == 1_950_000.0
