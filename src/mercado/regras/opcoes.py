"""Regras das opções sobre ações/ETFs da B3: tipo, estilo e dias úteis até o vencimento.

- Opção sobre ação/ETF: TPMERC 070/080 com CODBDI 78 (compra) ou 82 (venda). Opções de índice
  (CODBDI 74/75) ficam fora (PRD: opções sobre índice fora de escopo).
- Tipo pelo mercado do COTAHIST (TPMERC): 070 = call, 080 = put.
- Estilo pelo NOMRES: o primeiro token é a raiz da série, e a raiz com sufixo "E" é europeia. A raiz
  não tem tamanho fixo (PETR/PETRE, mas BRAVA/BRAVAE em 2024) e pode terminar em E (VALE/VALEE),
  então o token é europeu quando termina em "E" **e** difere das 4 letras do ticker. Conferido contra
  o `OptnStyle` do InstrumentsConsolidated da B3 em 2026-10-08: 15.207 de 15.207 séries.
- Dias úteis até o vencimento: pregões depois de D até o vencimento (DATVEN), pelo calendário.
- Tempo em anos na base 252 (`anos_uteis`) e taxa livre de risco = CDI do dia anualizado, contínua na
  mesma base (`taxa_do_cdi`): descontar `du` dias úteis por `exp(-r * du/252)` é compor o CDI diário.
- Proventos em dinheiro que entram na precificação de uma série em D: data-ex depois de D e até o
  vencimento (`dividendo_ate_vencimento`); com data-ex em D o fechamento do objeto já é "ex".
- Moneyness = strike / spot (`moneyness`): abaixo de 1 a call está dentro do dinheiro.
"""

from __future__ import annotations

import math
from datetime import date
from decimal import Decimal
from typing import Literal

import polars as pl

from mercado.regras.calendario import Calendario

TipoOpcao = Literal["call", "put"]
Estilo = Literal["americana", "europeia"]

TIPO_POR_TPMERC: dict[str, TipoOpcao] = {"070": "call", "080": "put"}
CODBDI_OPCOES = frozenset({"78", "82"})  # opções de compra/venda sobre ações e ETFs


def expr_eh_opcao_de_acao(tpmerc: pl.Expr, codbdi: pl.Expr) -> pl.Expr:
    """Registro de opção sobre ação/ETF (mercado de opções e CODBDI 78/82)."""
    return tpmerc.is_in(list(TIPO_POR_TPMERC)) & codbdi.is_in(list(CODBDI_OPCOES))


def expr_tipo(tpmerc: pl.Expr) -> pl.Expr:
    """Valores de `TipoOpcao` pelo TPMERC (nulo para outros mercados)."""
    return tpmerc.replace_strict(TIPO_POR_TPMERC, default=None, return_dtype=pl.String)


def expr_estilo(nomres: pl.Expr, ticker: pl.Expr) -> pl.Expr:
    """Valores de `Estilo` pelo NOMRES (nulo se o NOMRES estiver vazio)."""
    raiz = nomres.str.strip_chars().str.split(" ").list.first()
    europeia = raiz.str.ends_with("E") & (raiz != ticker.str.slice(0, 4))
    return (
        pl.when(raiz.is_null() | (raiz == ""))
        .then(pl.lit(None, pl.String))
        .when(europeia)
        .then(pl.lit("europeia"))
        .otherwise(pl.lit("americana"))
    )


def dias_uteis_ate_vencimento(d: date, vencimento: date, cal: Calendario) -> int:
    """Pregões depois de `d` até `vencimento` (0 no próprio vencimento); recusa opção já vencida."""
    if vencimento < d:
        raise ValueError(f"opção vencida em {vencimento}, antes de {d}")
    return cal.dias_uteis(d, vencimento)


DIAS_UTEIS_ANO = 252


def anos_uteis(du: int) -> float:
    """Tempo em anos na base 252 (`du` dias úteis até o vencimento)."""
    if du < 0:
        raise ValueError(f"dias úteis negativos: {du}")
    return du / DIAS_UTEIS_ANO


def taxa_do_cdi(cdi_ao_dia: Decimal) -> float:
    """CDI do dia (SGS 12, % ao dia) como taxa contínua ao ano na base 252: `252 * ln(1 + cdi/100)`."""
    fator = 1 + float(cdi_ao_dia) / 100
    if fator <= 0:
        raise ValueError(f"CDI inválido: {cdi_ao_dia}% ao dia")
    return DIAS_UTEIS_ANO * math.log(fator)


def dividendo_ate_vencimento(d: date, data_ex: date, vencimento: date) -> bool:
    """O provento com essa data-ex entra na precificação em D de uma série com esse vencimento."""
    return d < data_ex <= vencimento


def moneyness(strike: Decimal, spot: Decimal) -> float:
    """Strike / spot (fechamento bruto do objeto)."""
    if spot <= 0:
        raise ValueError(f"spot precisa ser positivo, veio {spot}")
    return float(strike / spot)
