"""Regime de mercado e setor em cada Data de decisão, ponto-no-tempo (raio-X do Treino; techspec `revisor/raiox.py`).

Tudo sai de `BaseEm(D)` (ADR 0007: nada liberado depois do fechamento de D), aberta só com as tabelas que o regime
usa (`TABELAS`), uma vez por Data de decisão:

- **tendência do IBOV**: o fechamento mais recente até D acima da média dos últimos `janela_tendencia_pregoes`
  fechamentos (inclusive ele) → `alta`; senão `baixa`; com menos fechamentos que a janela, `indefinida`;
- **volatilidade do IBOV**: desvio-padrão amostral dos retornos logarítmicos dos últimos `janela_volatilidade_pregoes`
  pregões até D, × √252; abaixo de `volatilidade_baixa_pct` → `baixa`, acima de `volatilidade_alta_pct` → `alta`,
  entre os dois → `media`; sem pregões bastantes, `indefinida`;
- **ciclo da Selic**: o sentido da última mudança da meta (`macro`, série `selic_meta`) já divulgada em D, se ela foi
  nos últimos `janela_selic_dias` dias até D (`alta` ou `queda`); senão `estavel`; sem meta divulgada, `indefinido`;
- **setor**: o `setor` do FCA vigente em D (`empresas`) de cada ativo pedido (None sem FCA, como um ETF).

As faixas são fixas (`config/ciclo.yaml`, seção `raiox`): nunca tiradas da distribuição da própria Rodada, que
rotularia D com o que veio depois dele.
"""

from __future__ import annotations

import math
from collections.abc import Iterable, Mapping, Sequence
from datetime import date, timedelta
from decimal import Decimal
from typing import Literal

import polars as pl

from mercado.arquivos import decimal_sem_zeros
from mercado.config import Config
from mercado.pit.base_em import BaseEm
from mercado.revisor.config import CfgRaiox
from mercado.revisor.modelos import ModeloRevisor
from mercado.tabelas.registro import REGISTRO, Registro

TABELAS = ("indices", "macro", "empresas")
"""As tabelas que o regime e o setor leem (a `BaseEm` abre só estas)."""
INDICE = "IBOV"
SERIE_SELIC = "selic_meta"
PREGOES_POR_ANO = 252

Tendencia = Literal["alta", "baixa", "indefinida"]
Volatilidade = Literal["baixa", "media", "alta", "indefinida"]
CicloSelic = Literal["alta", "queda", "estavel", "indefinido"]


class Regime(ModeloRevisor):
    """O regime de mercado em D, com os números que o definem."""

    tendencia_ibov: Tendencia
    volatilidade_ibov: Volatilidade
    ciclo_selic: CicloSelic
    ibov: float | None
    """O fechamento mais recente do IBOV até D."""
    media_ibov: float | None
    volatilidade: float | None
    """Anualizada, em fração."""
    selic_meta: Decimal | None
    """A meta vigente em D (% a.a.)."""
    mudanca_selic: date | None
    """A data da última mudança da meta conhecida em D."""


class ContextoD(ModeloRevisor):
    """Regime e setores numa Data de decisão."""

    d: date
    regime: Regime
    setores: dict[str, str | None]


def registro_do_regime() -> Registro:
    """O subconjunto do registro que a `BaseEm` do regime abre."""
    return {nome: REGISTRO[nome] for nome in TABELAS}


def tendencia(fechamentos: Sequence[float], janela: int) -> tuple[Tendencia, float | None]:
    """A tendência pelos fechamentos em ordem de data (o último é o de D) e a média da janela."""
    if len(fechamentos) < janela:
        return "indefinida", None
    media = sum(fechamentos[-janela:]) / janela
    return ("alta" if fechamentos[-1] > media else "baixa"), media


def volatilidade(
    fechamentos: Sequence[float], janela: int, baixa: Decimal, alta: Decimal
) -> tuple[Volatilidade, float | None]:
    """A volatilidade anualizada dos retornos log dos últimos `janela` pregões e a faixa dela."""
    if len(fechamentos) < janela + 1:
        return "indefinida", None
    pontos = fechamentos[-(janela + 1) :]
    retornos = [math.log(b / a) for a, b in zip(pontos, pontos[1:], strict=False)]
    media = sum(retornos) / len(retornos)
    desvio = math.sqrt(sum((r - media) ** 2 for r in retornos) / (len(retornos) - 1))
    anual = desvio * math.sqrt(PREGOES_POR_ANO)
    if anual < float(baixa):
        return "baixa", anual
    if anual > float(alta):
        return "alta", anual
    return "media", anual


def ciclo_selic(
    metas: Sequence[tuple[date, Decimal]], d: date, janela_dias: int
) -> tuple[CicloSelic, Decimal | None, date | None]:
    """O ciclo pelas metas conhecidas em D (data de referência, % a.a.; em ordem de data): o sentido da última
    mudança, se ela foi nos `janela_dias` até D; a meta vigente; a data da última mudança."""
    if not metas:
        return "indefinido", None, None
    vigente = metas[-1][1]
    mudanca: tuple[date, int] | None = None
    for (_, antes), (quando, depois) in zip(metas, metas[1:], strict=False):
        if depois != antes:
            mudanca = (quando, 1 if depois > antes else -1)
    if mudanca is None:
        return "estavel", vigente, None
    quando, sentido = mudanca
    if quando < d - timedelta(days=janela_dias):
        return "estavel", vigente, quando
    return ("alta" if sentido > 0 else "queda"), vigente, quando


def contexto_em(base: BaseEm, ativos: Iterable[str], cfg: CfgRaiox) -> ContextoD:
    """O regime e os setores de `ativos` na Data da `base`."""
    d = base.d
    janela = max(cfg.janela_tendencia_pregoes, cfg.janela_volatilidade_pregoes + 1)
    ibov = base.sql(
        "SELECT data, valor FROM indices WHERE indice = ? AND data <= ? ORDER BY data DESC LIMIT ?",
        [INDICE, d, janela],
    )
    fechamentos = [float(v) for v in reversed(ibov["valor"].to_list())]
    rotulo_tendencia, media = tendencia(fechamentos, cfg.janela_tendencia_pregoes)
    rotulo_vol, vol = volatilidade(
        fechamentos, cfg.janela_volatilidade_pregoes, cfg.volatilidade_baixa, cfg.volatilidade_alta
    )
    selic = base.macro([SERIE_SELIC]).filter(pl.col("data_ref") <= d).sort("data_ref")
    metas = [(r["data_ref"], Decimal(r["valor"])) for r in selic.iter_rows(named=True)]
    rotulo_selic, meta, mudanca = ciclo_selic(metas, d, cfg.janela_selic_dias)
    lista = sorted(set(ativos))
    empresas = base.sql(
        "SELECT ticker, setor FROM empresas WHERE list_contains(?::VARCHAR[], ticker) ORDER BY ticker, cnpj", [lista]
    ).unique("ticker", keep="first", maintain_order=True)
    conhecidos = {str(r["ticker"]): r["setor"] for r in empresas.iter_rows(named=True)}
    return ContextoD(
        d=d,
        regime=Regime(
            tendencia_ibov=rotulo_tendencia,
            volatilidade_ibov=rotulo_vol,
            ciclo_selic=rotulo_selic,
            ibov=fechamentos[-1] if fechamentos else None,
            media_ibov=media,
            volatilidade=vol,
            selic_meta=None if meta is None else decimal_sem_zeros(meta),
            mudanca_selic=mudanca,
        ),
        setores={a: conhecidos.get(a) for a in lista},
    )


def contextos(
    ativos_por_data: Mapping[date, Iterable[str]], *, cfg_dados: Config, cfg: CfgRaiox
) -> dict[date, ContextoD]:
    """O contexto de cada Data (uma `BaseEm(D)` por Data, só com `TABELAS`), em ordem de Data."""
    saida: dict[date, ContextoD] = {}
    for d in sorted(ativos_por_data):
        with BaseEm(d, cfg=cfg_dados, registro=registro_do_regime()) as base:
            saida[d] = contexto_em(base, ativos_por_data[d], cfg)
    return saida
