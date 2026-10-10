"""Linhas sintéticas nos schemas canônicos (`pregoes`, `precos`, `opcoes`, `macro`, `proventos`) para os testes dos
derivados (Universo e gregas): só as colunas que importam são passadas; as demais ficam nulas ou num padrão."""

from __future__ import annotations

from collections.abc import Iterable, Mapping
from datetime import UTC, date, datetime
from decimal import Decimal
from pathlib import Path
from typing import Any

import polars as pl

from mercado.config import Config, carregar_config
from mercado.qualidade.estado import Estado, gravar_estado
from mercado.tabelas.escrita import escrever_tabelas
from mercado.tabelas.registro import REGISTRO

_PRECOS_DA_NEGOCIACAO = ("abertura", "maxima", "minima", "medio", "fechamento", "oferta_compra", "oferta_venda")


def _comuns(
    publicado: date, liberado: date | None = None, carga_id: str = "c1", qualidade: str = "original"
) -> dict[str, Any]:
    return {
        "publicado_em": publicado,
        "liberado_em": liberado or publicado,
        "qualidade": qualidade,
        "fonte": "teste",
        "carga_id": carga_id,
    }


def _quadro(tabela: str, registros: Iterable[Mapping[str, Any]]) -> pl.DataFrame:
    schema = REGISTRO[tabela].schema
    return pl.DataFrame([{c: r.get(c) for c in schema} for r in registros], schema=schema)


def pregoes(datas: Iterable[date]) -> pl.DataFrame:
    return _quadro("pregoes", [{"data": d, **_comuns(d)} for d in datas])


def preco(
    data: date,
    ticker: str,
    fechamento: Decimal | str | float,
    *,
    vol: Decimal | str | int = "1000.00",
    classe: str = "acao",
    isin: str | None = None,
    tpmerc: str = "010",
    negocios: int = 100,
    carga_id: str = "c1",
    qualidade: str = "original",
) -> dict[str, Any]:
    """Uma linha de `precos` (todos os preços do dia iguais ao fechamento)."""
    valor = Decimal(str(fechamento))
    return {
        "data": data,
        "ticker": ticker,
        "classe": classe,
        "codbdi": "02",
        "tpmerc": tpmerc,
        "especi": "ON",
        "nomres": ticker[:4],
        "isin": isin or f"BR{ticker[:4]}ACNOR0",
        **dict.fromkeys(_PRECOS_DA_NEGOCIACAO, valor),
        "negocios": negocios,
        "quantidade": 1000,
        "vol_financeiro": Decimal(str(vol)),
        "fatcot": 1,
        **_comuns(data, carga_id=carga_id, qualidade=qualidade),
    }


def precos(linhas: Iterable[Mapping[str, Any]]) -> pl.DataFrame:
    return _quadro("precos", linhas)


def opcao(
    data: date,
    ticker: str,
    objeto: str,
    *,
    fechamento: Decimal | str | float = "1.00",
    strike: Decimal | str | float = "30.00",
    vencimento: date = date(2024, 12, 20),
    tipo: str = "call",
    estilo: str = "europeia",
    negocios: int = 50,
    vol: Decimal | str | int = "100.00",
    carga_id: str = "c1",
    qualidade: str = "original",
) -> dict[str, Any]:
    """Uma linha de `opcoes` sobre `objeto` (ticker do lote padrão)."""
    valor = Decimal(str(fechamento))
    return {
        "data": data,
        "ticker": ticker,
        "tipo": tipo,
        "estilo": estilo,
        "strike": Decimal(str(strike)),
        "vencimento": vencimento,
        "objeto_isin": f"BR{objeto[:4]}ACNOR0",
        "objeto_ticker": objeto,
        "codbdi": "78" if tipo == "call" else "82",
        "tpmerc": "070" if tipo == "call" else "080",
        "especi": "ON",
        "nomres": objeto[:4] + ("E" if estilo == "europeia" else ""),
        **dict.fromkeys(_PRECOS_DA_NEGOCIACAO, valor),
        "negocios": negocios,
        "quantidade": 100 * negocios,
        "vol_financeiro": Decimal(str(vol)),
        "fatcot": 1,
        **_comuns(data, carga_id=carga_id, qualidade=qualidade),
    }


def opcoes(linhas: Iterable[Mapping[str, Any]]) -> pl.DataFrame:
    return _quadro("opcoes", linhas)


def cdi(data_ref: date, liberado: date, valor: str = "0.040168") -> dict[str, Any]:
    """CDI do dia `data_ref` (% ao dia), liberado no pregão seguinte."""
    return {"serie": "cdi", "data_ref": data_ref, "valor": Decimal(valor), **_comuns(data_ref, liberado)}


def macro(linhas: Iterable[Mapping[str, Any]]) -> pl.DataFrame:
    return _quadro("macro", linhas)


def dividendo(
    objeto: str, aprovacao: date, data_com: date, data_ex: date, valor: str, *, liberado: date, tipo: str = "dividendo"
) -> dict[str, Any]:
    return {
        "emissor": objeto[:4],
        "ticker": objeto,
        "isin": f"BR{objeto[:4]}ACNOR0",
        "tipo": tipo,
        "data_aprovacao": aprovacao,
        "data_com": data_com,
        "data_ex": data_ex,
        "valor": Decimal(valor),
        "parcela": 1,
        "liberado_apos_data_com": False,
        **_comuns(aprovacao, liberado),
    }


def proventos(linhas: Iterable[Mapping[str, Any]]) -> pl.DataFrame:
    return _quadro("proventos", linhas)


def base(data_dir: Path, tabelas: Mapping[str, pl.DataFrame], *, apta: bool = True) -> Config:
    """Grava as tabelas em `data_dir` e devolve a configuração dessa base (com `estado.json` apto)."""
    cfg = carregar_config(data_dir=data_dir)
    escrever_tabelas(dict(tabelas), cfg.parquet_dir)
    if apta:
        gravar_estado(
            cfg, Estado(apta=True, carga_id="c1", ultima_carga=datetime(2026, 10, 10, tzinfo=UTC), ultimo_pregao=None)
        )
    return cfg
