"""Marcação a mercado das opções no fechamento (PRD RF-13; techspec passo 8).

- Série com negócio no pregão: o fechamento dela.
- Série sem negócio: o preço teórico com a vol implícita do **último negócio** que tem uma (a `iv` de
  `opcoes_gregas`, calculada pelo PRD #1 com os insumos do dia daquele negócio), sobre os insumos de hoje: o
  fechamento do objeto (o último conhecido), o último CDI liberado (anualizado, `regras.opcoes.taxa_do_cdi`), os dias
  úteis até o vencimento e os proventos em dinheiro já anunciados com data-ex até o vencimento. O modelo é o mesmo do
  PRD #1 (`derivados.precificacao`, sem reimplementar): americana com provento até o vencimento → QuantLib com
  dividendos discretos (`Americana`); europeia, ou americana sem provento → Black-Scholes sobre S − VP(proventos)
  (`preco_europeia`). O preço vai ao centavo (meio para cima).
- No vencimento (ou depois dele, sem a série negociar): o valor intrínseco pelo fechamento do objeto.
- Sem vol implícita em nenhum negócio até hoje, sem CDI liberado ou sem calendário até o vencimento: o último
  negócio, nunca abaixo do valor intrínseco (`origem = "ultimo_negocio"`; o motor conta quantas marcações saíram
  assim).

A marcação nunca negocia nada: opção sem negócio só é negociada no vencimento (exercício ou pó).
"""

from __future__ import annotations

from dataclasses import dataclass
from decimal import ROUND_HALF_UP, Decimal
from typing import Literal

from mercado.backtest.config import CfgOpcoes
from mercado.backtest.painel import SerieOpcao, VisaoPregao
from mercado.derivados.precificacao import Americana, Provento, Serie, preco_europeia
from mercado.regras.calendario import CalendarioIndisponivel
from mercado.regras.custos import CENTAVO
from mercado.regras.opcoes import taxa_do_cdi, valor_intrinseco

OrigemMarcacao = Literal["negocio", "modelo", "intrinseco", "ultimo_negocio"]


@dataclass(frozen=True)
class Marcacao:
    """O preço de uma série no fechamento e de onde ele veio (com a vol implícita usada, no modelo)."""

    preco: Decimal
    origem: OrigemMarcacao
    iv: float | None = None


def marcar(serie: SerieOpcao, visao: VisaoPregao, cfg: CfgOpcoes) -> Marcacao:
    """O preço da série `serie` no fechamento de `visao.t` (ver o módulo)."""
    barra = visao.barra(serie.chave)
    if barra is not None and barra.negocios > 0:
        return Marcacao(barra.fechamento, "negocio")
    atual = visao.opcao(serie.chave) or serie  # o strike da linha mais recente (a B3 ajusta strikes)
    objeto = visao.ultima_barra(atual.objeto)
    if objeto is None:
        raise RuntimeError(f"{atual.objeto} sem nenhum preço até {visao.t}: sem marcação para {atual.ticker}")
    spot = objeto.fechamento
    intrinseco = valor_intrinseco(atual.tipo, atual.strike, spot)
    if atual.vencimento <= visao.t:
        return Marcacao(intrinseco, "intrinseco")
    ultima_iv = visao.iv_ultimo_negocio(atual.chave)
    cdi = visao.ultimo_cdi()
    try:
        du = visao.dias_uteis_ate(atual.vencimento)
    except CalendarioIndisponivel:  # vencimento num ano sem feriados cadastrados (`sem_calendario` no PRD #1)
        du = None
    if ultima_iv is None or cdi is None or du is None:
        ultima = visao.ultima_barra(atual.chave)
        negociado = Decimal(0) if ultima is None else ultima.fechamento
        return Marcacao(max(negociado, intrinseco), "ultimo_negocio")
    iv = ultima_iv[1]
    por_data: dict[int, Decimal] = {}
    for provento, valor in visao.proventos_ate_vencimento(atual.objeto, atual.vencimento):
        du_ex = visao.dias_uteis_ate(provento.data_ex)
        por_data[du_ex] = por_data.get(du_ex, Decimal(0)) + valor
    proventos = tuple(Provento(du_ex, float(valor)) for du_ex, valor in sorted(por_data.items()) if valor > 0)
    insumos = Serie(
        tipo=atual.tipo,
        spot=float(spot),
        strike=float(atual.strike),
        du=du,
        taxa=taxa_do_cdi(cdi[1]),
        proventos=proventos,
    )
    if atual.estilo == "americana" and proventos:
        teorico = Americana(insumos, passos_tempo=cfg.passos_tempo, passos_preco=cfg.passos_preco).preco(iv)
    else:
        teorico = preco_europeia(insumos, iv)
    preco = max(Decimal(repr(teorico)).quantize(CENTAVO, rounding=ROUND_HALF_UP), Decimal(0))
    return Marcacao(preco, "modelo", iv)
