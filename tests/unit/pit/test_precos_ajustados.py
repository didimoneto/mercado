"""`BaseEm(D).precos(ajustado=True)`: só eventos com data-ex e liberação até D, com resultado calculado à mão.

Série sintética de AAAA3 (ISIN BRAAAAACNOR0) em janeiro de 2024, fechamentos:

    02/01 40 | 03/01 40 (data-com do dividendo) | 04/01 38 (ex) | 05/01 38 (data-com do desdobramento)
    08/01 19 (ex 1:2; data-com do grupamento) | 09/01 190 (ex 10:1) | 10/01 191

Eventos: dividendo de R$ 2 aprovado em 02/01 (liberado 03/01, data-ex 04/01, fator 1 − 2/40 = 0,95);
desdobramento 1:2 aprovado em 03/01 (liberado 04/01, data-ex 08/01, fator 0,5); grupamento 10:1 aprovado
só em 09/01, depois da data-com (liberado 10/01, data-ex 09/01, fator 10).
"""

from datetime import UTC, date, datetime
from decimal import Decimal
from pathlib import Path

import polars as pl
import pytest

from mercado.config import Config, carregar_config
from mercado.pit.base_em import BaseEm
from mercado.qualidade.estado import Estado, gravar_estado
from mercado.tabelas.escrita import escrever_tabelas
from mercado.tabelas.registro import REGISTRO
from mercado.tabelas.schemas import TIPO_QUALIDADE

D = Decimal
ISIN = "BRAAAAACNOR0"
PREGOES = [date(2024, 1, d) for d in (2, 3, 4, 5, 8, 9, 10)]
FECHAMENTOS = [D(40), D(40), D(38), D(38), D(19), D(190), D(191)]


def _precos(linhas: list[tuple[date, str, str, str, Decimal]]) -> pl.DataFrame:
    """(data, ticker, isin, tpmerc, fechamento) -> linhas de `precos` (os outros preços iguais ao fechamento)."""
    schema = REGISTRO["precos"].schema
    registros = []
    for data, ticker, isin, tpmerc, fechamento in linhas:
        registro: dict[str, object] = {c: None for c in schema}
        registro |= {
            "data": data,
            "ticker": ticker,
            "classe": "acao",
            "codbdi": "02" if tpmerc == "010" else "96",
            "tpmerc": tpmerc,
            "especi": "ON",
            "nomres": "AAAA",
            "isin": isin,
            "negocios": 10,
            "quantidade": 1000,
            "vol_financeiro": D("1000.00"),
            "fatcot": 1,
            "publicado_em": data,
            "liberado_em": data,
            "qualidade": "original",
            "fonte": "teste",
            "carga_id": "c1",
        }
        for coluna in ("abertura", "maxima", "minima", "medio", "fechamento", "oferta_compra", "oferta_venda"):
            registro[coluna] = fechamento
        registros.append(registro)
    return pl.DataFrame(registros, schema=schema)


def _proventos(linhas: list[tuple[str, date, date, date, Decimal | None, Decimal | None, date]]) -> pl.DataFrame:
    """(tipo, aprovação, data-com, data-ex, valor, fator, liberado_em) -> linhas de `proventos` de AAAA3."""
    schema = REGISTRO["proventos"].schema
    df = pl.DataFrame(
        [
            {
                "emissor": "AAAA",
                "ticker": "AAAA3",
                "isin": ISIN,
                "tipo": tipo,
                "data_aprovacao": aprovacao,
                "data_com": data_com,
                "data_ex": ex,
                "data_pagamento": None,
                "valor": valor,
                "fator": fator,
                "parcela": 1,
                "liberado_apos_data_com": liberado > data_com,
                "publicado_em": aprovacao,
                "liberado_em": liberado,
                "qualidade": "original",
                "fonte": "teste",
                "carga_id": "c1",
            }
            for tipo, aprovacao, data_com, ex, valor, fator, liberado in linhas
        ],
        schema=schema,
    )
    return df.with_columns(pl.col("qualidade").cast(TIPO_QUALIDADE))


EVENTOS = [
    ("dividendo", PREGOES[0], PREGOES[1], PREGOES[2], D(2), None, PREGOES[1]),
    ("desdobramento", PREGOES[1], PREGOES[3], PREGOES[4], None, D(2), PREGOES[2]),
    ("grupamento", PREGOES[5], PREGOES[4], PREGOES[5], None, D("0.1"), PREGOES[6]),
]


@pytest.fixture
def cfg(tmp_path: Path) -> Config:
    cfg = carregar_config(data_dir=tmp_path)
    linhas = [(d, "AAAA3", ISIN, "010", f) for d, f in zip(PREGOES, FECHAMENTOS, strict=True)]
    linhas += [(d, "AAAA3F", ISIN, "020", f + D("0.01")) for d, f in zip(PREGOES, FECHAMENTOS, strict=True)]
    linhas += [(d, "BBBB4", "BRBBBBACNPR0", "010", D(10)) for d in PREGOES]  # outro ISIN: nunca ajustado
    escrever_tabelas({"precos": _precos(linhas), "proventos": _proventos(EVENTOS)}, cfg.parquet_dir)
    gravar_estado(
        cfg, Estado(apta=True, carga_id="c1", ultima_carga=datetime(2024, 1, 11, tzinfo=UTC), ultimo_pregao=PREGOES[-1])
    )
    return cfg


def _fechamentos(cfg: Config, d: date, ticker: str = "AAAA3") -> list[Decimal]:
    with BaseEm(d, cfg=cfg) as base:
        df = base.precos(tickers=[ticker], ajustado=True)
    return df["fechamento"].to_list()


@pytest.mark.parametrize(
    ("d", "esperado"),
    [
        # 03/01: dividendo já liberado, mas a data-ex (04/01) ainda não chegou: série bruta
        (PREGOES[1], [40, 40]),
        # 04/01: data-ex do dividendo: preços anteriores × 0,95
        (PREGOES[2], [38, 38, 38]),
        # 05/01: desdobramento liberado (04/01), data-ex 08/01 ainda não: nada muda
        (PREGOES[3], [38, 38, 38, 38]),
        # 08/01: data-ex do desdobramento: anteriores × 0,5
        (PREGOES[4], [19, 19, 19, 19, 19]),
        # 09/01: data-ex do grupamento, mas ele só é liberado em 10/01: não altera a série vista em 09/01
        (PREGOES[5], [19, 19, 19, 19, 19, 190]),
        # 10/01: grupamento liberado: anteriores à data-ex (09/01) × 10
        (PREGOES[6], [190, 190, 190, 190, 190, 190, 191]),
    ],
)
def test_serie_ajustada_em_cada_d(cfg: Config, d: date, esperado: list[int]) -> None:
    assert _fechamentos(cfg, d) == [D(v) for v in esperado]


def test_evento_nao_liberado_em_d_nao_altera_a_serie(cfg: Config) -> None:
    """O grupamento (data-ex 09/01, liberado 10/01) não aparece em D = 09/01, nem como provento."""
    with BaseEm(PREGOES[5], cfg=cfg) as base:
        assert base.proventos()["tipo"].to_list() == ["desdobramento", "dividendo"]
        bruto = base.precos(tickers=["AAAA3"])["fechamento"].to_list()
    assert bruto == FECHAMENTOS[:6]
    assert _fechamentos(cfg, PREGOES[5])[:5] == [D(19)] * 5  # só dividendo e desdobramento


def test_fracionario_do_mesmo_isin_e_ajustado_e_outro_isin_nao(cfg: Config) -> None:
    fracionario = _fechamentos(cfg, PREGOES[6], "AAAA3F")
    assert fracionario[0] == (D("40.01") * D("0.95") * D("0.5") * D(10)).quantize(D("1E-10"))
    assert _fechamentos(cfg, PREGOES[6], "BBBB4") == [D(10)] * 7


def test_ajustado_preserva_schema_volume_e_filtros(cfg: Config) -> None:
    with BaseEm(PREGOES[6], cfg=cfg) as base:
        todos = base.precos(ajustado=True)
        bruto = base.precos()
        desde = base.precos(desde=PREGOES[5], ajustado=True)
    assert todos.schema == REGISTRO["precos"].schema
    assert todos.select("data", "ticker").equals(bruto.select("data", "ticker"))
    assert todos.select("quantidade", "negocios", "vol_financeiro").equals(
        bruto.select("quantidade", "negocios", "vol_financeiro")
    )
    linha = todos.filter((pl.col("ticker") == "AAAA3") & (pl.col("data") == PREGOES[0])).row(0, named=True)
    assert {linha[c] for c in ("abertura", "maxima", "minima", "medio", "oferta_compra", "oferta_venda")} == {D(190)}
    assert desde["data"].min() == PREGOES[5]
    assert desde.filter(pl.col("ticker") == "AAAA3")["fechamento"].to_list() == [D(190), D(191)]


def test_dividendos_na_mesma_data_ex_somam_antes_do_fator(tmp_path: Path) -> None:
    """Duas parcelas de R$ 1 com fechamento 40: fator 1 − 2/40 = 0,95 (não 0,975²)."""
    cfg = carregar_config(data_dir=tmp_path)
    precos = _precos([(d, "AAAA3", ISIN, "010", D(40)) for d in PREGOES[:3]])
    proventos = _proventos(
        [("dividendo", PREGOES[0], PREGOES[1], PREGOES[2], D(1), None, PREGOES[1])] * 2
    ).with_columns(parcela=pl.Series([1, 2], dtype=pl.Int32))
    escrever_tabelas({"precos": precos, "proventos": proventos}, cfg.parquet_dir)
    with BaseEm(PREGOES[2], cfg=cfg, permitir_nao_apta=True) as base:
        assert base.precos(ajustado=True)["fechamento"].to_list() == [D(38), D(38), D(40)]


def test_dividendo_sem_fechamento_na_data_com_usa_o_ultimo_pregao_antes(tmp_path: Path) -> None:
    """Ativo sem negócio na data-com: vale o último fechamento até ela (ASOF)."""
    cfg = carregar_config(data_dir=tmp_path)
    precos = _precos([(PREGOES[0], "AAAA3", ISIN, "010", D(50)), (PREGOES[2], "AAAA3", ISIN, "010", D(45))])
    proventos = _proventos([("jcp", PREGOES[0], PREGOES[1], PREGOES[2], D(5), None, PREGOES[1])])
    escrever_tabelas({"precos": precos, "proventos": proventos}, cfg.parquet_dir)
    with BaseEm(PREGOES[2], cfg=cfg, permitir_nao_apta=True) as base:
        assert base.precos(ajustado=True)["fechamento"].to_list() == [D(45), D(45)]  # 50 × (1 − 5/50)


def test_dois_tickers_do_mesmo_isin_no_pregao_da_data_com_usa_o_de_maior_quantidade(tmp_path: Path) -> None:
    """Troca de código: AAAA3 e AAAB3 (mesmo ISIN) negociam no lote padrão na data-com, com fechamentos 50 e
    40. Vale o fechamento do ticker de maior quantidade (AAAB3, 40): fator 1 − 2/40 = 0,95, sempre o mesmo."""
    cfg = carregar_config(data_dir=tmp_path)
    precos = _precos(
        [
            (PREGOES[0], "AAAA3", ISIN, "010", D(50)),
            (PREGOES[1], "AAAA3", ISIN, "010", D(50)),
            (PREGOES[1], "AAAB3", ISIN, "010", D(40)),
            (PREGOES[2], "AAAB3", ISIN, "010", D(38)),
        ]
    ).with_columns(
        quantidade=pl.when(pl.col("ticker") == "AAAB3").then(5000).otherwise(pl.col("quantidade")).cast(pl.Int64)
    )
    proventos = _proventos([("dividendo", PREGOES[0], PREGOES[1], PREGOES[2], D(2), None, PREGOES[1])])
    escrever_tabelas({"precos": precos, "proventos": proventos}, cfg.parquet_dir)
    with BaseEm(PREGOES[2], cfg=cfg, permitir_nao_apta=True) as base:
        df = base.precos(tickers=["AAAA3"], ajustado=True)
    assert df["fechamento"].to_list() == [D("47.5"), D("47.5")]  # 50 × 0,95 (não 50 × 0,96)
