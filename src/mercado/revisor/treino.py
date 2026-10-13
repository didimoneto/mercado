"""A Rodada de Treino gravada, lida para o revisor (raio-X e amostra; PRD `revisor` RF-01/RF-03, ADR 0002).

`ler_treino(pasta)` lê uma Rodada do analista (`runs/<id>/`) **só pela visão do revisor** que a Rodada exportou
(`backtest/revisor/`, `backtest.relatorio.revisor` + `rodada.decisoes.exportar_ao_revisor`): `metricas.json`,
`trades.parquet` e, por Data de decisão, `decisoes/<D>/` com `decisao.json` (se a Decisão foi válida), `decisao.md`,
`notas_lidas.json` e `snapshot.json` (a referência ao Snapshot compactado da Rodada). Fora dela, só o `rodada.yaml`,
o `estado.json` e o `referencias.json` (as Estratégias de referência no mesmo Split, agregadas) da Rodada. Nada de
`execucoes.parquet`, `posicoes.parquet`, tentativas, uso ou Ordens.

**Só o Treino** (`RodadaForaDoTreino`): o `rodada.yaml` precisa dizer Split `treino`, o `metricas.json` da visão
também, e a visão precisa ter o `trades.parquet` (a da Validação só tem agregados; a do Teste nem existe). A Rodada
precisa estar concluída (`RodadaRecusada` senão). Um arquivo fora do formato é `TreinoIlegivel`.

Cada trade é ligado **uma vez**, na leitura, à Decisão que o abriu (`TradeDoTreino`): a Data de decisão de entrada
sai do id da Tese (`analista.conversao.id_tese_nova` = `<D>-<n>-<ativo>`, lido por `ler_id_tese_nova`, o inverso ao
lado do construtor), conferido contra a `n`-ésima operação nova da Decisão de D (`Entrada`); um trade cujo id não
confere com uma operação nova gravada fica com a última Data de decisão antes da entrada e sem `Entrada`. O objeto
entregue no exercício de uma estrutura é um trade de ação com o id da Tese da estrutura (`backtest.exercicio`): ele se
liga à mesma operação, e um trade se identifica pelo id **e** o instrumento (`chave_do_trade`; dois trades com a mesma
chave são `TreinoIlegivel`). As revisões são as da posição com o id da Tese nas Decisões depois da de entrada.

O Snapshot de cada Data (`DecisaoTreino.arquivo_snapshot`) é conferido sob demanda (caminho dentro da Rodada, sha256
da referência): só a amostra o extrai.
"""

from __future__ import annotations

from collections import Counter
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from datetime import date
from decimal import Decimal
from functools import cached_property
from pathlib import Path
from typing import Any

import polars as pl
from pydantic import ValidationError

from mercado.analista.chamar import ARQUIVO_DECISAO
from mercado.analista.conversao import IdTeseNova, ler_id_tese_nova
from mercado.analista.decisao import Decisao, DecisaoInvalida, OperacaoNova, RevisaoPosicao, ler_decisao
from mercado.arquivos import decimal_sem_zeros, sha256_arquivo
from mercado.backtest.metricas import Metricas
from mercado.backtest.relatorio.revisor import ARQUIVO_REFERENCIA_SNAPSHOT, DIR_DECISOES, DIR_REVISOR
from mercado.backtest.trades import Trade
from mercado.rodada.decisoes import ReferenciaSnapshot
from mercado.rodada.modelos import (
    PASTA_BACKTEST,
    ConfigRodada,
    RodadaDivergente,
    RodadaInexistente,
    RodadaRecusada,
    ler_config,
    ler_estado,
)
from mercado.rodada.referencias import Referencias, ler_referencias

ARQUIVO_TRADES = "trades.parquet"
ARQUIVO_METRICAS = "metricas.json"


class RodadaForaDoTreino(PermissionError):
    """O revisor só diagnostica Rodadas do Treino (ADR 0002): da Validação vê só agregados; do Teste, nada."""


class TreinoIlegivel(ValueError):
    """A visão do revisor da Rodada está incompleta ou fora do formato."""


@dataclass(frozen=True)
class DecisaoTreino:
    """Uma Decisão da Rodada como o revisor a vê."""

    d: date
    pasta: Path
    """`backtest/revisor/decisoes/<D>/`."""
    decisao: Decisao | None
    """None numa "sem novas posições" (sem `decisao.json`)."""
    snapshot: ReferenciaSnapshot
    rodada: Path
    """A pasta da Rodada (`runs/<id>/`), a que o `snapshot.arquivo` é relativo."""

    def arquivo_snapshot(self) -> Path:
        """O `snapshot.tar.zst` que o analista leu em D, conferido: dentro da Rodada, com sha256 na referência e igual a
        ele (`TreinoIlegivel` senão). Lido sob demanda: o raio-X não precisa do Snapshot (que fica fora do git)."""
        referencia = self.snapshot
        arquivo = (self.rodada / referencia.arquivo).resolve()
        if not arquivo.is_relative_to(self.rodada.resolve()):
            raise TreinoIlegivel(f"snapshot.json de {self.d} aponta para fora da Rodada: {referencia.arquivo}")
        if referencia.sha256 is None or not arquivo.is_file():
            raise TreinoIlegivel(f"o Snapshot de {self.d} não está na Rodada ({referencia.arquivo})")
        if sha256_arquivo(arquivo) != referencia.sha256:
            raise TreinoIlegivel(f"o Snapshot de {self.d} difere do sha256 da referência ({referencia.arquivo})")
        return arquivo


@dataclass(frozen=True)
class Revisao:
    """Uma revisão de posição numa Decisão posterior à entrada."""

    d: date
    revisao: RevisaoPosicao


@dataclass(frozen=True)
class Entrada:
    """A operação nova da Decisão de entrada que abriu o trade."""

    d: date
    """A Data de decisão de entrada (a do id da Tese)."""
    operacao: OperacaoNova
    operacoes_na_decisao: int
    """Quantas operações novas a Decisão de entrada teve."""


@dataclass(frozen=True)
class TradeDoTreino:
    """Um trade ligado, uma vez na leitura (`ler_treino`), à Decisão que o abriu e às revisões da posição."""

    trade: Trade
    d: date | None
    """A Data de decisão de entrada (ver o módulo); None sem Decisão antes da entrada."""
    entrada: Entrada | None
    """None se o id da Tese não confere com uma operação nova da Decisão gravada."""
    revisoes: tuple[Revisao, ...]
    """As revisões da posição (pelo id da Tese) nas Decisões depois da de entrada, em ordem de Data."""

    @property
    def operacao(self) -> OperacaoNova | None:
        """A operação nova que abriu o trade (None sem `Entrada`)."""
        return None if self.entrada is None else self.entrada.operacao

    @property
    def operacoes_na_decisao(self) -> int | None:
        """Quantas operações novas a Decisão de entrada teve (None sem `Entrada`)."""
        return None if self.entrada is None else self.entrada.operacoes_na_decisao

    @property
    def prazo(self) -> int | None:
        """O prazo planejado da operação nova (pregões; None sem `Entrada`)."""
        return None if self.operacao is None else self.operacao.prazo_pregoes

    @property
    def invalidacao(self) -> str | None:
        """A invalidação declarada na operação nova (None sem `Entrada`)."""
        return None if self.operacao is None else self.operacao.invalidacao


@dataclass(frozen=True)
class TreinoGravado:
    diretorio: Path
    """A pasta da Rodada (`runs/<id>/`)."""
    config: ConfigRodada
    revisor: Path
    """A visão do revisor (`backtest/revisor/`)."""
    metricas: Metricas
    trades: tuple[TradeDoTreino, ...]
    """Na ordem do `trades.parquet`."""
    decisoes: Mapping[date, DecisaoTreino]
    """Por Data, em ordem."""
    referencias: Referencias | None
    """As Estratégias de referência no mesmo Split (None se a Rodada não as mediu)."""

    @cached_property
    def fechados(self) -> tuple[TradeDoTreino, ...]:
        """Os trades encerrados, na ordem do `trades.parquet` (o filtro de `backtest.trades.trades_fechados`: os
        abertos no fim da Rodada ficam fora)."""
        return tuple(x for x in self.trades if not x.trade.aberto)


def _entrada(id_tese: IdTeseNova, decisoes: Mapping[date, DecisaoTreino]) -> Entrada | None:
    """A operação nova que o id da Tese aponta, se ela está na Decisão de D gravada e o ativo confere."""
    registro = decisoes.get(id_tese.d)
    novas = () if registro is None or registro.decisao is None else registro.decisao.novas
    if not 1 <= id_tese.indice <= len(novas) or novas[id_tese.indice - 1].ativo != id_tese.ativo:
        return None
    return Entrada(id_tese.d, novas[id_tese.indice - 1], len(novas))


def ligar(trade: Trade, decisoes: Mapping[date, DecisaoTreino]) -> TradeDoTreino:
    """O trade com a Decisão de entrada, a operação nova e as revisões (ver o módulo); `decisoes` em ordem de Data."""
    id_tese = ler_id_tese_nova(trade.id_tese)
    entrada = None if id_tese is None else _entrada(id_tese, decisoes)
    d = entrada.d if entrada else max((x for x in decisoes if x < trade.data_entrada), default=None)
    revisoes = tuple(
        Revisao(x, r)
        for x, registro in decisoes.items()
        if registro.decisao is not None and (d is None or x > d)
        for r in registro.decisao.revisao
        if r.id_posicao == trade.id_tese
    )
    return TradeDoTreino(trade, d, entrada, revisoes)


def _valor(valor: object) -> object:
    """Um valor do Parquet; o Decimal (escala 10) sem os zeros à direita e sem notação científica."""
    return decimal_sem_zeros(valor) if isinstance(valor, Decimal) else valor


def chave_do_trade(t: Trade) -> tuple[str, str]:
    """O que identifica um trade na Rodada: o id da Tese e o instrumento. O id sozinho não basta: o objeto entregue
    no exercício de uma estrutura vira um trade de ação com o id da Tese da estrutura (`backtest.exercicio`)."""
    return t.id_tese, t.instrumento


def ler_trades(arquivo: Path) -> tuple[Trade, ...]:
    """Os trades do `trades.parquet` (`TreinoIlegivel` fora do contrato de `backtest.trades.Trade` ou com dois trades
    da mesma `chave_do_trade`)."""
    try:
        linhas = pl.read_parquet(arquivo).to_dicts()
        campos: list[dict[str, Any]] = [{k: _valor(v) for k, v in linha.items()} for linha in linhas]
        trades = tuple(Trade(**c) for c in campos)
    except (OSError, pl.exceptions.PolarsError, TypeError) as erro:
        raise TreinoIlegivel(f"{arquivo}: trades fora do formato: {erro}") from erro
    repetidas = sorted(k for k, n in Counter(chave_do_trade(t) for t in trades).items() if n > 1)
    if repetidas:
        raise TreinoIlegivel(f"{arquivo}: trades repetidos (id da Tese, instrumento): {repetidas}")
    return trades


def _ler_decisao(pasta: Path, rodada: Path) -> DecisaoTreino:
    try:
        d = date.fromisoformat(pasta.name)
        referencia = ReferenciaSnapshot.model_validate_json(
            (pasta / ARQUIVO_REFERENCIA_SNAPSHOT).read_text(encoding="utf-8")
        )
        arquivo = pasta / ARQUIVO_DECISAO
        decisao = ler_decisao(arquivo.read_text(encoding="utf-8")) if arquivo.is_file() else None
    except (OSError, ValueError, ValidationError, DecisaoInvalida) as erro:
        raise TreinoIlegivel(f"{pasta}: Decisão fora do formato: {erro}") from erro
    if pasta.name != d.isoformat():
        raise TreinoIlegivel(f"{pasta}: o nome da pasta não é a Data de decisão em ISO (aaaa-mm-dd)")
    if referencia.d != d:
        raise TreinoIlegivel(f"{pasta}: snapshot.json é de {referencia.d}, não de {d}")
    return DecisaoTreino(d, pasta, decisao, referencia, rodada)


def exigir_treino(config: ConfigRodada) -> None:
    """`RodadaForaDoTreino` se a Rodada não é do Treino."""
    if config.split != "treino":
        raise RodadaForaDoTreino(
            f"a Rodada {config.id} é do Split {config.split}: o revisor só diagnostica o Treino "
            "(da Validação vê só métricas agregadas; do Teste, nada)"
        )


def ler_treino(diretorio: Path) -> TreinoGravado:
    """A Rodada de Treino concluída em `diretorio`, pela visão do revisor (ver o módulo)."""
    try:
        config = ler_config(diretorio)
        estado = ler_estado(diretorio)
    except (RodadaInexistente, RodadaDivergente) as erro:
        raise TreinoIlegivel(f"{diretorio}: {erro}") from erro
    exigir_treino(config)
    if estado.status != "concluida":
        raise RodadaRecusada(f"a Rodada {config.id} está {estado.status}: o revisor lê só Rodadas concluídas")
    revisor = diretorio / (estado.backtest or PASTA_BACKTEST) / DIR_REVISOR
    if not (revisor / ARQUIVO_TRADES).is_file():
        raise RodadaForaDoTreino(f"{revisor} não tem {ARQUIVO_TRADES}: não é a visão do Treino")
    try:
        metricas = Metricas.model_validate_json((revisor / ARQUIVO_METRICAS).read_text(encoding="utf-8"))
    except (OSError, ValidationError) as erro:
        raise TreinoIlegivel(f"{revisor / ARQUIVO_METRICAS} ilegível: {erro}") from erro
    if metricas.split != "treino":
        raise RodadaForaDoTreino(f"{revisor / ARQUIVO_METRICAS} é do Split {metricas.split}, não do Treino")
    pasta_decisoes = revisor / DIR_DECISOES
    pastas: Sequence[Path] = (
        sorted(p for p in pasta_decisoes.iterdir() if p.is_dir()) if pasta_decisoes.is_dir() else []
    )
    # Cada pasta tem o nome da sua Data em ISO (`_ler_decisao`): em ordem de nome, elas já estão em ordem de Data e
    # não há duas com a mesma Data.
    decisoes = {x.d: x for x in (_ler_decisao(p, diretorio) for p in pastas)}
    return TreinoGravado(
        diretorio=diretorio,
        config=config,
        revisor=revisor,
        metricas=metricas,
        trades=tuple(ligar(t, decisoes) for t in ler_trades(revisor / ARQUIVO_TRADES)),
        decisoes=decisoes,
        referencias=ler_referencias(diretorio),
    )
