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
- Opções sobre PETR4, vencimento 2012-03-19 (pregão 53; PETR4 fecha a 22,65 nele): call americana PETRC21 (strike
  21) só nos pregões pares; call americana PETRC22 (strike 22), puts europeias PETRO19 (strike 19), PETRO20 (strike
  20) e PETRO23 (strike 23) em todos os pregões até o vencimento (`SERIES_OPCOES`). A vol implícita de cada negócio
  (`opcoes_gregas`) é calculada pelo próprio PRD #1 (`derivados.opcoes_gregas.calcular_gregas`).
- BBDC4 (ação, eventos): fechamento 30,00 + 0,10·i até o pregão 39 e metade disso desde o data-ex do desdobramento
  1:2 (pregão 40): 15,00 + 0,05·i; abertura = fechamento + 0,02 (+ 0,01 depois do desdobramento); volume R$ 50 mi
  (10 bps). Proventos (`PROVENTOS_BBDC4`): dividendo de 0,50 e JCP de 0,40 com data-com no pregão 14 (dividendo
  pago no pregão 25; JCP sem data de pagamento), subscrição com data-com no pregão 20, desdobramento 1:2 com
  data-com no pregão 39 e um dividendo de 0,20 com data-com no pregão 42 liberado só no pregão 45 (tardio).
- OGXP3 (ação, deslistada): fechamento 5,00 − 0,02·i, negocia só até o pregão 25 (2012-02-06); volume R$ 10 mi
  (25 bps); no Universo de jan e fev.
- CDI (% ao dia) por mês: jan 0,039270; fev 0,037430; mar 0,036680; o de cada pregão liberado no seguinte.
"""

from __future__ import annotations

from collections.abc import Iterable, Mapping
from dataclasses import dataclass
from datetime import UTC, date, datetime, timedelta
from decimal import Decimal
from pathlib import Path
from typing import Any

import polars as pl

from mercado.backtest.ordens import Ordem
from mercado.backtest.painel import PainelPIT
from mercado.config import Config, carregar_config
from mercado.qualidade.estado import Estado, gravar_estado
from mercado.regras.calendario import Calendario, Feriados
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
FERIADOS_2012 = frozenset({date(2012, 3, 28), date(2012, 3, 29), date(2012, 3, 30)})
"""Os dias sem pregão do calendário do brinquedo depois do último pregão (fictícios: março acaba no 59, 27/03)."""
CALENDARIO = Calendario(PREGOES, Feriados({2012: FERIADOS_2012}))
"""O calendário da B3 do brinquedo: os 60 pregões e, depois deles, a projeção sem os `FERIADOS_2012` (o pregão seguinte
ao 59 é 02/04, então o 59 é o último pregão de março). É o que `painel` usa e o que a Rodada pela base em disco precisa
receber (`executar_rodada(..., calendario=b.CALENDARIO)`: `config/feriados.yaml` não tem 2012)."""

VENCIMENTO = date(2012, 3, 19)
SEM_NEGOCIO_VALE3 = PREGOES[10]
CDI_POR_MES = {1: Decimal("0.039270"), 2: Decimal("0.037430"), 3: Decimal("0.036680")}
ULTIMO_PREGAO_OGXP3 = 25
DATA_EX_DESDOBRAMENTO = 40
UNIVERSO_POR_MES = {
    date(2012, 1, 1): ("BOVA11", "PETR4", "VALE3", "BBDC4", "OGXP3"),
    date(2012, 2, 1): ("BOVA11", "PETR4", "VALE3", "BBDC4", "OGXP3"),
    date(2012, 3, 1): ("BOVA11", "PETR4", "BBDC4"),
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
    if ticker == "BBDC4":
        antes = _d("30.00") + _d("0.10") * i
        return antes if i < DATA_EX_DESDOBRAMENTO else antes / 2
    if ticker == "OGXP3":
        return _d("5.00") - _d("0.02") * i
    raise KeyError(ticker)


def abertura(ticker: str, i: int) -> Decimal:
    if ticker == "BBDC4":
        return fechamento(ticker, i) + (_d("0.02") if i < DATA_EX_DESDOBRAMENTO else _d("0.01"))
    return (
        fechamento(ticker, i)
        + {"BOVA11": _d("-0.05"), "PETR4": _d("0.03"), "VALE3": _d("0.02"), "OGXP3": _d("0.01")}[ticker]
    )


VOLUME = {
    "BOVA11": _d("120000000.00"),
    "PETR4": _d("30000000.00"),
    "VALE3": _d("3000000.00"),
    "BBDC4": _d("50000000.00"),
    "OGXP3": _d("10000000.00"),
}
QUANTIDADE = {"BOVA11": 2_000_000, "PETR4": 1_500_000, "VALE3": 5_000, "BBDC4": 1_000_000, "OGXP3": 2_000_000}
CLASSE = {"BOVA11": "etf", "PETR4": "acao", "VALE3": "acao", "BBDC4": "acao", "OGXP3": "acao"}
ISIN = {
    "BOVA11": "BRBOVACTF003",
    "PETR4": "BRPETRACNPR6",
    "VALE3": "BRVALEACNOR0",
    "BBDC4": "BRBBDCACNPR8",
    "OGXP3": "BROGXPACNOR3",
}
ESPECI = {"BOVA11": "CI", "PETR4": "PN", "VALE3": "ON", "BBDC4": "PN", "OGXP3": "ON"}


def negocia(ticker: str, i: int) -> bool:
    """Se `ticker` tem negócio no pregão `i` (VALE3 falha no pregão 10; OGXP3 para depois do 25)."""
    if ticker == "VALE3":
        return PREGOES[i] != SEM_NEGOCIO_VALE3
    if ticker == "OGXP3":
        return i <= ULTIMO_PREGAO_OGXP3
    return True


@dataclass(frozen=True)
class EventoBrinquedo:
    """Um provento ou evento do brinquedo, com os índices dos pregões (aprovação, data-com, pagamento)."""

    tipo: str
    aprovacao: int
    data_com: int
    pagamento: int | None = None
    valor: Decimal | None = None
    fator: Decimal | None = None
    liberado: int | None = None
    """Pregão da liberação (padrão: o seguinte à aprovação)."""

    @property
    def data_ex(self) -> int:
        return self.data_com + 1

    @property
    def liberado_em(self) -> int:
        return self.aprovacao + 1 if self.liberado is None else self.liberado


PROVENTOS_BBDC4 = (
    EventoBrinquedo("dividendo", aprovacao=5, data_com=14, pagamento=25, valor=_d("0.50")),
    EventoBrinquedo("jcp", aprovacao=5, data_com=14, valor=_d("0.40")),
    EventoBrinquedo("subscricao", aprovacao=10, data_com=20, valor=_d("25.00"), fator=_d("0.1")),
    EventoBrinquedo("desdobramento", aprovacao=30, data_com=39, fator=_d("2")),
    EventoBrinquedo("dividendo", aprovacao=44, data_com=42, pagamento=50, valor=_d("0.20")),
)
"""O último é tardio: aprovado (e liberado no pregão 45) depois do data-ex (pregão 43)."""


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
        "especi": ESPECI[ticker],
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


@dataclass(frozen=True)
class SerieBrinquedo:
    """Uma série de opção sobre PETR4 do brinquedo: prêmio (fechamento = abertura) = `base` + `passo`·i."""

    ticker: str
    tipo: str
    strike: Decimal
    base: Decimal
    passo: Decimal
    so_pares: bool = False

    def premio(self, i: int) -> Decimal:
        return self.base + self.passo * i

    def negocia(self, i: int) -> bool:
        return PREGOES[i] <= VENCIMENTO and (not self.so_pares or i % 2 == 0)


SERIES_OPCOES = (
    SerieBrinquedo("PETRO19", "put", _d("19.00"), _d("0.60"), _d("-0.005")),
    SerieBrinquedo("PETRC21", "call", _d("21.00"), _d("0.80"), _d("0.01"), so_pares=True),
    SerieBrinquedo("PETRC22", "call", _d("22.00"), _d("0.40"), _d("0.008")),
    SerieBrinquedo("PETRO20", "put", _d("20.00"), _d("0.90"), _d("-0.015")),
    SerieBrinquedo("PETRO23", "put", _d("23.00"), _d("3.10"), _d("-0.045")),
)
SERIE = {s.ticker: s for s in SERIES_OPCOES}
PREGAO_VENCIMENTO = PREGOES.index(VENCIMENTO)


def _linhas_opcoes() -> list[dict[str, Any]]:
    linhas = []
    for i, d in enumerate(PREGOES):
        series = [(s.ticker, s.tipo, s.strike, s.premio(i)) for s in SERIES_OPCOES if s.negocia(i)]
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


def _opcoes_gregas(opcoes: pl.DataFrame) -> pl.DataFrame:
    """A vol implícita e as gregas de cada negócio das opções, pelo cálculo do PRD #1 (`calcular_gregas`), com os
    insumos de `BaseEm(d)` do brinquedo: o fechamento de PETR4 em d, o CDI de d−1 (o último liberado em d) e nenhum
    provento de PETR4."""
    from mercado.config import GregasConfig
    from mercado.derivados.opcoes_gregas import InsumosDoPregao, Spot, Taxa, calcular_gregas

    proventos = pl.DataFrame(
        schema={"isin": pl.String, "data_ex": pl.Date, "valor": pl.Decimal(24, 12), "qualidade": pl.String}
    )
    partes = []
    colunas = ["ticker", "objeto_ticker", "tipo", "estilo", "strike", "vencimento", "fechamento", "negocios"]
    for i, d in enumerate(PREGOES):
        do_dia = opcoes.filter(pl.col("data") == d)
        if do_dia.is_empty():
            continue
        insumos = InsumosDoPregao(
            d,
            do_dia.select(*colunas, pl.col("qualidade").cast(pl.String), "carga_id").sort("ticker"),
            {"PETR4": Spot(fechamento("PETR4", i), ISIN["PETR4"], "original")},
            Taxa(cdi(i - 1), PREGOES[i - 1], "original") if i > 0 else None,
            proventos,
        )
        partes.append(calcular_gregas(insumos, CALENDARIO, GregasConfig()))
    return pl.concat(partes).cast(REGISTRO["opcoes_gregas"].schema)


def quadros() -> dict[str, pl.DataFrame]:
    """As tabelas canônicas do mercado de brinquedo."""
    precos = [_linha_preco(ticker, i) for i in range(len(PREGOES)) for ticker in ISIN if negocia(ticker, i)]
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
    opcoes = _quadro("opcoes", _linhas_opcoes())
    return {
        "pregoes": _quadro("pregoes", [{"data": d, **_comuns(d)} for d in PREGOES]),
        "precos": _quadro("precos", precos),
        "opcoes": opcoes,
        "opcoes_gregas": _opcoes_gregas(opcoes),
        "macro": _quadro("macro", macro),
        "universo": _quadro("universo", universo),
        "empresas": _quadro("empresas", empresas),
        "indices": _quadro("indices", indices),
        "proventos": _quadro("proventos", [_linha_provento("BBDC4", e) for e in PROVENTOS_BBDC4]),
    }


def _linha_provento(ticker: str, evento: EventoBrinquedo) -> dict[str, Any]:
    return {
        "emissor": ticker[:4],
        "ticker": ticker,
        "isin": ISIN[ticker],
        "tipo": evento.tipo,
        "data_aprovacao": PREGOES[evento.aprovacao],
        "data_com": PREGOES[evento.data_com],
        "data_ex": PREGOES[evento.data_ex],
        "data_pagamento": None if evento.pagamento is None else PREGOES[evento.pagamento],
        "valor": evento.valor,
        "fator": evento.fator,
        "parcela": 1,
        "liberado_apos_data_com": evento.liberado_em > evento.data_com,
        **_comuns(PREGOES[evento.aprovacao], PREGOES[evento.liberado_em]),
    }


def adulterar(tabelas: Mapping[str, pl.DataFrame], depois_de: date) -> dict[str, pl.DataFrame]:
    """Cópia das tabelas com lixo em toda linha cujos dados (ou liberação) são de depois de `depois_de`: preços × 1000
    e quantidades × 1000 em `precos`/`opcoes`, CDI × 1000, Universo trocado (sem ninguém), IBOV × 1000 e valor e
    razão × 1000 nos proventos liberados depois (um provento liberado antes, mesmo com data-ex futura, já era
    conhecido). Os pregões (o calendário) ficam iguais."""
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
    gregas = tabelas["opcoes_gregas"]
    saida["opcoes_gregas"] = gregas.with_columns(
        pl.when(futuro | (pl.col("data") > depois_de)).then(pl.col("iv") * 1000).otherwise(pl.col("iv")).alias("iv")
    ).cast(REGISTRO["opcoes_gregas"].schema)
    proventos = tabelas["proventos"]
    saida["proventos"] = proventos.with_columns(
        pl.when(futuro).then(pl.col("valor") * 1000).otherwise(pl.col("valor")).alias("valor"),
        pl.when(futuro).then(pl.col("fator") * 1000).otherwise(pl.col("fator")).alias("fator"),
    ).cast(REGISTRO["proventos"].schema)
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


def painel(
    tabelas: Mapping[str, pl.DataFrame] | None = None,
    *,
    inicio: date = INICIO,
    fim: date = FIM,
    calendario: Calendario | None = None,
) -> PainelPIT:
    """`PainelPIT` em memória sobre o brinquedo (ou `tabelas`), sem passar por disco, com o `calendario` dado ou o
    `CALENDARIO` do brinquedo (um painel truncado em `fim` ainda sabe o pregão seguinte: o fim do painel não é fim
    de mês)."""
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
        opcoes=opcoes_com_iv(t).filter(pl.col("liberado_em") <= fim),
        calendario=calendario if calendario is not None else CALENDARIO,
    )


def opcoes_com_iv(tabelas: Mapping[str, pl.DataFrame]) -> pl.DataFrame:
    """As linhas de `opcoes` com a `iv` de `opcoes_gregas` do mesmo pregão (o que `painel_da_base` lê da base)."""
    gregas = tabelas["opcoes_gregas"].select("data", "ticker", "iv")
    return tabelas["opcoes"].join(gregas, on=["data", "ticker"], how="left")


def ordens_eventos() -> list[Ordem]:
    """As Ordens da Rodada de gatilhos, eventos e proventos (configuração padrão; esperado em `esperado.py`)."""
    p = PREGOES
    return [
        ordem("BBDC4", p[2], stop=_d("25.00")),  # proventos, subscrição, desdobramento e dividendo tardio
        ordem("VALE3", p[2], stop=_d("39.00"), prazo_pregoes=7),  # prazo vence no 9; sem negócio no 10; sai no 11
        ordem("OGXP3", p[3], stop=_d("4.00")),  # para de negociar no 25: deslistada no 47
        ordem("PETR4", p[5], stop=_d("19.00"), alvo=_d("21.00")),  # alvo no pregão 16
        ordem("PETR4", p[20], stop=_d("20.90")),  # entra no 21 e sai no stop no mesmo pregão: day trade
    ]


def ordens_ir() -> list[Ordem]:
    """As Ordens da Rodada do IR mensal (configuração padrão; esperado em `esperado.py`, contas no LEIAME): jan com
    prejuízo comum (vendas de ações > R$ 20 mil), fev com ETF tributado depois de compensar o prejuízo e um day trade
    com perda, mar com ações isentas e um day trade com ganho compensado pelo prejuízo de day trade de fev."""
    p = PREGOES
    return [
        ordem("VALE3", p[0], stop=_d("39.00"), prazo_pregoes=5),  # vende no 6 com perda
        ordem("OGXP3", p[0], stop=_d("4.00"), prazo_pregoes=5),  # vende no 6 com perda
        ordem("BOVA11", p[0], stop=_d("59.00"), prazo_pregoes=30),  # vende no 31 (fev) com ganho
        ordem("PETR4", p[25], stop=_d("21.24")),  # entra no 26 e sai no stop no mesmo pregão: day trade com perda
        ordem("BBDC4", p[42], stop=_d("16.00"), prazo_pregoes=10),  # vende no 53 com ganho, isento
        ordem("PETR4", p[45], stop=_d("22.05"), alvo=_d("22.50")),  # entra no 46 e sai no alvo: day trade com ganho
    ]


def ordens_opcoes() -> list[Ordem]:
    """As Ordens da Rodada de opções (configuração padrão): uma estrutura de cada tipo sobre PETR4, todas até o
    vencimento de 2012-03-19 (pregão 53, PETR4 a 22,65); contas no LEIAME ("Opções")."""
    p = PREGOES
    return [
        ordem(
            "PETR4",
            p[1],
            instrumento="put_coberta",
            series=("PETRO23",),
            stop=_d("3.20"),
            referencia_gatilho="premio",
            id_tese="pc",
        ),  # exercida: compra PETR4 a 23 com o caixa reservado
        ordem("PETR4", p[2], stop=_d("19.00"), id_tese="acoes-vc"),  # as ações que cobrem a venda coberta
        ordem("PETR4", p[4], instrumento="venda_coberta", series=("PETRC22",), stop=_d("19.00"), id_tese="vc"),
        ordem("PETR4", p[5], instrumento="call", series=("PETRC21",), stop=_d("19.50"), id_tese="call"),
        ordem("PETR4", p[6], instrumento="put", series=("PETRO19",), stop=_d("23.50"), id_tese="put"),  # pó
        ordem("PETR4", p[7], instrumento="trava_alta", series=("PETRC21", "PETRC22"), stop=_d("19.00"), id_tese="ta"),
        ordem("PETR4", p[8], instrumento="trava_baixa", series=("PETRO23", "PETRO20"), stop=_d("23.50"), id_tese="tb"),
    ]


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
