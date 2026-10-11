"""Mercado de brinquedo do PRD `backtest`: 3 ativos, 1 objeto com opções, CDI e 60 pregões (jan–mar/2012, dentro do
Treino), com resultados calculados à mão em `esperado.py` e descritos em `LEIAME.md`.

Usado por todas as tarefas do PRD. Os quadros saem nos schemas canônicos (`mercado.tabelas.registro`), então servem
tanto para gravar uma base em disco (`gravar_base`, lida por `BaseEm`) quanto para montar o `PainelPIT` em memória
(`painel`). `adulterar(quadros, depois_de=t)` troca por lixo tudo o que tem data ou liberação depois de `t` (teste de
propriedade anti-lookahead, ADR 0010).

Ativos (i = índice do pregão, 0 a 59):

- BOVA11 (ETF): fechamento 60,00 + 0,10·i; abertura = fechamento − 0,05; volume R$ 120 mi (faixa de 5 bps).
- PETR4 (ação, objeto das opções): fechamento 20,00 + 0,05·i; abertura = fechamento + 0,03; volume R$ 30 mi (10 bps).
- VALE3 (ação): fechamento 40,00 − 0,04·i; abertura = fechamento + 0,02; volume R$ 3 mi (50 bps) e só 5.000 ações
  por pregão (participação de 10% = 500); sem negócio no pregão 10 (2012-01-16); fora do Universo de março.
- Opções sobre PETR4: call PETRC21 (strike 21, vencimento 2012-03-19) nos pregões pares até o vencimento e put
  PETRO19 (strike 19) em todos os pregões até o vencimento.
- CDI (% ao dia) por mês: jan 0,039270; fev 0,037430; mar 0,036680; o de cada pregão liberado no seguinte.
"""

from __future__ import annotations

from collections.abc import Iterable, Mapping
from datetime import UTC, date, datetime, timedelta
from decimal import Decimal
from pathlib import Path
from typing import Any

import polars as pl

from mercado.backtest.ordens import Ordem
from mercado.backtest.painel import PainelPIT
from mercado.config import Config, carregar_config
from mercado.qualidade.estado import Estado, gravar_estado
from mercado.tabelas.escrita import escrever_tabelas
from mercado.tabelas.registro import REGISTRO

CARGA_ID = "brinquedo"
CAPITAL = Decimal("100000")


def _pregoes() -> tuple[date, ...]:
    carnaval = {date(2012, 2, 20), date(2012, 2, 21)}
    dias: list[date] = []
    d = date(2012, 1, 2)
    while len(dias) < 60:
        if d.weekday() < 5 and d not in carnaval:
            dias.append(d)
        d += timedelta(days=1)
    return tuple(dias)


PREGOES = _pregoes()
INICIO, FIM = PREGOES[0], PREGOES[-1]
VENCIMENTO = date(2012, 3, 19)
SEM_NEGOCIO_VALE3 = PREGOES[10]
CDI_POR_MES = {1: Decimal("0.039270"), 2: Decimal("0.037430"), 3: Decimal("0.036680")}
UNIVERSO_POR_MES = {
    date(2012, 1, 1): ("BOVA11", "PETR4", "VALE3"),
    date(2012, 2, 1): ("BOVA11", "PETR4", "VALE3"),
    date(2012, 3, 1): ("BOVA11", "PETR4"),
}
SETORES = {"PETR4": "Petróleo, Gás e Biocombustíveis", "VALE3": "Extração Mineral"}


def _d(valor: str | Decimal) -> Decimal:
    return Decimal(valor)


def fechamento(ticker: str, i: int) -> Decimal:
    if ticker == "BOVA11":
        return _d("60.00") + _d("0.10") * i
    if ticker == "PETR4":
        return _d("20.00") + _d("0.05") * i
    if ticker == "VALE3":
        return _d("40.00") - _d("0.04") * i
    raise KeyError(ticker)


def abertura(ticker: str, i: int) -> Decimal:
    return fechamento(ticker, i) + {"BOVA11": _d("-0.05"), "PETR4": _d("0.03"), "VALE3": _d("0.02")}[ticker]


VOLUME = {"BOVA11": _d("120000000.00"), "PETR4": _d("30000000.00"), "VALE3": _d("3000000.00")}
QUANTIDADE = {"BOVA11": 2_000_000, "PETR4": 1_500_000, "VALE3": 5_000}
CLASSE = {"BOVA11": "etf", "PETR4": "acao", "VALE3": "acao"}
ISIN = {"BOVA11": "BRBOVACTF003", "PETR4": "BRPETRACNPR6", "VALE3": "BRVALEACNOR0"}


def cdi(i: int) -> Decimal:
    """CDI (% ao dia) do pregão `i` (liberado no pregão `i + 1`)."""
    return CDI_POR_MES[PREGOES[i].month]


def _comuns(publicado: date, liberado: date | None = None) -> dict[str, Any]:
    return {
        "publicado_em": publicado,
        "liberado_em": liberado or publicado,
        "qualidade": "original",
        "fonte": "brinquedo",
        "carga_id": CARGA_ID,
    }


def _quadro(tabela: str, registros: Iterable[Mapping[str, Any]]) -> pl.DataFrame:
    schema = REGISTRO[tabela].schema
    return pl.DataFrame([{c: r.get(c) for c in schema} for r in registros], schema=schema)


def _linha_preco(ticker: str, i: int) -> dict[str, Any]:
    d = PREGOES[i]
    ab, fe = abertura(ticker, i), fechamento(ticker, i)
    return {
        "data": d,
        "ticker": ticker,
        "classe": CLASSE[ticker],
        "codbdi": "14" if CLASSE[ticker] == "etf" else "02",
        "tpmerc": "010",
        "especi": "CI" if CLASSE[ticker] == "etf" else "PN" if ticker == "PETR4" else "ON",
        "nomres": ticker[:4],
        "isin": ISIN[ticker],
        "abertura": ab,
        "maxima": max(ab, fe) + _d("0.20"),
        "minima": min(ab, fe) - _d("0.20"),
        "medio": (ab + fe) / 2,
        "fechamento": fe,
        "oferta_compra": fe - _d("0.01"),
        "oferta_venda": fe + _d("0.01"),
        "negocios": 1000,
        "quantidade": QUANTIDADE[ticker],
        "vol_financeiro": VOLUME[ticker],
        "fatcot": 1,
        **_comuns(d),
    }


def _linhas_opcoes() -> list[dict[str, Any]]:
    linhas = []
    for i, d in enumerate(PREGOES):
        if d > VENCIMENTO:
            break
        series = [("PETRO19", "put", _d("19.00"), _d("0.60") - _d("0.005") * i)]
        if i % 2 == 0:
            series.append(("PETRC21", "call", _d("21.00"), _d("0.80") + _d("0.01") * i))
        for ticker, tipo, strike, premio in series:
            linhas.append(
                {
                    "data": d,
                    "ticker": ticker,
                    "tipo": tipo,
                    "estilo": "americana" if tipo == "call" else "europeia",
                    "strike": strike,
                    "vencimento": VENCIMENTO,
                    "objeto_isin": ISIN["PETR4"],
                    "objeto_ticker": "PETR4",
                    "codbdi": "78" if tipo == "call" else "82",
                    "tpmerc": "070" if tipo == "call" else "080",
                    "especi": "PN",
                    "nomres": "PETR",
                    "abertura": premio,
                    "maxima": premio + _d("0.05"),
                    "minima": premio - _d("0.05"),
                    "medio": premio,
                    "fechamento": premio,
                    "oferta_compra": premio - _d("0.01"),
                    "oferta_venda": premio + _d("0.01"),
                    "negocios": 20,
                    "quantidade": 10_000,
                    "vol_financeiro": premio * 10_000,
                    "fatcot": 1,
                    **_comuns(d),
                }
            )
    return linhas


def quadros() -> dict[str, pl.DataFrame]:
    """As tabelas canônicas do mercado de brinquedo."""
    precos = [
        _linha_preco(ticker, i)
        for i in range(len(PREGOES))
        for ticker in ("BOVA11", "PETR4", "VALE3")
        if not (ticker == "VALE3" and PREGOES[i] == SEM_NEGOCIO_VALE3)
    ]
    proximo = {d: PREGOES[i + 1] if i + 1 < len(PREGOES) else d + timedelta(days=1) for i, d in enumerate(PREGOES)}
    macro = [{"serie": "cdi", "data_ref": d, "valor": cdi(i), **_comuns(d, proximo[d])} for i, d in enumerate(PREGOES)]
    universo = []
    for mes, tickers in UNIVERSO_POR_MES.items():
        liberado = next(d for d in PREGOES if d >= mes)
        for posicao, ticker in enumerate(tickers, start=1):
            universo.append(
                {
                    "mes": mes,
                    "ticker": ticker,
                    "isin": ISIN[ticker],
                    "classe": CLASSE[ticker],
                    "acoes_etfs": True,
                    "objeto_opcoes": ticker == "PETR4",
                    "posicao": posicao,
                    "vol_medio": VOLUME[ticker],
                    "presenca": 1.0,
                    "posicao_opcoes": 1 if ticker == "PETR4" else None,
                    "vol_medio_opcoes": _d("10000.00") if ticker == "PETR4" else None,
                    "presenca_opcoes": 1.0 if ticker == "PETR4" else None,
                    **_comuns(liberado),
                }
            )
    empresas = [
        {
            "cnpj": cnpj,
            "ticker": ticker,
            "id_documento": 100 + n,
            "dt_refer": date(2011, 5, 31),
            "denominacao": ticker[:4],
            "valor_mobiliario": "Ações Preferenciais" if ticker == "PETR4" else "Ações Ordinárias",
            "classe_pn": None,
            "inicio": date(2000, 1, 3),
            "fim": None,
            "segmento": "Nível 1",
            "setor": SETORES[ticker],
            **_comuns(date(2011, 6, 1)),
        }
        for n, (ticker, cnpj) in enumerate([("PETR4", "33000167000101"), ("VALE3", "33592510000154")])
    ]
    indices = [
        {"indice": "IBOV", "data": d, "valor": _d("57000.00") + 50 * i, **_comuns(d)} for i, d in enumerate(PREGOES)
    ]
    return {
        "pregoes": _quadro("pregoes", [{"data": d, **_comuns(d)} for d in PREGOES]),
        "precos": _quadro("precos", precos),
        "opcoes": _quadro("opcoes", _linhas_opcoes()),
        "macro": _quadro("macro", macro),
        "universo": _quadro("universo", universo),
        "empresas": _quadro("empresas", empresas),
        "indices": _quadro("indices", indices),
        "proventos": _quadro("proventos", []),
    }


def adulterar(tabelas: Mapping[str, pl.DataFrame], depois_de: date) -> dict[str, pl.DataFrame]:
    """Cópia das tabelas com lixo em toda linha cujos dados (ou liberação) são de depois de `depois_de`: preços × 1000
    e quantidades × 1000 em `precos`/`opcoes`, CDI × 1000, Universo trocado (sem ninguém) e IBOV × 1000. Os pregões
    (o calendário) ficam iguais."""
    futuro = pl.col("liberado_em") > depois_de
    saida = dict(tabelas)
    numericas_preco = ["abertura", "maxima", "minima", "medio", "fechamento", "oferta_compra", "oferta_venda"]
    for nome in ("precos", "opcoes"):
        quadro = tabelas[nome]
        alvo = futuro | (pl.col("data") > depois_de)
        saida[nome] = quadro.with_columns(
            *[pl.when(alvo).then(pl.col(c) * 1000).otherwise(pl.col(c)).alias(c) for c in numericas_preco],
            pl.when(alvo).then(pl.col("quantidade") * 1000).otherwise(pl.col("quantidade")).alias("quantidade"),
            pl.when(alvo)
            .then(pl.col("vol_financeiro") * 1000)
            .otherwise(pl.col("vol_financeiro"))
            .alias("vol_financeiro"),
        ).cast(REGISTRO[nome].schema)
    macro = tabelas["macro"]
    saida["macro"] = macro.with_columns(
        pl.when(futuro | (pl.col("data_ref") > depois_de)).then(pl.col("valor") * 1000).otherwise(pl.col("valor"))
    ).cast(REGISTRO["macro"].schema)
    universo = tabelas["universo"]
    saida["universo"] = universo.with_columns(
        pl.when(futuro).then(False).otherwise(pl.col("acoes_etfs")).alias("acoes_etfs")
    ).cast(REGISTRO["universo"].schema)
    indices = tabelas["indices"]
    saida["indices"] = indices.with_columns(
        pl.when(futuro | (pl.col("data") > depois_de)).then(pl.col("valor") * 1000).otherwise(pl.col("valor"))
    ).cast(REGISTRO["indices"].schema)
    return saida


def gravar_base(data_dir: Path, tabelas: Mapping[str, pl.DataFrame] | None = None, *, apta: bool = True) -> Config:
    """Grava o brinquedo (ou `tabelas`) como base em `data_dir`, com `estado.json` apto (ou não), e devolve a config."""
    cfg = carregar_config(data_dir=data_dir)
    escrever_tabelas(dict(tabelas if tabelas is not None else quadros()), cfg.parquet_dir)
    gravar_estado(
        cfg,
        Estado(apta=apta, carga_id=CARGA_ID, ultima_carga=datetime(2012, 3, 28, tzinfo=UTC), ultimo_pregao=FIM),
    )
    return cfg


def painel(tabelas: Mapping[str, pl.DataFrame] | None = None, *, inicio: date = INICIO, fim: date = FIM) -> PainelPIT:
    """`PainelPIT` em memória sobre o brinquedo (ou `tabelas`), sem passar por disco."""
    t = tabelas if tabelas is not None else quadros()
    return PainelPIT(
        inicio=inicio,
        fim=fim,
        pregoes=[d for d in t["pregoes"]["data"].to_list() if d <= fim],
        precos=t["precos"].filter(pl.col("liberado_em") <= fim),
        macro=t["macro"].filter(pl.col("liberado_em") <= fim),
        universo=t["universo"].filter(pl.col("liberado_em") <= fim),
        empresas=t["empresas"].filter(pl.col("liberado_em") <= fim),
        indices=t["indices"].filter(pl.col("liberado_em") <= fim),
        proventos=t["proventos"].filter(pl.col("liberado_em") <= fim),
    )


def ordem(ativo: str = "PETR4", data: date = INICIO, **campos: Any) -> Ordem:
    """Uma Ordem v1 com padrões razoáveis para os testes (abrir ação, sem stop/alvo/prazo, convicção 5)."""
    padrao: dict[str, Any] = {
        "versao": 1,
        "data_decisao": data,
        "id_tese": f"tese-{ativo}",
        "tese": f"teste com {ativo}",
        "acao": "abrir",
        "instrumento": "acao",
        "ativo": ativo,
        "stop": None,
        "alvo": None,
        "conviccao": 5,
        "prazo_pregoes": None,
    }
    return Ordem.model_validate({**padrao, **campos})
