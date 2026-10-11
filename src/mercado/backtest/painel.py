"""`PainelPIT`: a única fonte de dados do motor, com guarda anti-futuro (ADR 0010).

Consultar `BaseEm(t)` a cada pregão (~3.500 consultas por Rodada) tornaria a meta de 5 minutos inviável. O painel
é carregado uma vez, por `painel_da_base(base, inicio, fim=)`, de uma `BaseEm(fim)` aberta (a porta única de leitura,
ADR 0007: nada aqui lê Parquet ou DuckDB direto; em produção quem abre a base é `rodada.executar_rodada`) e depois
só entrega o que estava liberado no pregão corrente:

- `em(t)` move o cursor para o pregão `t` e devolve a `VisaoPregao` de `t`. O cursor só avança: `t` anterior ao
  cursor levanta `CursorRetroativo` (repetir o mesmo `t` é permitido: a mesma visão, para o avanço idempotente do
  Paper trading). `t` depois do `fim` do painel levanta `AcessoFuturoError` (a base foi aberta em `fim`).
- Toda leitura da visão devolve só linhas com `data <= t` **e** `liberado_em <= t`; pedir uma data depois de `t`
  levanta `AcessoFuturoError`. Uma linha de data passada ainda não liberada em `t` simplesmente não aparece.
- Cada leitura é contada (`acessos`) e a maior data/liberação já entregue fica em `maior_data_lida` (o teste de
  propriedade confere que ela nunca passa do cursor; as métricas da Rodada reportam os acessos).

O que é carregado (techspec, "Riscos Conhecidos"): os pregões; os preços do lote padrão dos ativos do Universo dos
meses do Split (ações/ETFs e objetos de opções) mais os `extras` (ativos com posição na Conta, BOVA11 de
referência), desde `HISTORICO_DIAS` antes do início (janela de liquidez); o CDI; o Universo; o setor (FCA, por
versão liberada); o IBOV; e os proventos desses ativos. As cadeias de opções entram com a simulação de opções.

A lista de pregões e o `calendario` (o calendário da B3, `regras.calendario`) são a exceção declarada: o motor itera
os pregões do Split e precisa saber qual é o pregão seguinte, inclusive depois do `fim` (o último pregão do mês vence
os débitos de IR), o que o calendário da B3 já publica com antecedência. Em produção o calendário vem de
`calendario_da_base` (os pregões gravados, até depois do Split, mais a projeção pelos feriados); sem ele, o painel usa
os próprios pregões mais a projeção de `config/feriados.yaml`, que não cobre anos passados.
"""

from __future__ import annotations

import bisect
from collections import defaultdict
from collections.abc import Iterable, Sequence
from dataclasses import dataclass
from datetime import date, timedelta
from decimal import Decimal
from typing import Any

import polars as pl

from mercado.pit.base_em import BaseEm
from mercado.regras.calendario import Calendario, carregar_feriados
from mercado.regras.classes import TPMERC_LOTE

ATIVO_REFERENCIA = "BOVA11"
"""Carregado sempre (benchmark de buy & hold e curva de referência da Rodada)."""
HISTORICO_DIAS = 60
"""Dias corridos de preços carregados antes do início da Rodada (cobre a janela de liquidez de 21 pregões)."""
INDICE_REFERENCIA = "IBOV"


class AcessoFuturoError(LookupError):
    """Leitura de um dado com data ou `liberado_em` posterior ao pregão corrente (ADR 0010)."""


class CursorRetroativo(RuntimeError):
    """`em(t)` com `t` anterior ao cursor: o painel só avança."""


class SemPregoes(ValueError):
    """A base não tem pregões no período pedido para o painel."""


@dataclass(frozen=True)
class Barra:
    """A negociação de um ativo num pregão (lote padrão; preços por unidade)."""

    data: date
    abertura: Decimal
    maxima: Decimal
    minima: Decimal
    fechamento: Decimal
    negocios: int
    quantidade: int
    vol_financeiro: Decimal
    classe: str
    liberado_em: date


@dataclass(frozen=True)
class Provento:
    """Um provento em dinheiro ou evento societário de um ativo (linha da tabela `proventos`).

    `fator` é a razão do evento (ações depois ÷ ações antes; nulo no dinheiro) e `valor` o dinheiro bruto por ação
    (nulo nos eventos). `efetivo_em` = max(data-ex, liberação): o pregão a partir do qual o motor pode aplicá-lo."""

    ticker: str
    isin: str
    tipo: str
    data_aprovacao: date
    data_com: date
    data_ex: date
    data_pagamento: date | None
    valor: Decimal | None
    fator: Decimal | None
    parcela: int
    liberado_em: date

    @property
    def efetivo_em(self) -> date:
        return max(self.data_ex, self.liberado_em)


@dataclass(frozen=True)
class _Datado[T]:
    """Valores com a data a que se referem e a data em que foram liberados, em ordem de data."""

    datas: tuple[date, ...]
    liberados: tuple[date, ...]
    valores: tuple[T, ...]


def _datado[T](linhas: Iterable[tuple[date, date, T]]) -> _Datado[T]:
    ordenadas = sorted(linhas, key=lambda linha: linha[0])
    return _Datado(
        tuple(d for d, _, _ in ordenadas), tuple(lib for _, lib, _ in ordenadas), tuple(v for _, _, v in ordenadas)
    )


@dataclass(frozen=True)
class _MesUniverso:
    mes: date
    liberado_em: date
    acoes_etfs: frozenset[str]
    objetos_opcoes: frozenset[str]


class PainelPIT:
    """Dados de uma Rodada carregados uma vez, entregues pregão a pregão sem nada do futuro (ver o módulo).

    O construtor recebe os quadros já lidos (no schema canônico das tabelas, só as colunas usadas); em produção quem
    os lê é `painel_da_base`, de uma `BaseEm(fim)` aberta por `rodada.executar_rodada`. `inicio` e `fim` precisam ser
    pregões da lista `pregoes` e do `calendario` (padrão: os `pregoes` mais a projeção pelos feriados cadastrados).
    """

    def __init__(
        self,
        *,
        inicio: date,
        fim: date,
        pregoes: Sequence[date],
        precos: pl.DataFrame,
        macro: pl.DataFrame,
        universo: pl.DataFrame,
        empresas: pl.DataFrame | None = None,
        indices: pl.DataFrame | None = None,
        proventos: pl.DataFrame | None = None,
        calendario: Calendario | None = None,
    ):
        todos = sorted(set(pregoes))
        if inicio not in todos or fim not in todos or fim < inicio:
            raise ValueError(f"início ({inicio}) e fim ({fim}) precisam ser pregões da base, nessa ordem")
        if todos[-1] > fim:
            raise ValueError(f"pregões depois do fim ({fim}) não podem entrar no painel (a base é aberta em fim)")
        self.calendario = calendario if calendario is not None else Calendario(todos, carregar_feriados())
        """O calendário da B3 (exceção declarada da guarda): diz o pregão seguinte, inclusive depois do `fim`."""
        if not (self.calendario.eh_pregao(inicio) and self.calendario.eh_pregao(fim)):
            raise ValueError(f"início ({inicio}) e fim ({fim}) precisam ser pregões do calendário")
        self.inicio = inicio
        self.fim = fim
        self._todos_pregoes = tuple(todos)
        self._indice_pregao = {d: i for i, d in enumerate(todos)}
        self._cursor: date | None = None
        self.acessos = 0
        self.maior_data_lida: date | None = None
        self._series = _series_de_precos(precos)
        self._cdi: _Datado[Decimal] = _datado(
            (r["data_ref"], r["liberado_em"], r["valor"])
            for r in macro.filter(pl.col("serie") == "cdi").iter_rows(named=True)
        )
        self._universo = _meses_de_universo(universo)
        self._setores = _setores(empresas)
        self._indices: _Datado[Decimal] = _datado(
            (r["data"], r["liberado_em"], r["valor"])
            for r in (
                () if indices is None else indices.filter(pl.col("indice") == INDICE_REFERENCIA).iter_rows(named=True)
            )
        )
        self._proventos = proventos
        self._proventos_por_efetivo = _proventos_por_efetivo(proventos)
        self._efetivos = tuple(p.efetivo_em for p in self._proventos_por_efetivo)

    # --- calendário ---------------------------------------------------------------------------------------------

    @property
    def pregoes(self) -> tuple[date, ...]:
        """Os pregões da Rodada, de `inicio` a `fim` (o calendário: exceção declarada da guarda)."""
        de = self._indice_pregao[self.inicio]
        return self._todos_pregoes[de : self._indice_pregao[self.fim] + 1]

    @property
    def primeiro_pregao(self) -> date:
        """O pregão mais antigo carregado (o histórico vai `HISTORICO_DIAS` antes do início da Rodada)."""
        return self._todos_pregoes[0]

    def contar_pregoes(self, de: date, ate: date) -> int:
        """Quantos pregões carregados há de `de` a `ate`, os dois inclusive (0 se `ate < de`)."""
        return max(0, bisect.bisect_right(self._todos_pregoes, ate) - bisect.bisect_left(self._todos_pregoes, de))

    def pregoes_antes(self, t: date, n: int) -> tuple[date, ...]:
        """Os `n` pregões carregados imediatamente antes de `t` (menos, se o histórico não alcança)."""
        i = bisect.bisect_left(self._todos_pregoes, t)
        return self._todos_pregoes[max(0, i - n) : i]

    # --- cursor -------------------------------------------------------------------------------------------------

    @property
    def cursor(self) -> date | None:
        return self._cursor

    def em(self, t: date) -> VisaoPregao:
        """Avança o cursor para o pregão `t` e devolve a visão dele (ver o módulo)."""
        if t > self.fim:
            raise AcessoFuturoError(f"{t} é depois do fim do painel ({self.fim}): a base foi aberta em {self.fim}")
        if t not in self._indice_pregao or t < self.inicio:
            raise ValueError(f"{t} não é pregão da Rodada ({self.inicio} a {self.fim})")
        if self._cursor is not None and t < self._cursor:
            raise CursorRetroativo(f"o painel já está em {self._cursor}; não volta para {t}")
        self._cursor = t
        return VisaoPregao(self, t)

    # --- leitura guardada (usada pela visão) --------------------------------------------------------------------

    def _exigir_ate(self, t: date, d: date) -> None:
        if self._cursor is None or t > self._cursor:
            raise AcessoFuturoError(f"visão de {t} usada com o cursor em {self._cursor}")
        if d > t:
            raise AcessoFuturoError(f"leitura de {d} no pregão {t}: dado do futuro")

    def _entregue(self, t: date, data: date, liberado: date) -> None:
        """Conta a leitura e confere a guarda na saída (defesa em profundidade)."""
        if data > t or liberado > t:
            raise AcessoFuturoError(f"linha de {data} (liberada em {liberado}) entregue no pregão {t}")
        mais_recente = max(data, liberado)
        if self.maior_data_lida is None or mais_recente > self.maior_data_lida:
            self.maior_data_lida = mais_recente

    def _barra(self, t: date, ticker: str, d: date) -> Barra | None:
        self._exigir_ate(t, d)
        self.acessos += 1
        serie = self._series.get(ticker)
        if serie is None:
            return None
        i = bisect.bisect_left(serie.datas, d)
        if i == len(serie.datas) or serie.datas[i] != d or serie.liberados[i] > t:
            return None
        self._entregue(t, d, serie.liberados[i])
        return serie.valores[i]

    def _ultima_barra(self, t: date, ticker: str, ate: date) -> Barra | None:
        self._exigir_ate(t, ate)
        self.acessos += 1
        serie = self._series.get(ticker)
        if serie is None:
            return None
        i = bisect.bisect_right(serie.datas, ate) - 1
        while i >= 0 and serie.liberados[i] > t:
            i -= 1
        if i < 0:
            return None
        self._entregue(t, serie.datas[i], serie.liberados[i])
        return serie.valores[i]

    def _valor_datado[T](self, t: date, datado: _Datado[T], d: date) -> T | None:
        self._exigir_ate(t, d)
        self.acessos += 1
        i = bisect.bisect_left(datado.datas, d)
        if i == len(datado.datas) or datado.datas[i] != d or datado.liberados[i] > t:
            return None
        self._entregue(t, d, datado.liberados[i])
        return datado.valores[i]

    def _ultimo_datado[T](self, t: date, datado: _Datado[T]) -> tuple[date, T] | None:
        self._exigir_ate(t, t)
        self.acessos += 1
        i = bisect.bisect_right(datado.datas, t) - 1
        while i >= 0 and datado.liberados[i] > t:
            i -= 1
        if i < 0:
            return None
        self._entregue(t, datado.datas[i], datado.liberados[i])
        return datado.datas[i], datado.valores[i]

    def _mes_universo(self, t: date) -> _MesUniverso | None:
        self._exigir_ate(t, t)
        self.acessos += 1
        visiveis = [m for m in self._universo if m.mes <= t and m.liberado_em <= t]
        if not visiveis:
            return None
        mes = max(visiveis, key=lambda m: m.mes)
        self._entregue(t, mes.mes, mes.liberado_em)
        return mes

    def _setor(self, t: date, ticker: str) -> str | None:
        self._exigir_ate(t, t)
        self.acessos += 1
        versoes = [v for v in self._setores.get(ticker, ()) if v[0] <= t]
        if not versoes:
            return None
        # A versão liberada mais recente; no mesmo dia, a de maior id_documento.
        liberado, _, setor = max(versoes, key=lambda v: (v[0], v[1]))
        self._entregue(t, liberado, liberado)
        return setor

    def _proventos_visiveis(self, t: date) -> pl.DataFrame:
        self._exigir_ate(t, t)
        self.acessos += 1
        if self._proventos is None:
            return pl.DataFrame()
        visiveis = self._proventos.filter(pl.col("liberado_em") <= t)
        for liberado in visiveis["liberado_em"].unique():
            self._entregue(t, liberado, liberado)
        return visiveis

    def _proventos_efetivos(self, t: date, depois_de: date | None) -> tuple[Provento, ...]:
        self._exigir_ate(t, t)
        self.acessos += 1
        de = 0 if depois_de is None else bisect.bisect_right(self._efetivos, depois_de)
        saida = self._proventos_por_efetivo[de : bisect.bisect_right(self._efetivos, t)]
        for provento in saida:
            self._entregue(t, provento.data_ex, provento.liberado_em)
        return saida


class VisaoPregao:
    """O que o motor enxerga no pregão `t`: nada com data ou `liberado_em` depois de `t` (ver `PainelPIT`)."""

    def __init__(self, painel: PainelPIT, t: date):
        self._painel = painel
        self.t = t

    def barra(self, ticker: str, d: date | None = None) -> Barra | None:
        """A negociação de `ticker` no pregão `d` (padrão: `t`); None se ele não negociou (sem negócio)."""
        return self._painel._barra(self.t, ticker, self.t if d is None else d)

    def ultima_barra(self, ticker: str, ate: date | None = None) -> Barra | None:
        """A última negociação de `ticker` até `ate` (padrão: `t`): o último preço conhecido, para marcar a mercado,
        ou o último fechamento até a data-com de um evento."""
        return self._painel._ultima_barra(self.t, ticker, self.t if ate is None else ate)

    def volume_medio(self, ticker: str, pregoes: int) -> Decimal:
        """Volume financeiro médio de `ticker` nos `pregoes` pregões antes de `t` (sem negócio conta 0; com menos
        histórico carregado, a média é sobre os pregões disponíveis; 0 sem nenhum)."""
        janela = self._painel.pregoes_antes(self.t, pregoes)
        if not janela:
            return Decimal(0)
        total = Decimal(0)
        for d in janela:
            barra = self.barra(ticker, d)
            if barra is not None:
                total += barra.vol_financeiro
        return total / len(janela)

    def cdi(self, data_ref: date) -> Decimal | None:
        """CDI (% ao dia) de `data_ref`, se já liberado em `t` (o CDI de um pregão sai no seguinte)."""
        return self._painel._valor_datado(self.t, self._painel._cdi, data_ref)

    def ultimo_cdi(self) -> tuple[date, Decimal] | None:
        """O CDI mais recente já liberado em `t` (data de referência, % ao dia)."""
        return self._painel._ultimo_datado(self.t, self._painel._cdi)

    def ibov(self) -> Decimal | None:
        """O IBOV de fechamento mais recente até `t`."""
        ultimo = self._painel._ultimo_datado(self.t, self._painel._indices)
        return None if ultimo is None else ultimo[1]

    def universo(self) -> frozenset[str]:
        """As ações/ETFs do Universo vigente em `t` (vazio antes do primeiro Universo)."""
        mes = self._painel._mes_universo(self.t)
        return frozenset() if mes is None else mes.acoes_etfs

    def objetos_opcoes(self) -> frozenset[str]:
        """Os ativos-objeto com opções no Universo vigente em `t`."""
        mes = self._painel._mes_universo(self.t)
        return frozenset() if mes is None else mes.objetos_opcoes

    def setor(self, ticker: str) -> str | None:
        """Setor de atividade do FCA mais recente liberado até `t` (None para ETF ou ativo sem cadastro)."""
        return self._painel._setor(self.t, ticker)

    def proventos(self) -> pl.DataFrame:
        """Proventos e eventos liberados até `t` dos ativos carregados."""
        return self._painel._proventos_visiveis(self.t)

    def proventos_efetivos(self, depois_de: date | None) -> tuple[Provento, ...]:
        """Proventos e eventos com data-ex e liberação até `t` que ficaram aplicáveis (`efetivo_em`) depois de
        `depois_de` (None: todos até `t`), em ordem de `efetivo_em`, data-ex, ticker e tipo. Pedido a cada pregão com
        o pregão anterior, entrega cada evento uma única vez: no seu data-ex ou, se foi liberado depois, no pregão
        da liberação. Linhas sem data-ex (calendário ainda desconhecido) não entram."""
        return self._painel._proventos_efetivos(self.t, depois_de)


def _series_de_precos(precos: pl.DataFrame) -> dict[str, _Datado[Barra]]:
    if "tpmerc" in precos.columns:
        precos = precos.filter(pl.col("tpmerc") == TPMERC_LOTE)
    por_ticker: dict[str, list[tuple[date, date, Barra]]] = defaultdict(list)
    for r in precos.iter_rows(named=True):
        barra = Barra(
            data=r["data"],
            abertura=r["abertura"],
            maxima=r["maxima"],
            minima=r["minima"],
            fechamento=r["fechamento"],
            negocios=r["negocios"],
            quantidade=r["quantidade"],
            vol_financeiro=r["vol_financeiro"],
            classe=r["classe"],
            liberado_em=r["liberado_em"],
        )
        por_ticker[r["ticker"]].append((r["data"], r["liberado_em"], barra))
    series = {ticker: _datado(linhas) for ticker, linhas in por_ticker.items()}
    for ticker, serie in series.items():
        if len(set(serie.datas)) != len(serie.datas):
            raise ValueError(f"preços de {ticker} com pregão repetido no lote padrão")
    return series


def _proventos_por_efetivo(proventos: pl.DataFrame | None) -> tuple[Provento, ...]:
    if proventos is None or proventos.is_empty():
        return ()
    linhas = [
        Provento(
            ticker=r["ticker"],
            isin=r["isin"],
            tipo=r["tipo"],
            data_aprovacao=r["data_aprovacao"],
            data_com=r["data_com"],
            data_ex=r["data_ex"],
            data_pagamento=r["data_pagamento"],
            valor=r["valor"],
            fator=r["fator"],
            parcela=r["parcela"],
            liberado_em=r["liberado_em"],
        )
        for r in proventos.filter(pl.col("data_ex").is_not_null() & pl.col("ticker").is_not_null()).iter_rows(
            named=True
        )
    ]
    return tuple(
        sorted(
            linhas, key=lambda p: (p.efetivo_em, p.data_ex, p.ticker, p.tipo, p.data_com, p.data_aprovacao, p.parcela)
        )
    )


def _meses_de_universo(universo: pl.DataFrame) -> tuple[_MesUniverso, ...]:
    """Um `_MesUniverso` por mês; o mês fica visível quando a última das suas linhas foi liberada."""
    liberados: dict[date, date] = {}
    acoes_etfs: dict[date, set[str]] = defaultdict(set)
    objetos: dict[date, set[str]] = defaultdict(set)
    for r in universo.select("mes", "ticker", "liberado_em", "acoes_etfs", "objeto_opcoes").iter_rows(named=True):
        mes = r["mes"]
        liberados[mes] = max(liberados.get(mes, r["liberado_em"]), r["liberado_em"])
        if r["acoes_etfs"]:
            acoes_etfs[mes].add(r["ticker"])
        if r["objeto_opcoes"]:
            objetos[mes].add(r["ticker"])
    return tuple(
        _MesUniverso(mes, liberados[mes], frozenset(acoes_etfs[mes]), frozenset(objetos[mes]))
        for mes in sorted(liberados)
    )


def _setores(empresas: pl.DataFrame | None) -> dict[str, tuple[tuple[date, int, str | None], ...]]:
    if empresas is None or empresas.is_empty():
        return {}
    por_ticker: dict[str, list[tuple[date, int, str | None]]] = defaultdict(list)
    for r in empresas.select("ticker", "liberado_em", "id_documento", "setor").iter_rows(named=True):
        por_ticker[r["ticker"]].append((r["liberado_em"], r["id_documento"], r["setor"]))
    return {ticker: tuple(versoes) for ticker, versoes in por_ticker.items()}


def painel_da_base(
    base: BaseEm,
    inicio: date,
    *,
    fim: date | None = None,
    extras: Iterable[str] = (),
    calendario: Calendario | None = None,
) -> PainelPIT:
    """O painel lido de uma `BaseEm` aberta, do primeiro ao último pregão da base entre `inicio` e `fim` (padrão:
    `base.d`; nunca depois dele). As datas não precisam ser pregões (um Split vai de 1/jan a 31/dez); `SemPregoes`
    se não há nenhum pregão no período. É o único ponto de entrada (em produção, `rodada.executar_rodada` abre a
    `BaseEm` no fim do Split e chama esta função, com o `calendario` da base)."""
    fim = base.d if fim is None else fim
    if fim > base.d:
        raise AcessoFuturoError(f"painel até {fim} numa base aberta em {base.d}")
    desde_pedido = inicio - timedelta(days=HISTORICO_DIAS)
    todos = base.sql("SELECT data FROM pregoes WHERE data >= ? AND data <= ? ORDER BY data", [desde_pedido, fim])[
        "data"
    ].to_list()
    dentro = [d for d in todos if d >= inicio]
    if not dentro:
        raise SemPregoes(f"a base não tem pregões de {inicio} a {fim}")
    inicio, fim = dentro[0], dentro[-1]
    desde = inicio - timedelta(days=HISTORICO_DIAS)
    pregoes = [d for d in todos if d >= desde]
    mes_inicio = date(inicio.year, inicio.month, 1)
    universo = base.sql("SELECT * FROM universo WHERE mes >= ? ORDER BY mes, ticker", [_mes_anterior(mes_inicio)])
    tickers = sorted(
        set(universo.filter(pl.col("acoes_etfs") | pl.col("objeto_opcoes"))["ticker"].to_list()) | set(extras)
    )
    parametros: dict[str, Any] = {"tickers": tickers}
    empresas = base.sql(
        "SELECT ticker, liberado_em, id_documento, setor FROM empresas_versoes WHERE list_contains($tickers, ticker)",
        parametros,
    )
    return PainelPIT(
        inicio=inicio,
        fim=fim,
        pregoes=pregoes,
        precos=base.precos(tickers, desde=desde),
        macro=base.macro(["cdi"]).filter(pl.col("data_ref") >= desde),
        universo=universo,
        empresas=empresas,
        indices=base.sql("SELECT * FROM indices WHERE indice = ? AND data >= ?", [INDICE_REFERENCIA, desde]),
        proventos=base.proventos(tickers),
        calendario=calendario,
    )


def _mes_anterior(mes: date) -> date:
    return date(mes.year - 1, 12, 1) if mes.month == 1 else date(mes.year, mes.month - 1, 1)
