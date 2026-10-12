"""As datas posteriores a D que já eram conhecidas em D, com os locais do Snapshot em que cada uma pode aparecer
(`vazamento.DataFutura`), para o scanner de vazamento.

`datas_conhecidas_em_d(base, d)` consulta `BaseEm(D)` por conta própria, **sem** usar os dados que o gerador leu ou
escreveu (nem os `leitura.Dados`, nem o `manifesto.json`): quem passa o scanner (`snapshot.isolado`, a Rodada) chama
esta função, e um erro do gerador que mostre uma data que não devia não se autoriza. Com `snapshot.leitura` compartilha
só as **janelas** (`pregoes_ate`, `inicio_janela`, `PREGOES_EVENTOS`), e com os renderizadores só os títulos das seções
(`snapshot.secoes`). Origens e locais:

- vencimento de série de opções negociada até D (nos últimos `PREGOES_HISTORICO_OPCOES` pregões) com vencimento
  depois de D → `resumo.md` (Agenda e Opções), `eventos.md` (Vencimentos de opções), `carteira.md` (Posições) e
  `opcoes/<OBJETO>.md` (o arquivo todo);
- data-com, data-ex ou pagamento de provento já liberado (anunciado) em D, depois de D → `resumo.md` (Agenda),
  `eventos.md` (Proventos), `ativos/<TICKER>.md` (Proventos) e `opcoes/<TICKER>.md` (Dividendos, JCP e rendimentos
  até os vencimentos) **do próprio ticker**;
- data citada no texto (assunto, categoria, tipo) de um Evento (IPE) entregue nos últimos `leitura.PREGOES_EVENTOS`
  pregões → `resumo.md` (Agenda) e `eventos.md` (Eventos (IPE)); "mês de aaaa" vira `DataFutura.so_mes`.

Nenhuma data é permitida no `manifesto.json`: ele só tem D e o conteúdo.
"""

from __future__ import annotations

from collections import defaultdict
from datetime import date

import polars as pl

from mercado.pit.base_em import BaseEm
from mercado.snapshot import secoes
from mercado.snapshot.leitura import PREGOES_EVENTOS, inicio_janela, pregoes_ate
from mercado.snapshot.vazamento import DataFutura, Local, datas_no_texto

PREGOES_HISTORICO_OPCOES = 263
"""Séries negociadas nesta janela (pregões até D) contam. Larga de propósito (cerca de um ano, bem mais que os
`opcoes.PREGOES_NEGOCIO_OPCOES` dos vencimentos mostrados): cobre também os vencimentos das estruturas abertas,
cujas séries podem ter parado de negociar muito antes de D. Uma janela larga demais só permite mais datas nos locais
dos vencimentos; uma estreita demais daria falso positivo no scanner."""

_LOCAIS_VENCIMENTO = (
    Local(arquivo="resumo.md", secao=secoes.AGENDA),
    Local(arquivo="resumo.md", secao=secoes.OPCOES),
    Local(arquivo="eventos.md", secao=secoes.VENCIMENTOS_OPCOES),
    Local(arquivo="carteira.md", secao=secoes.POSICOES),
)
_LOCAIS_EVENTO = (
    Local(arquivo="resumo.md", secao=secoes.AGENDA),
    Local(arquivo="eventos.md", secao=secoes.EVENTOS_IPE),
)
_PROVENTOS = (
    ("data_com", "data-com de provento anunciado"),
    ("data_ex", "data-ex de provento anunciado"),
    ("data_pagamento", "pagamento de provento anunciado"),
)
_COLUNAS_TEXTO_EVENTO = ("assunto", "categoria", "tipo")


def _locais_provento(ticker: str) -> tuple[Local, ...]:
    return (
        Local(arquivo="resumo.md", secao=secoes.AGENDA),
        Local(arquivo="eventos.md", secao=secoes.PROVENTOS),
        Local(arquivo=f"ativos/{ticker}.md", secao=secoes.PROVENTOS),
        Local(arquivo=f"opcoes/{ticker}.md", secao=secoes.DIVIDENDOS_OPCOES),
    )


def datas_conhecidas_em_d(base: BaseEm, d: date) -> tuple[DataFutura, ...]:
    """As datas posteriores a `d` conhecidas em `d` (ver o módulo), uma por (data, origem, mês por extenso), com a
    união dos locais, ordenadas."""
    pregoes = pregoes_ate(base)
    achadas: dict[tuple[date, str, bool], set[Local]] = defaultdict(set)
    if pregoes:
        vencimentos = base.sql(
            "SELECT DISTINCT objeto_ticker AS objeto, vencimento FROM opcoes WHERE data >= ? AND vencimento > ?",
            [inicio_janela(pregoes, PREGOES_HISTORICO_OPCOES), d],
        )
        for r in vencimentos.iter_rows(named=True):
            chave = (r["vencimento"], "vencimento de opções negociadas até D", False)
            achadas[chave] |= {*_LOCAIS_VENCIMENTO, Local(arquivo=f"opcoes/{r['objeto']}.md")}
        for r in base.eventos(desde=inicio_janela(pregoes, PREGOES_EVENTOS)).iter_rows(named=True):
            for coluna in _COLUNAS_TEXTO_EVENTO:
                for achada in datas_no_texto(str(r[coluna] or "")):
                    if achada.data > d:  # "mês de aaaa": o dia 1 do mês, depois de D só se o mês é posterior
                        achadas[(achada.data, "citada em Evento entregue até D", achada.so_mes)] |= set(_LOCAIS_EVENTO)
    proventos = base.proventos().filter(
        (pl.col("data_com") > d) | (pl.col("data_ex") > d) | (pl.col("data_pagamento") > d)
    )
    for r in proventos.iter_rows(named=True):
        for coluna, origem in _PROVENTOS:
            valor = r[coluna]
            if valor is not None and valor > d:
                achadas[(valor, origem, False)] |= set(_locais_provento(str(r["ticker"])))
    return tuple(
        DataFutura(data=data, origem=origem, so_mes=so_mes, locais=tuple(sorted(locais)))
        for (data, origem, so_mes), locais in sorted(achadas.items())
    )
