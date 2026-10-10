"""Classe dos ativos do mercado à vista do COTAHIST: ação, ETF, FII, BDR, outro fundo ou outro.

Códigos conferidos no COTAHIST real (2010, 2024 e 2026) e no InstrumentsConsolidated da B3 de
2026-10-08:

- CODBDI 02 lote padrão; 05/06/07/08/09/11 situações especiais (sancionadas, concordatárias,
  recuperação, RAET, intervenção); 58 "outros"; 96 fracionário. Com ESPECI ON/PN/PNA…/UNT são ações.
  No CODBDI 02 também aparecem IBOV11 ("IBO/") e SMLL11 ("SML)"), que não são ações.
- CODBDI 10 direitos e recibos; 22 bônus de subscrição: outro.
- CODBDI 12 FII. CODBDI 13 FIAGRO (até 2024; em 2026 os FIAGRO migraram para o 14).
- CODBDI 14 mistura ETFs com FIAGRO, FI-Infra, FIP, FIDC e FINAM/FINOR, e a ESPECI ("CI") não os
  separa. ETF é a cota cujo ISIN está na lista versionada `config/regras/etfs_b3.yaml` (gerada do
  InstrumentsConsolidated); as demais cotas são `fundo`.
- BDRs: CODBDI 34/35/36 ou ESPECI DRN/DR1/DR2/DR3/DRE (até ~2012 os BDRs vinham no CODBDI 02).

Fracionário (TPMERC 020, CODBDI 96) perde o CODBDI do lote padrão (TPMERC 010): a classe usa como
referência o CODBDI do mesmo ISIN no lote padrão, no último pregão <= D em que o lote negociou
(`expr_codbdi_referencia`); sem lote até D, fica o próprio 96. Quem normaliza só faz o vínculo
ponto-no-tempo (`mercado.fontes.cotahist`) e entrega esse CODBDI do lote.
"""

from __future__ import annotations

import re
from pathlib import Path
from typing import Literal

import polars as pl
import yaml
from pydantic import BaseModel, ConfigDict, ValidationError, field_validator

from mercado.config import RAIZ_PROJETO

Classe = Literal["acao", "etf", "fii", "bdr", "fundo", "outro"]

ARQUIVO_ETFS = RAIZ_PROJETO / "config" / "regras" / "etfs_b3.yaml"

TPMERC_LOTE = "010"  # mercado à vista, lote padrão
TPMERC_FRACIONARIO = "020"  # mercado fracionário
TPMERC_VISTA = (TPMERC_LOTE, TPMERC_FRACIONARIO)

CODBDI_ACOES = frozenset({"02", "05", "06", "07", "08", "09", "11", "58", "96"})
CODBDI_FII = "12"
CODBDI_BDR = frozenset({"34", "35", "36"})
CODBDI_DIREITOS = frozenset({"10", "22"})
ESPECIE_BDR = frozenset({"DRN", "DR1", "DR2", "DR3", "DRE"})
_ESPECIE_ACAO = r"^(ON|PN[A-Z]?|UNT)\*?$"
_ESPECIE_DIREITO = r"^(DIR|REC|BNS)"
_ESPECIE_COTA = r"^(CI|FIDC)"
_ISIN = re.compile(r"^[A-Z]{2}[A-Z0-9]{9}[0-9]$")


class _Etf(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")
    isin: str
    ticker: str

    @field_validator("isin")
    @classmethod
    def _isin_valido(cls, isin: str) -> str:
        if not _ISIN.fullmatch(isin):
            raise ValueError(f"ISIN inválido: {isin}")
        return isin


class _ArquivoEtfs(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")
    fonte: str
    etfs: list[_Etf]


def carregar_etfs(arquivo: Path | None = None) -> frozenset[str]:
    """ISINs dos ETFs listados (`config/regras/etfs_b3.yaml` ou `arquivo`)."""
    arquivo = arquivo or ARQUIVO_ETFS
    try:
        conteudo = _ArquivoEtfs.model_validate(yaml.safe_load(arquivo.read_text(encoding="utf-8")))
    except ValidationError as erro:
        raise ValueError(f"{arquivo}: lista de ETFs inválida\n{erro}") from erro
    return frozenset(etf.isin for etf in conteudo.etfs)


def expr_codbdi_referencia(tpmerc: pl.Expr, codbdi: pl.Expr, codbdi_lote: pl.Expr) -> pl.Expr:
    """CODBDI que define a classe: no fracionário, o do lote padrão do mesmo ISIN (`codbdi_lote`, nulo se
    o lote não negociou até D); nos demais mercados, o próprio."""
    return pl.when(tpmerc == TPMERC_FRACIONARIO).then(pl.coalesce(codbdi_lote, codbdi)).otherwise(codbdi)


def expr_classe(codbdi: pl.Expr, especi: pl.Expr, isin: pl.Expr, etfs: frozenset[str]) -> pl.Expr:
    """Classe (valores de `Classe`) pela regra do módulo; `codbdi` é o de `expr_codbdi_referencia`."""
    especie = especi.str.strip_chars().str.split(" ").list.first()
    return (
        pl.when(codbdi.is_in(list(CODBDI_DIREITOS)) | especie.str.contains(_ESPECIE_DIREITO))
        .then(pl.lit("outro"))
        .when(codbdi.is_in(list(CODBDI_BDR)) | especie.is_in(list(ESPECIE_BDR)))
        .then(pl.lit("bdr"))
        .when(especie.str.contains(_ESPECIE_COTA) & isin.is_in(list(etfs)))
        .then(pl.lit("etf"))
        .when(especie.str.contains(_ESPECIE_COTA) & (codbdi == CODBDI_FII))
        .then(pl.lit("fii"))
        .when(especie.str.contains(_ESPECIE_COTA))
        .then(pl.lit("fundo"))
        .when(especie.str.contains(_ESPECIE_ACAO) & codbdi.is_in(list(CODBDI_ACOES)))
        .then(pl.lit("acao"))
        .otherwise(pl.lit("outro"))
    )


# Sufixo do código de negociação do lote padrão de cada espécie de ação (convenção da B3: PETR3 ON, PETR4
# PN, USIM5 PNA, USIM6 PNB, ..., TAEE11 unit). Liga ao ativo os proventos que a B3 informa por espécie
# (`typeStock` do GetListedCashDividends), não por ticker nem ISIN, e dá o emissor (4 caracteres) de um
# ticker de ação.
SUFIXO_POR_ESPECIE = {"ON": "3", "PN": "4", "PNA": "5", "PNB": "6", "PNC": "7", "PND": "8", "UNT": "11"}
_SUFIXOS = "|".join(sorted(set(SUFIXO_POR_ESPECIE.values()), key=lambda s: (-len(s), s)))
# Emissor (grupo 1) de um ticker de ação do lote padrão; regex comum ao Polars e ao DuckDB (RE2): use-a no SQL
# (`regexp_extract`/`regexp_matches`) em vez de reimplementar a convenção (ex.: `left(ticker, 4)`).
PADRAO_EMISSOR_DO_TICKER = rf"^([A-Z0-9]{{4}})(?:{_SUFIXOS})$"


def ticker_da_especie(emissor: str, especie: str) -> str | None:
    """Ticker do lote padrão do emissor (4 caracteres, ex.: PETR) para a espécie (ON, PN, PNA...); None
    se a espécie não tem sufixo conhecido."""
    sufixo = SUFIXO_POR_ESPECIE.get(especie.strip().upper())
    return None if sufixo is None else emissor + sufixo


def expr_emissor_do_ticker(ticker: pl.Expr) -> pl.Expr:
    """Emissor (4 primeiros caracteres) de um ticker de ação com sufixo de `SUFIXO_POR_ESPECIE` (PETR4 ->
    PETR, TAEE11 -> TAEE); nulo nos demais (PETR4F, BOVA11 casa: filtre a classe antes)."""
    return ticker.str.extract(PADRAO_EMISSOR_DO_TICKER, 1)
