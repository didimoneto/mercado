"""Propriedade: o preço ajustado em D só usa eventos liberados até D com data-ex até D.

Base sintética com poucos ativos e eventos de todos os tipos (aprovados antes ou depois da data-com).
Para D sorteado, `BaseEm(D).precos(ajustado=True)` é comparado com uma referência calculada aqui, em
Python, com as fórmulas escalares de `mercado.regras.ajuste` e só com o que a pessoa conhecia em D. O
teste do teste tira o filtro de liberação e confere que a propriedade acusa.
"""

import random
from collections import defaultdict
from datetime import UTC, date, datetime, timedelta
from decimal import Decimal

import polars as pl
import pytest
from hypothesis import HealthCheck, given, settings
from hypothesis import strategies as st

from mercado.config import Config, carregar_config
from mercado.pit import base_em as modulo_base_em
from mercado.pit.base_em import BaseEm
from mercado.qualidade.estado import Estado, gravar_estado
from mercado.regras.ajuste import TIPOS, TIPOS_DE_RAZAO, TIPOS_EM_DINHEIRO, fator_data_ex
from mercado.tabelas.escrita import escrever_tabelas
from mercado.tabelas.registro import REGISTRO
from mercado.tabelas.schemas import TIPO_QUALIDADE

INICIO = date(2020, 1, 1)
PREGOES = [d for d in (INICIO + timedelta(n) for n in range(120)) if d.weekday() < 5]
ISINS = {"BRAAAAACNOR0": "AAAA3", "BRBBBBACNPR0": "BBBB4", "BRCCCCACNOR0": "CCCC3"}
COLUNAS_PRECO = ("abertura", "maxima", "minima", "medio", "fechamento", "oferta_compra", "oferta_venda")


def _proximo(d: date) -> date:
    return next(p for p in PREGOES if p > d)


def _base(rng: random.Random) -> tuple[pl.DataFrame, pl.DataFrame]:
    precos, proventos = [], []
    for isin, ticker in ISINS.items():
        for d in PREGOES[:-1]:
            if rng.random() < 0.15:
                continue  # dias sem negócio: o fechamento de referência vem do último pregão antes
            fechamento = Decimal(rng.randrange(500, 5000)).scaleb(-2)
            precos.append({
                "data": d, "ticker": ticker, "classe": "acao", "codbdi": "02", "tpmerc": "010", "especi": "ON",
                "nomres": ticker, "isin": isin, **dict.fromkeys(COLUNAS_PRECO, fechamento), "negocios": 1,
                "quantidade": 100, "vol_financeiro": Decimal("100.00"), "fatcot": 1, "publicado_em": d,
                "liberado_em": d, "qualidade": "original", "fonte": "t", "carga_id": "c1",
            })  # fmt: skip
        for parcela in range(12):
            tipo = rng.choice(TIPOS)
            data_com = rng.choice(PREGOES[:-10])
            aprovacao = data_com + timedelta(days=rng.choice([-20, -5, -1, 0, 0, 2, 10]))
            if aprovacao < PREGOES[0] or aprovacao >= PREGOES[-1]:
                aprovacao = data_com
            valor = Decimal(rng.randrange(1, 300)).scaleb(-2) if tipo in TIPOS_EM_DINHEIRO else None
            fator = rng.choice([Decimal(2), Decimal("0.1"), Decimal("1.05")]) if tipo in TIPOS_DE_RAZAO else None
            liberado = _proximo(aprovacao)
            proventos.append({
                "emissor": ticker[:4], "ticker": ticker, "isin": isin, "tipo": tipo, "data_aprovacao": aprovacao,
                "data_com": data_com, "data_ex": _proximo(data_com), "data_pagamento": None, "valor": valor,
                "fator": fator, "parcela": parcela + 1, "liberado_apos_data_com": liberado > data_com,
                "publicado_em": aprovacao, "liberado_em": liberado, "qualidade": "original", "fonte": "t",
                "carga_id": "c1",
            })  # fmt: skip
    df_precos = pl.DataFrame(precos, schema=REGISTRO["precos"].schema)
    df_proventos = pl.DataFrame(
        [{**p, "qualidade": None} for p in proventos], schema=REGISTRO["proventos"].schema
    ).with_columns(qualidade=pl.lit("original", dtype=TIPO_QUALIDADE))
    return df_precos, df_proventos


@pytest.fixture(scope="module")
def base_sintetica(tmp_path_factory: pytest.TempPathFactory) -> tuple[Config, pl.DataFrame, pl.DataFrame]:
    cfg = carregar_config(data_dir=tmp_path_factory.mktemp("ajuste_pit"))
    precos, proventos = _base(random.Random(20261010))
    escrever_tabelas({"precos": precos, "proventos": proventos}, cfg.parquet_dir)
    estado = Estado(apta=True, carga_id="c1", ultima_carga=datetime(2026, 10, 10, tzinfo=UTC), ultimo_pregao=None)
    gravar_estado(cfg, estado)
    return cfg, precos, proventos


def referencia(precos: pl.DataFrame, proventos: pl.DataFrame, d: date) -> dict[tuple[str, date], Decimal]:
    """Fechamento ajustado de cada (ticker, data) até D, só com o que estava liberado em D."""
    vistos = precos.filter(pl.col("liberado_em") <= d)
    eventos = proventos.filter((pl.col("liberado_em") <= d) & (pl.col("data_ex") <= d))
    fechamentos: dict[str, list[tuple[date, Decimal]]] = defaultdict(list)
    for isin, data, fechamento in vistos.sort("data").select("isin", "data", "fechamento").iter_rows():
        fechamentos[isin].append((data, fechamento))
    por_data_ex: dict[tuple[str, date], list[dict]] = defaultdict(list)
    for evento in eventos.iter_rows(named=True):
        por_data_ex[(evento["isin"], evento["data_ex"])].append(evento)
    fatores: dict[str, list[tuple[date, Decimal]]] = defaultdict(list)
    for (isin, ex), grupo in por_data_ex.items():
        dinheiro = [e for e in grupo if e["tipo"] in TIPOS_EM_DINHEIRO]
        razoes = [e["fator"] for e in grupo if e["tipo"] in TIPOS_DE_RAZAO]
        referencia_com = None
        if dinheiro:
            antes = [f for data, f in fechamentos[isin] if data <= dinheiro[0]["data_com"]]
            referencia_com = antes[-1] if antes else None
        razao = None
        if razoes:
            razao = Decimal(1)
            for r in razoes:
                razao *= r
        valor = sum((e["valor"] for e in dinheiro), Decimal(0)) if dinheiro else None
        fator = fator_data_ex(valor, razao, referencia_com)
        if fator is not None:
            fatores[isin].append((ex, fator))
    resultado = {}
    for isin, ticker, data, fechamento in vistos.select("isin", "ticker", "data", "fechamento").iter_rows():
        acumulado = Decimal(1)
        for ex, fator in fatores[isin]:
            if data < ex:
                acumulado *= fator
        resultado[(ticker, data)] = fechamento * acumulado
    return resultado


def diferencas(base: BaseEm, precos: pl.DataFrame, proventos: pl.DataFrame, d: date) -> list[str]:
    obtido = {
        (t, data): f for t, data, f in base.precos(ajustado=True).select("ticker", "data", "fechamento").iter_rows()
    }
    esperado = referencia(precos, proventos, d)
    if obtido.keys() != esperado.keys():
        return [f"linhas diferentes em {d}"]
    return [
        f"{chave}: {obtido[chave]} em vez de {esperado[chave]:.10f}"
        for chave in esperado
        if abs(obtido[chave] - esperado[chave]) > Decimal("1E-7") * max(abs(esperado[chave]), Decimal(1))
    ]


@settings(max_examples=40, deadline=None, suppress_health_check=[HealthCheck.function_scoped_fixture])
@given(d=st.sampled_from(PREGOES))
def test_preco_ajustado_em_d_so_usa_eventos_conhecidos_em_d(
    base_sintetica: tuple[Config, pl.DataFrame, pl.DataFrame], d: date
) -> None:
    cfg, precos, proventos = base_sintetica
    with BaseEm(d, cfg=cfg) as base:
        assert diferencas(base, precos, proventos, d) == []


def test_base_sintetica_tem_eventos_de_todo_tipo_e_liberados_depois_da_data_com(
    base_sintetica: tuple[Config, pl.DataFrame, pl.DataFrame],
) -> None:
    _, _, proventos = base_sintetica
    assert set(proventos["tipo"]) == set(TIPOS)
    assert proventos["liberado_apos_data_com"].any() and not proventos["liberado_apos_data_com"].all()
    assert (proventos["liberado_em"] > proventos["data_ex"]).any()  # liberado só depois da data-ex


def test_a_propriedade_detecta_eventos_sem_filtro_de_liberacao(
    base_sintetica: tuple[Config, pl.DataFrame, pl.DataFrame], monkeypatch: pytest.MonkeyPatch
) -> None:
    """Teste do teste: sem o filtro de liberação, eventos aprovados depois de D mudariam a série."""
    cfg, precos, proventos = base_sintetica
    original = modulo_base_em._liberadas_ate

    def sem_filtro_nos_proventos(dataset, d):  # type: ignore[no-untyped-def]
        return dataset if "data_ex" in dataset.schema.names else original(dataset, d)

    monkeypatch.setattr(modulo_base_em, "_liberadas_ate", sem_filtro_nos_proventos)
    falhas = 0
    for d in PREGOES[10::10]:
        with BaseEm(d, cfg=cfg) as base:
            falhas += bool(diferencas(base, precos, proventos, d))
    assert falhas > 0
