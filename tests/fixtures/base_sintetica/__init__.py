"""Base sintética do PRD `analista`: o mercado de brinquedo do PRD `backtest` ampliado para o Snapshot, e o gerador
de canários pós-D (a principal garantia anti-lookahead do Snapshot). Detalhes em `LEIAME.md`.

`quadros()` = `mercado_brinquedo.quadros()` (60 pregões de jan–mar/2012, sem mudar nada) mais:

- 2011 inteiro antes dele (`PREGOES_2011`, 250 pregões): preços dos 5 ativos e IBOV pela fórmula do brinquedo
  estendida a i < 0 com uma oscilação que zera em i = 0 (as janelas de 200/252 pregões dos técnicos ficam cheias
  em 2012 e a série encosta no brinquedo sem salto), CDI de 2011;
- macro (`selic_meta`, `ipca`, `ptax_venda`, `pib_var_trimestral`, `desemprego_movel`), Focus semanal (IPCA, Selic,
  PIB e câmbio para 2012 e 2013) e a curva do Tesouro (prefixado e IPCA+);
- fundamentos: BBDC4 no FCA (setor), demonstrações (ITR/DFP de 3T10 a 4T11, plano das industriais) e capital de
  PETR4 e VALE3, o que dá `BaseEm.indicadores()` com P/L, P/VP, ROE etc.;
- Eventos (IPE) de PETR4 e VALE3 ao longo de 2011–2012.

`acrescentar(quadros, tabela, linhas)` devolve uma cópia com linhas a mais numa tabela (por exemplo Eventos montados
com `evento(...)`), para os testes que precisam de um caso fora da base canônica.

`com_canarios(quadros, depois_de=D)` devolve uma cópia em que **tudo o que não estava liberado no fechamento de D**
carrega marcadores únicos (`CANARIOS`): ticker `CNRY3` (preços depois de D e Universo do mês seguinte), preço/valor
987654,32 nas linhas liberadas depois de D (preços, índices, opções, macro, Focus, demonstrações), um provento de
PETR4 com data-com até D mas liberado depois, um Evento "CANARIO" entregue em D e liberado depois (com data de
referência futura, 15/07/2031), um FCA "CANARIO" e uma série de opção com vencimento futuro. Nada liberado até D muda:
o Snapshot de D sobre a base com canários tem de ser idêntico ao da base limpa.
"""

from __future__ import annotations

import math
from collections.abc import Mapping
from datetime import date, timedelta
from decimal import Decimal
from functools import cache
from pathlib import Path
from typing import Any

import polars as pl
from fixtures import mercado_brinquedo as b

from mercado.config import Config
from mercado.tabelas.registro import REGISTRO

D = Decimal

FERIADOS_2011 = frozenset(
    {
        date(2011, 3, 7),
        date(2011, 3, 8),
        date(2011, 4, 21),
        date(2011, 4, 22),
        date(2011, 6, 23),
        date(2011, 9, 7),
        date(2011, 10, 12),
        date(2011, 11, 2),
        date(2011, 11, 15),
        date(2011, 12, 30),
    }
)


def _pregoes_2011() -> tuple[date, ...]:
    dias = []
    d = date(2011, 1, 3)
    while d.year == 2011:
        if d.weekday() < 5 and d not in FERIADOS_2011:
            dias.append(d)
        d += timedelta(days=1)
    return tuple(dias)


PREGOES_2011 = _pregoes_2011()
PREGOES = PREGOES_2011 + b.PREGOES
"""Todos os pregões da base sintética (2011 + o brinquedo)."""
N_2011 = len(PREGOES_2011)
FIM = b.FIM

CNPJ = {"PETR4": "33000167000101", "VALE3": "33592510000154", "BBDC4": "60746948000112"}
CANARIO_TICKER = "CNRY3"
CANARIO_VALOR = D("987654.32")
CANARIO_TEXTO = "CANARIO"
CANARIO_DATA = date(2031, 7, 15)
CANARIOS = (CANARIO_TICKER, CANARIO_TEXTO, "987654", "987.654", "2031-07-15", "15/07/2031", "julho de 2031")
"""Marcadores que nunca podem aparecer num Snapshot de D gerado da base com canários (busca sem diferenciar
maiúsculas: "Canario" também conta)."""

_OSCILACAO = {"BOVA11": 2.0, "PETR4": 0.8, "VALE3": 1.6, "BBDC4": 1.2, "OGXP3": 0.3}
_OFFSET_ABERTURA = {
    "BOVA11": D("-0.05"),
    "PETR4": D("0.03"),
    "VALE3": D("0.02"),
    "BBDC4": D("0.02"),
    "OGXP3": D("0.01"),
}


def _i(d: date) -> int:
    """Índice do pregão no brinquedo (negativo em 2011: −250 a −1)."""
    return PREGOES.index(d) - N_2011


def _osc(i: int, amplitude: float, periodo: float = 17.0) -> float:
    return amplitude * math.sin(2 * math.pi * i / periodo)


def fechamento_2011(ticker: str, i: int) -> Decimal:
    """Fechamento em 2011 (i < 0): a reta do brinquedo mais uma oscilação que zera em i = 0."""
    base = float(b.fechamento(ticker, i))
    return D(f"{base + _osc(i, _OSCILACAO[ticker]):.2f}")


def _preco_2011(ticker: str, d: date) -> dict[str, Any]:
    i = _i(d)
    linha = dict(b._linha_preco(ticker, 0))
    fe = fechamento_2011(ticker, i)
    ab = fe + _OFFSET_ABERTURA[ticker]
    linha.update(
        data=d,
        abertura=ab,
        maxima=max(ab, fe) + D("0.20"),
        minima=min(ab, fe) - D("0.20"),
        medio=(ab + fe) / 2,
        fechamento=fe,
        oferta_compra=fe - D("0.01"),
        oferta_venda=fe + D("0.01"),
        # volume com variação (o volume relativo não fica sempre 1)
        vol_financeiro=b.VOLUME[ticker] * D(f"{1 + 0.3 * math.sin(i / 3):.4f}"),
        publicado_em=d,
        liberado_em=d,
    )
    return linha


def _comuns(publicado: date, liberado: date | None = None) -> dict[str, Any]:
    return {
        "publicado_em": publicado,
        "liberado_em": liberado or publicado,
        "qualidade": "original",
        "fonte": "sintetica",
        "carga_id": "sintetica",
    }


def _proximo(d: date) -> date:
    """O pregão seguinte a `d` na base (ou o dia seguinte depois do último)."""
    for p in PREGOES:
        if p > d:
            return p
    return d + timedelta(days=1)


def _primeiro_pregao_desde(d: date) -> date:
    for p in PREGOES:
        if p >= d:
            return p
    return d


def _quadro(tabela: str, linhas: list[dict[str, Any]]) -> pl.DataFrame:
    schema = REGISTRO[tabela].schema
    return pl.DataFrame([{c: r.get(c) for c in schema} for r in linhas], schema=schema)


# --- macro, Focus e curva --------------------------------------------------------------------------------------


def _macro() -> list[dict[str, Any]]:
    linhas: list[dict[str, Any]] = []
    for d in PREGOES_2011:
        linhas.append({"serie": "cdi", "data_ref": d, "valor": D("0.040500"), **_comuns(d, _proximo(d))})
        linhas.append(
            {"serie": "ptax_venda", "data_ref": d, "valor": D(f"{1.65 + 0.05 * math.sin(_i(d) / 20):.4f}"),
             **_comuns(d, _proximo(d))}
        )  # fmt: skip
    for d in b.PREGOES:
        linhas.append({"serie": "ptax_venda", "data_ref": d, "valor": D(f"{1.75 + 0.002 * _i(d):.4f}"),
                       **_comuns(d, _proximo(d))})  # fmt: skip
    # Selic meta: decisões do Copom (vale desde o pregão seguinte à reunião).
    for reuniao, meta in [
        (date(2011, 1, 19), "11.25"), (date(2011, 3, 2), "11.75"), (date(2011, 4, 20), "12.00"),
        (date(2011, 6, 8), "12.25"), (date(2011, 7, 20), "12.50"), (date(2011, 8, 31), "12.00"),
        (date(2011, 10, 19), "11.50"), (date(2011, 11, 30), "11.00"), (date(2012, 1, 18), "10.50"),
        (date(2012, 3, 7), "9.75"),
    ]:  # fmt: skip
        linhas.append(
            {"serie": "selic_meta", "data_ref": reuniao, "valor": D(meta), **_comuns(reuniao, _proximo(reuniao))}
        )
    # IPCA mensal (% no mês), divulgado no dia 10 do mês seguinte (liberado no pregão seguinte).
    ipca = ["0.83", "0.80", "0.79", "0.77", "0.47", "0.15", "0.16", "0.37", "0.53", "0.43", "0.52", "0.50",
            "0.56", "0.45"]  # fmt: skip
    for n, valor in enumerate(ipca):
        ref = date(2011 + n // 12, n % 12 + 1, 1)
        divulgado = date(ref.year + (ref.month == 12), ref.month % 12 + 1, 10)
        linhas.append({"serie": "ipca", "data_ref": ref, "valor": D(valor), **_comuns(divulgado, _proximo(divulgado))})
    for ref, valor, divulgado in [
        (date(2011, 1, 1), "0.8", date(2011, 6, 3)), (date(2011, 4, 1), "0.6", date(2011, 9, 2)),
        (date(2011, 7, 1), "0.0", date(2011, 12, 6)), (date(2011, 10, 1), "0.3", date(2012, 3, 6)),
    ]:  # fmt: skip
        linhas.append({"serie": "pib_var_trimestral", "data_ref": ref, "valor": D(valor),
                       **_comuns(divulgado, _proximo(divulgado))})  # fmt: skip
    for n in range(14):
        ref = date(2011 + n // 12, n % 12 + 1, 1)
        divulgado = date(ref.year + (ref.month >= 11), (ref.month + 1) % 12 + 1, 28)
        linhas.append({"serie": "desemprego_movel", "data_ref": ref, "valor": D(f"{6.5 - 0.05 * n:.1f}"),
                       **_comuns(divulgado, _proximo(divulgado))})  # fmt: skip
    return linhas


def _focus() -> list[dict[str, Any]]:
    linhas: list[dict[str, Any]] = []
    sextas = [d for d in PREGOES if d.weekday() == 4]
    for k, coleta in enumerate(sextas):
        for indicador, base_2012, base_2013 in [
            ("ipca", 5.3, 5.0), ("selic", 10.0, 10.5), ("pib", 3.3, 4.0), ("cambio", 1.75, 1.80),
        ]:  # fmt: skip
            for ano, base in (("2012", base_2012), ("2013", base_2013)):
                mediana = base + 0.002 * k
                linhas.append(
                    {
                        "indicador": indicador, "data_coleta": coleta, "data_referencia": ano,
                        "mediana": D(f"{mediana:.4f}"), "media": D(f"{mediana + 0.01:.4f}"), "desvio": D("0.2000"),
                        "minimo": D(f"{mediana - 0.5:.4f}"), "maximo": D(f"{mediana + 0.5:.4f}"), "respondentes": 90,
                        **_comuns(coleta, _proximo(coleta)),
                    }
                )  # fmt: skip
    return linhas


def _curva() -> list[dict[str, Any]]:
    linhas: list[dict[str, Any]] = []
    for k, d in enumerate(p for p in PREGOES if p.weekday() == 2):
        for titulo, vencimento, taxa in [
            ("Tesouro Prefixado", date(2014, 1, 1), 11.0), ("Tesouro Prefixado", date(2017, 1, 1), 11.6),
            ("Tesouro IPCA+", date(2035, 5, 15), 5.8),
        ]:  # fmt: skip
            t = D(f"{taxa - 0.01 * k:.2f}")
            linhas.append(
                {
                    "data": d, "titulo": titulo, "vencimento": vencimento, "taxa_compra": t,
                    "taxa_venda": t + D("0.06"),
                    "pu_compra": D("800.00"), "pu_venda": D("801.00"), "pu_base": D("800.50"), **_comuns(d),
                }
            )  # fmt: skip
    return linhas


# --- fundamentos e Eventos --------------------------------------------------------------------------------------

# (tipo, dt_refer, liberado, receita, bruto, ebit, lucro, depreciação, PL, dívida, caixa) em R$ mil, acumulados
DOCUMENTOS = {
    "PETR4": [
        ("ITR", date(2010, 9, 30), date(2010, 11, 16), 150000, 60000, 35000, 25000, -9000, 300000, 120000, 30000),
        ("DFP", date(2010, 12, 31), date(2011, 3, 1), 210000, 82000, 46000, 35000, -12000, 310000, 125000, 32000),
        ("ITR", date(2011, 3, 31), date(2011, 5, 16), 56000, 22000, 13000, 10000, -3200, 318000, 128000, 31000),
        ("ITR", date(2011, 6, 30), date(2011, 8, 15), 115000, 45000, 26000, 21000, -6500, 325000, 130000, 30000),
        ("ITR", date(2011, 9, 30), date(2011, 11, 16), 176000, 68000, 38000, 30000, -9800, 330000, 135000, 29000),
        ("DFP", date(2011, 12, 31), date(2012, 2, 28), 240000, 90000, 50000, 33000, -13200, 335000, 140000, 35000),
    ],
    "VALE3": [
        ("ITR", date(2010, 9, 30), date(2010, 11, 12), 60000, 36000, 27000, 20000, -3000, 140000, 40000, 15000),
        ("DFP", date(2010, 12, 31), date(2011, 2, 25), 85000, 50000, 37000, 30000, -4100, 150000, 42000, 16000),
        ("ITR", date(2011, 3, 31), date(2011, 5, 6), 24000, 15000, 11000, 9000, -1100, 155000, 43000, 15000),
        ("ITR", date(2011, 6, 30), date(2011, 8, 5), 50000, 31000, 23000, 19000, -2200, 160000, 44000, 14000),
        ("ITR", date(2011, 9, 30), date(2011, 11, 4), 77000, 47000, 35000, 28000, -3300, 165000, 45000, 14000),
        ("DFP", date(2011, 12, 31), date(2012, 2, 24), 103000, 62000, 45000, 37000, -4400, 168000, 46000, 18000),
    ],
}
CAPITAL = {"PETR4": (0, 4_000_000), "VALE3": (3_000_000, 0)}  # (ON, PN) em ações: só a classe negociada no brinquedo


def _demonstracoes() -> list[dict[str, Any]]:
    linhas: list[dict[str, Any]] = []
    for ticker, docs in DOCUMENTOS.items():
        cnpj = CNPJ[ticker]
        for tipo, ref, lib, receita, bruto, ebit, lucro, da, pl_, divida, caixa in docs:

            def conta(dem: str, cd: str, ds: str, valor: int, ref=ref, tipo=tipo, lib=lib, cnpj=cnpj) -> dict:
                saldo = dem in ("BPA", "BPP")
                return {
                    "cnpj": cnpj, "tipo": tipo, "dt_refer": ref, "versao": 1, "demonstracao": dem, "consolidado": True,
                    "cd_conta": cd, "periodo": "saldo" if saldo else "acumulado",
                    "dt_ini_exerc": None if saldo else date(ref.year, 1, 1), "dt_fim_exerc": ref, "ds_conta": ds,
                    "vl_conta": D(valor), "escala": "MIL", "conta_fixa": True, "id_doc": int(ref.strftime("%Y%m%d")),
                    **_comuns(lib - timedelta(days=1), lib),
                }  # fmt: skip

            linhas += [
                conta("DRE", "3.01", "Receita de Venda de Bens e/ou Serviços", receita),
                conta("DRE", "3.03", "Resultado Bruto", bruto),
                conta("DRE", "3.05", "Resultado Antes do Resultado Financeiro e dos Tributos", ebit),
                conta("DRE", "3.11", "Lucro/Prejuízo Consolidado do Período", lucro),
                conta("DVA", "7.04.01", "Depreciação, Amortização e Exaustão", da),
                conta("BPP", "2.03", "Patrimônio Líquido Consolidado", pl_),
                conta("BPP", "2.01.04", "Empréstimos e Financiamentos", divida),
                conta("BPA", "1.01.01", "Caixa e Equivalentes de Caixa", caixa),
            ]
    return linhas


def _capital() -> list[dict[str, Any]]:
    linhas: list[dict[str, Any]] = []
    for ticker, docs in DOCUMENTOS.items():
        on, pn = CAPITAL[ticker]
        for tipo, ref, lib, *_ in docs:
            linhas.append(
                {
                    "cnpj": CNPJ[ticker], "tipo": tipo, "dt_refer": ref, "versao": 1, "qtd_on": on, "qtd_pn": pn,
                    "qtd_total": on + pn, "tesouraria_on": 0, "tesouraria_pn": 0, "tesouraria_total": 0,
                    "escala_qtd": "UNIDADE", "id_doc": int(ref.strftime("%Y%m%d")),
                    **_comuns(lib - timedelta(days=1), lib),
                }
            )  # fmt: skip
    return linhas


def _empresa_bbdc4() -> dict[str, Any]:
    return {
        "cnpj": CNPJ["BBDC4"], "ticker": "BBDC4", "id_documento": 102, "dt_refer": date(2011, 5, 31),
        "denominacao": "BBDC", "valor_mobiliario": "Ações Preferenciais", "classe_pn": None, "inicio": date(2000, 1, 3),
        "fim": None, "segmento": "Nível 1", "setor": "Intermediários Financeiros", **_comuns(date(2011, 6, 1)),
    }  # fmt: skip


EVENTOS = [
    # (ticker, data_entrega, categoria, tipo, assunto)
    ("PETR4", date(2011, 5, 13), "Fato Relevante", "", "Descoberta de petróleo em bloco do pré-sal"),
    ("VALE3", date(2011, 8, 4), "Comunicado ao Mercado", "", "Programa de recompra de ações"),
    ("PETR4", date(2011, 11, 14), "Fato Relevante", "", "Revisão do plano de negócios"),
    ("VALE3", date(2012, 1, 13), "Aviso aos Acionistas", "", "Pagamento de juros sobre capital próprio"),
    ("PETR4", date(2012, 2, 9), "Fato Relevante", "", "Aprovação de novos investimentos"),
    ("PETR4", date(2012, 2, 27), "Dados Econômico-Financeiros", "Press-release", "Resultado do 4T11"),
    ("VALE3", date(2012, 3, 8), "Comunicado ao Mercado", "", "Esclarecimento sobre notícia"),
    ("PETR4", date(2012, 3, 15), "Calendário de Eventos Corporativos", "", "Calendário anual"),
]


def _eventos() -> list[dict[str, Any]]:
    linhas = []
    for n, (ticker, entrega, categoria, tipo, assunto) in enumerate(EVENTOS):
        linhas.append(evento(1000 + n, ticker, entrega, _proximo(entrega), categoria, tipo, assunto, entrega))
    return linhas


def evento(
    protocolo: int,
    ticker: str,
    entrega: date,
    liberado: date,
    categoria: str,
    tipo: str,
    assunto: str,
    referencia: date,
) -> dict[str, Any]:
    """Uma linha da tabela `eventos` (Evento IPE de `ticker`, entregue em `entrega` e liberado em `liberado`), para
    `acrescentar`."""
    return {
        "num_protocolo": protocolo, "protocolo": f"{protocolo:06d}", "versao": 1, "cnpj": CNPJ[ticker],
        "denominacao": ticker[:4], "codigo_cvm": "00000", "categoria": categoria, "tipo": tipo, "especie": "",
        "assunto": assunto, "data_referencia": referencia, "data_entrega": entrega, "apresentacao": "AP - Apresentação",
        "link": f"https://exemplo.invalido/{protocolo}", **_comuns(entrega, liberado),
    }  # fmt: skip


@cache
def _quadros() -> dict[str, pl.DataFrame]:
    q = b.quadros()
    precos_2011 = _quadro("precos", [_preco_2011(t, d) for d in PREGOES_2011 for t in b.ISIN])
    indices_2011 = _quadro(
        "indices",
        [
            {
                "indice": "IBOV",
                "data": d,
                "valor": D(f"{57000 + 50 * _i(d) + _osc(_i(d), 900.0, 23.0):.2f}"),
                **_comuns(d),
            }
            for d in PREGOES_2011
        ],
    )
    return {
        **q,
        "pregoes": pl.concat([_quadro("pregoes", [{"data": d, **_comuns(d)} for d in PREGOES_2011]), q["pregoes"]]),
        "precos": pl.concat([precos_2011, q["precos"]]),
        "indices": pl.concat([indices_2011, q["indices"]]),
        "macro": pl.concat([q["macro"], _quadro("macro", _macro())]),
        "focus": _quadro("focus", _focus()),
        "curva": _quadro("curva", _curva()),
        "empresas": pl.concat([q["empresas"], _quadro("empresas", [_empresa_bbdc4()])]),
        "demonstracoes": _quadro("demonstracoes", _demonstracoes()),
        "capital": _quadro("capital", _capital()),
        "eventos": _quadro("eventos", _eventos()),
    }


def quadros() -> dict[str, pl.DataFrame]:
    """As tabelas canônicas da base sintética (cópia rasa: os quadros do polars são imutáveis)."""
    return dict(_quadros())


# --- canários -----------------------------------------------------------------------------------------------------


def acrescentar(
    tabelas: Mapping[str, pl.DataFrame], tabela: str, linhas: list[dict[str, Any]]
) -> dict[str, pl.DataFrame]:
    """Cópia das `tabelas` com as `linhas` (dicionários pelas colunas do schema canônico, as que faltam ficam nulas)
    acrescentadas ao fim da `tabela`."""
    return {**tabelas, tabela: pl.concat([tabelas[tabela], _quadro(tabela, linhas)])}


def com_canarios(tabelas: Mapping[str, pl.DataFrame], depois_de: date) -> dict[str, pl.DataFrame]:
    """Cópia das `tabelas` com canários em tudo o que só é liberado depois de `depois_de` (ver o módulo)."""
    d = depois_de
    lib = _proximo(d)
    futuro = pl.col("liberado_em") > d
    marca = pl.lit(CANARIO_VALOR)
    saida = dict(tabelas)

    def trocar(nome: str, colunas: list[str], valor: pl.Expr = marca) -> None:
        quadro = saida[nome]
        saida[nome] = quadro.with_columns(
            pl.when(futuro).then(valor).otherwise(pl.col(c)).alias(c) for c in colunas
        ).cast(REGISTRO[nome].schema)

    precos_num = ["abertura", "maxima", "minima", "medio", "fechamento", "oferta_compra", "oferta_venda"]
    trocar("precos", precos_num)
    trocar("opcoes", precos_num)
    trocar("indices", ["valor"])
    trocar("macro", ["valor"])
    trocar("focus", ["mediana", "media", "minimo", "maximo"])
    trocar("demonstracoes", ["vl_conta"])
    trocar("curva", ["taxa_compra", "taxa_venda"], pl.lit(D("98.7654")))
    trocar("opcoes_gregas", ["iv"], pl.lit(987654.32))
    trocar("capital", ["qtd_on", "qtd_pn", "qtd_total"], pl.lit(987654))

    # CNRY3: negocia em todo pregão depois de D e entra no Universo do mês seguinte.
    futuros = [p for p in PREGOES if p > d] or [lib]
    cnry = []
    for p in futuros:
        linha = dict(b._linha_preco("PETR4", 0))
        linha.update(
            data=p, ticker=CANARIO_TICKER, isin="BRCNRYACNOR1", nomres="CNRY", abertura=CANARIO_VALOR,
            maxima=CANARIO_VALOR, minima=CANARIO_VALOR, medio=CANARIO_VALOR, fechamento=CANARIO_VALOR,
            oferta_compra=CANARIO_VALOR, oferta_venda=CANARIO_VALOR, vol_financeiro=D("987654321.00"),
            publicado_em=p, liberado_em=p,
        )  # fmt: skip
        cnry.append(linha)
    saida["precos"] = pl.concat([saida["precos"], _quadro("precos", cnry)])
    mes_seguinte = date(d.year + (d.month == 12), d.month % 12 + 1, 1)
    liberado_mes = _primeiro_pregao_desde(mes_seguinte) if mes_seguinte <= FIM else mes_seguinte
    universo = [
        {
            "mes": mes_seguinte, "ticker": CANARIO_TICKER, "isin": "BRCNRYACNOR1", "classe": "acao", "acoes_etfs": True,
            "objeto_opcoes": True, "posicao": 1, "vol_medio": D("987654321.00"), "presenca": 1.0, "posicao_opcoes": 1,
            "vol_medio_opcoes": D("987654.32"), "presenca_opcoes": 1.0, **_comuns(liberado_mes),
        }
    ]  # fmt: skip
    saida["universo"] = pl.concat([saida["universo"], _quadro("universo", universo)])

    # Provento de PETR4 aprovado em D com data-com até D, mas só liberado depois de D (o caso que pega quem filtra
    # pela data do dado e não pela liberação), e um de CNRY3.
    data_com = max(p for p in PREGOES if p <= d)
    proventos = [
        {
            "emissor": "PETR", "ticker": "PETR4", "isin": b.ISIN["PETR4"], "tipo": "dividendo", "data_aprovacao": d,
            "data_com": data_com, "data_ex": lib, "data_pagamento": CANARIO_DATA, "valor": CANARIO_VALOR, "fator": None,
            "parcela": 9, "liberado_apos_data_com": True, **_comuns(d, lib),
        },
        {
            "emissor": "CNRY", "ticker": CANARIO_TICKER, "isin": "BRCNRYACNOR1", "tipo": "jcp", "data_aprovacao": lib,
            "data_com": lib, "data_ex": _proximo(lib), "data_pagamento": CANARIO_DATA, "valor": CANARIO_VALOR,
            "fator": None, "parcela": 1, "liberado_apos_data_com": False, **_comuns(lib),
        },
    ]  # fmt: skip
    saida["proventos"] = pl.concat([saida["proventos"], _quadro("proventos", proventos)])

    # Evento "CANARIO" entregue em D (liberado só no pregão seguinte) e outro entregue depois.
    eventos = [
        evento(990001, "PETR4", d, lib, "Fato Relevante", "", f"{CANARIO_TEXTO} entregue em D", CANARIO_DATA),
        evento(990002, "VALE3", lib, _proximo(lib), CANARIO_TEXTO, "", f"{CANARIO_TEXTO} futuro", CANARIO_DATA),
    ]
    saida["eventos"] = pl.concat([saida["eventos"], _quadro("eventos", eventos)])

    # Macro e Focus com liberação depois de D.
    macro = [{"serie": "ipca", "data_ref": date(2031, 7, 1), "valor": CANARIO_VALOR, **_comuns(d, lib)}]
    saida["macro"] = pl.concat([saida["macro"], _quadro("macro", macro)])
    focus = [
        {
            "indicador": "ipca", "data_coleta": d, "data_referencia": "2031", "mediana": CANARIO_VALOR,
            "media": CANARIO_VALOR, "desvio": CANARIO_VALOR, "minimo": CANARIO_VALOR, "maximo": CANARIO_VALOR,
            "respondentes": 1, **_comuns(d, lib),
        }
    ]  # fmt: skip
    saida["focus"] = pl.concat([saida["focus"], _quadro("focus", focus)])

    # FCA novo de PETR4 liberado depois de D (versão maior: se vazasse, trocaria o setor e o nome).
    fca = dict(saida["empresas"].filter(pl.col("ticker") == "PETR4").row(0, named=True))
    fca.update(id_documento=999, denominacao=f"{CANARIO_TEXTO} PETROLEO", setor=CANARIO_TEXTO, **_comuns(d, lib))
    saida["empresas"] = pl.concat([saida["empresas"], _quadro("empresas", [fca])])

    # Reapresentação (versão 2) de todo documento já liberado até D, liberada depois de D.
    dem = saida["demonstracoes"]
    reapresentadas = dem.filter(pl.col("liberado_em") <= d).with_columns(
        pl.lit(2, pl.Int32).alias("versao"),
        pl.lit(CANARIO_VALOR).alias("vl_conta"),
        pl.lit(d).alias("publicado_em"),
        pl.lit(lib).alias("liberado_em"),
    )
    saida["demonstracoes"] = pl.concat([dem, reapresentadas.cast(REGISTRO["demonstracoes"].schema)])

    # Série de opção de PETR4 negociada depois de D, com vencimento futuro.
    opcao = dict(saida["opcoes"].row(0, named=True))
    opcao.update(
        data=lib, ticker="CNRYA99", vencimento=CANARIO_DATA, strike=CANARIO_VALOR, fechamento=CANARIO_VALOR,
        **_comuns(lib),
    )  # fmt: skip
    saida["opcoes"] = pl.concat([saida["opcoes"], _quadro("opcoes", [opcao])])
    return saida


def gravar(data_dir: Path, tabelas: Mapping[str, pl.DataFrame] | None = None, *, apta: bool = True) -> Config:
    """Grava a base sintética (ou `tabelas`) em `data_dir`, apta para `BaseEm`, e devolve a config."""
    return b.gravar_base(data_dir, tabelas if tabelas is not None else quadros(), apta=apta)
