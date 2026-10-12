"""Renderização das opções (`snapshot.opcoes_md`): o `opcoes/<OBJETO>.md` (seções, objeto sem séries líquidas,
orçamento de tamanho com corte das séries menos líquidas) e a seção `## Opções` do `resumo.md`."""

from __future__ import annotations

from datetime import date, timedelta
from decimal import Decimal
from typing import Any

import polars as pl

from mercado.snapshot import formato as f
from mercado.snapshot import gerar as g
from mercado.snapshot import opcoes as o
from mercado.snapshot import secoes
from mercado.snapshot.opcoes_md import TETO_CHARS, TETO_TOKENS, opcoes_md, secao_opcoes_resumo, tabela_series
from mercado.snapshot.vazamento import escanear_texto

PREGOES = [date(2015, 6, 8) + timedelta(days=i) for i in range(5)]  # seg a sex
D = PREGOES[-1]
JUL, AGO, SET = date(2015, 7, 20), date(2015, 8, 17), date(2015, 9, 21)
SPOT = Decimal("100.00")


def _linha(ticker: str, tipo: str, strike: float, vencimento: date, negocios: int = 10, **extra: Any) -> dict:
    linha = {
        "data": D, "ticker": ticker, "tipo": tipo, "estilo": "americana" if tipo == "call" else "europeia",
        "strike": strike, "vencimento": vencimento, "fechamento": 2.5, "negocios": negocios,
        "du_venc": {JUL: 25, AGO: 44, SET: 68}[vencimento], "iv": 0.3, "delta": 0.5 if tipo == "call" else -0.5,
        "gama": 0.05, "theta": -0.0123, "vega": 0.1, "situacao": "calculada",
    }  # fmt: skip
    return {**linha, **extra}


def _analise(
    linhas: list[dict],
    proventos: list[dict] | None = None,
    spot: Decimal | None = SPOT,
    vols: tuple[float | None, float | None] = (None, None),
) -> o.OpcoesObjeto:
    lida = o.CadeiaLida(
        objeto="PETR4",
        spot=spot,
        data_spot=D if spot else None,
        linhas=pl.DataFrame(linhas, schema=o.SCHEMA_LINHAS),
        historico=pl.DataFrame(schema=o.SCHEMA_HISTORICO),
        proventos=pl.DataFrame(proventos or [], schema=o.SCHEMA_PROVENTOS),
        vol21=vols[0],
        vol63=vols[1],
    )
    return o.analisar(lida, D, PREGOES)


CADEIA = [
    _linha("PETRG105", "call", 105.0, JUL, 30),
    _linha("PETRG100", "call", 100.0, JUL, 50),
    _linha("PETRS095", "put", 95.0, JUL, 40, data=PREGOES[-3]),
    _linha("PETRH100", "call", 100.0, AGO, 5),
    _linha("PETRI100", "call", 100.0, SET, 2, iv=None, delta=None, situacao="iliquida"),
]


def test_arquivo_com_cadeia_tem_todas_as_secoes_em_ordem():
    provs = [{"tipo": "dividendo", "data_com": date(2015, 7, 1), "data_ex": date(2015, 7, 2), "valor": 0.45}]
    texto = opcoes_md(D, _analise(CADEIA, provs, vols=(0.25, 0.3)))
    linhas = texto.splitlines()
    assert linhas[0] == "# Opções sobre PETR4 em 2015-06-12"
    assert "não constituem recomendação de investimento" in linhas[2]
    assert "Fechamento bruto do objeto: 100.00 em 2015-06-12" in texto
    titulos = [x for x in linhas if x.startswith("## ")]
    assert titulos == [
        "## Volatilidade",
        f"{secoes.DIVIDENDOS_OPCOES} (anunciados até D, data-ex depois de D)",
        "## Vencimento 2015-07-20 · 25 pregões (38 dias corridos)",
        "## Vencimento 2015-08-17 · 44 pregões (66 dias corridos)",
        "## Vencimento 2015-09-21 · 68 pregões (101 dias corridos) · trimestral",
    ]
    assert "21 pregões 25.0%, 63 pregões 30.0%" in texto
    assert "| 2015-07-20 | 25 | 38 | não | 3 | 100.00 | 30.0% | n/d |" in texto  # estrutura a termo
    assert "| dividendo | 2015-07-01 | 2015-07-02 | 0.4500 |" in texto
    # séries em ordem de tipo e strike (não de liquidez), com o atraso do último negócio
    julho = texto.split("## Vencimento 2015-07-20")[1].split("## Vencimento")[0]
    assert [x.split(" | ")[0].strip("| ") for x in julho.splitlines() if x.startswith("| PETR")] == [
        "PETRG100", "PETRG105", "PETRS095",
    ]  # fmt: skip
    assert "| PETRS095 | put | E | 95.00 | 0.95 | 2.50 | 40 | 2 | 30.0% | -0.50 | 0.0500 | -0.0123 | 0.1000 |" in julho
    assert "| PETRI100 | call | A | 100.00 | 1.00 | 2.50 | 2 | 0 | n/d | n/d |" in texto  # sem cálculo
    assert f.tokens_aprox(texto) <= g.ORCAMENTO_DETALHE


def test_sem_series_liquidas_explica_em_vez_de_omitir():
    texto = opcoes_md(D, _analise([_linha("PETRG150", "call", 150.0, JUL)]))
    assert "Sem séries líquidas: nenhuma série sobre PETR4 com negócio nos últimos 5 pregões" in texto
    assert "## Volatilidade" in texto
    assert "## Vencimento" not in texto and secoes.DIVIDENDOS_OPCOES not in texto
    sem_spot = opcoes_md(D, _analise([], spot=None))
    assert "Sem séries líquidas: PETR4 não negociou nos últimos 5 pregões" in sem_spot
    assert "Fechamento bruto" not in sem_spot


def test_orcamento_mostra_as_mais_liquidas_e_avisa_quantas_ficaram_de_fora():
    linhas = [
        _linha(f"PETR{v.month:02d}{tipo[0].upper()}{k}", tipo, float(k), v, negocios=1000 - k)
        for v in (JUL, AGO, SET)
        for tipo in ("call", "put")
        for k in range(81, 120)
    ]
    analise = _analise(linhas)
    texto = opcoes_md(D, analise)
    assert f.tokens_aprox(texto) <= g.ORCAMENTO_DETALHE
    julho = texto.split("## Vencimento 2015-07-20")[1].split("## Vencimento")[0]
    assert "séries menos líquidas omitidas pelo orçamento de tamanho" in julho
    mostradas = [x.split(" | ")[0].strip("| ") for x in julho.splitlines() if x.startswith("| PETR")]
    omitidas = int(julho.split("| … ")[1].split(" ")[0])
    assert len(mostradas) + omitidas == 78
    assert "PETR07C81" in mostradas and "PETR07C119" not in mostradas  # strike baixo = mais negócios aqui
    assert mostradas == sorted(mostradas, key=lambda t: (t[6] != "C", int(t[7:])))  # tipo e strike


def test_tabela_sem_corte_nao_tem_aviso():
    series = _analise(CADEIA).vencimentos[0].series
    assert "omitid" not in tabela_series(series, 10_000)
    assert "| … 3 séries menos líquidas omitidas" in tabela_series(series, 0)


def test_teto_do_arquivo_fica_abaixo_do_orcamento_de_detalhe():
    assert TETO_CHARS // f.CARACTERES_POR_TOKEN == TETO_TOKENS < g.ORCAMENTO_DETALHE


def test_proventos_demais_reduzem_as_series_mas_nao_estouram_o_orcamento():
    linhas = [
        _linha(f"PETR{v.month:02d}C{k}", "call", float(k), v, 1000 - k) for v in (JUL, AGO, SET) for k in range(81, 120)
    ]
    provs = [{"tipo": "dividendo", "data_com": date(2015, 6, 15 + i % 10), "data_ex": date(2015, 6, 16 + i % 10),
              "valor": 0.01 * i} for i in range(25)]  # fmt: skip
    texto = opcoes_md(D, _analise(linhas, provs))
    assert f.tokens_aprox(texto) <= g.ORCAMENTO_DETALHE
    assert texto.count("séries menos líquidas omitidas") == 3


def test_gregas_em_simbolos_sem_os_nomes_das_notas_em_staging():
    """`delta`, `gama`, `theta`, `vega` e `rho` são notas em staging do Lote `derivativos-001` (ocultas em toda D para o
    scanner): o arquivo usa Δ, Γ, Θ e ν."""
    provs = [{"tipo": "dividendo", "data_com": date(2015, 7, 1), "data_ex": date(2015, 7, 2), "valor": 0.45}]
    texto = opcoes_md(D, _analise(CADEIA, provs, vols=(0.2, 0.2))) + "\n".join(
        secao_opcoes_resumo(("PETR4",), {"PETR4": _analise(CADEIA)})
    )
    nomes = ("delta", "gama", "theta", "vega", "rho")
    ocorrencias = escanear_texto(texto, D, notas_ocultas=nomes, arquivo="opcoes/PETR4.md")
    assert [o.trecho for o in ocorrencias if o.regra == "nota_oculta"] == []
    assert "| IV | Δ | Γ | Θ | ν |" in texto


def test_secao_do_resumo():
    com = _analise(CADEIA)
    sem = o.OpcoesObjeto(
        objeto="VALE3", spot=None, data_spot=None, vencimentos=(),
        historico=o.HistoricoIV(atual=0.4, pregoes=30, percentil=50.0, minimo=0.2, mediana=0.4, maximo=0.6),
        proventos=pl.DataFrame(schema=o.SCHEMA_PROVENTOS), vol21=None, vol63=None,
    )  # fmt: skip
    texto = "\n".join(secao_opcoes_resumo(("PETR4", "VALE3"), {"PETR4": com, "VALE3": sem}))
    assert texto.startswith(secoes.OPCOES)
    assert "| PETR4 | 2015-07-20 | 25 | 30.0% | n/d | n/d | n/d |" in texto
    assert "| VALE3 | sem séries líquidas |  |  | 40.0% | 50 |  |" in texto
    assert "`opcoes/<OBJETO>.md`" in texto
    assert "Nenhum objeto de opções" in "\n".join(secao_opcoes_resumo((), {}))
