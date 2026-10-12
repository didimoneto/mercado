"""Partes de tabela que o `resumo.md` (`snapshot.resumo`) e os detalhes (`snapshot.detalhes`) compartilham: o Focus,
o prazo da curva do Tesouro e as linhas de proventos. Mantê-las aqui evita que o resumo dependa dos detalhes.
"""

from __future__ import annotations

from collections.abc import Sequence
from datetime import date

import polars as pl

from mercado.snapshot import formato as f
from mercado.snapshot.celulas import como_float
from mercado.snapshot.leitura import Macro
from mercado.snapshot.rotulos import NOMEADOS, Rotulos

DIAS_POR_ANO = 365.25

FOCUS_INDICADORES = (
    # (indicador do Focus, rótulo, casas)
    ("ipca", "IPCA (%)", 2),
    ("selic", "Selic fim de ano (%)", 2),
    ("pib", "PIB (%)", 2),
    ("cambio", "Câmbio fim de ano (R$/US$)", 2),
)

CABECALHO_PROVENTOS = ("Tipo", "Data-com", "Data-ex", "Pagamento", "Valor/ação")


def focus_tabela(macro: Macro, anos: Sequence[str], rot: Rotulos = NOMEADOS) -> str | None:
    """As medianas do Focus de `anos` (última coleta e a de 4 semanas antes), ou nulo sem Focus."""
    if macro.focus.is_empty():
        return None
    atual = {(r["indicador"], r["data_referencia"]): r["mediana"] for r in macro.focus.iter_rows(named=True)}
    antes = {(r["indicador"], r["data_referencia"]): r["mediana"] for r in macro.focus_anterior.iter_rows(named=True)}
    linhas = []
    for indicador, rotulo, casas in FOCUS_INDICADORES:
        celulas = []
        for ano in anos:
            celulas.append(f.num(como_float(atual.get((indicador, ano))), casas))
            celulas.append(f.num(como_float(antes.get((indicador, ano))), casas))
        linhas.append([rotulo, *celulas])
    cab = ["Mediana Focus"]
    for ano in anos:
        cab += [rot.ano(ano), f"{rot.ano(ano)} (4 sem. antes)"]
    coleta = macro.focus["data_coleta"][0]
    return f"Coleta do Focus: {rot.data(coleta)}.\n\n" + f.tabela(cab, linhas)


def prazo_anos(vencimento: date, referencia: date) -> str:
    """O prazo de `referencia` até `vencimento`, em anos (a curva mostra o prazo, nunca a data de vencimento)."""
    return f.num((vencimento - referencia).days / DIAS_POR_ANO, 1)


def proventos_linhas(proventos: pl.DataFrame, com_ticker: bool, rot: Rotulos = NOMEADOS) -> list[list[str]]:
    """As linhas da tabela de proventos (`CABECALHO_PROVENTOS`, com o ticker na frente se `com_ticker`)."""
    linhas = []
    for r in proventos.iter_rows(named=True):
        if r["valor"] is not None:
            valor = f.num(como_float(r["valor"]), 4)
        else:
            valor = f"razão {f.num(como_float(r['fator']), 4)}"
        linha = [
            f.texto(r["tipo"]),
            rot.data(r["data_com"]),
            rot.data(r["data_ex"]),
            rot.data(r["data_pagamento"]),
            valor,
        ]
        linhas.append([str(r["ticker"]), *linha] if com_ticker else linha)
    return linhas
