"""Precificação de opções sobre ações/ETFs: vol implícita e gregas por estilo (techspec, "Decisões Principais").

- **Europeias** (e americanas sem provento em dinheiro até o vencimento, que valem como europeias): Black-Scholes
  sobre `S − VP(proventos)` (spot "escrowed"). A vol implícita vem do vollib (algoritmo "Let's be rational" do
  Jäckel, uma série por vez: o vollib não aceita vetores); preço e gregas são as fórmulas fechadas vetorizadas em
  numpy (`black_scholes`), conferidas contra o vollib nos testes.
- **Americanas com provento em dinheiro antes do vencimento**: QuantLib com dividendos discretos e exercício
  antecipado. O QuantLib 1.43 não aceita dividendos na árvore binomial (`BinomialVanillaEngine(process, steps)`, sem
  `DividendSchedule`); o motor que aceita é a diferença finita `FdBlackScholesVanillaEngine(process, dividendos,
  passos_tempo, passos_preco)`, usado aqui. A vol implícita é a raiz (Brent do QuantLib) do preço desse mesmo
  motor, para que preço -> vol -> preço feche.

Convenções (iguais nos dois modelos): tempo em anos de 252 dias úteis e taxa contínua na mesma base
(`mercado.regras.opcoes`); `theta` = variação do preço por dia útil; `vega` = variação por 1 ponto percentual de vol;
`delta` e `gama` em relação ao spot bruto (no escrowed, dV/dS = dV/d(S − VP)). Sem solução (preço abaixo do valor
intrínseco ou acima do máximo do modelo) = `None`, nunca um valor de outro dia.
"""

from __future__ import annotations

import math
from collections.abc import Sequence
from dataclasses import dataclass

import numpy as np
import QuantLib as ql
from numpy.typing import NDArray
from py_lets_be_rational.exceptions import VolatilityValueException
from scipy.special import ndtr
from vollib.black_scholes.implied_volatility import implied_volatility as _iv_vollib
from vollib.helpers.exceptions import PriceIsAboveMaximum, PriceIsBelowIntrinsic

from mercado.regras.opcoes import DIAS_UTEIS_ANO, TipoOpcao, anos_uteis

Vetor = NDArray[np.float64]

# Faixa de busca da vol implícita da americana (ao ano) e precisão da raiz.
VOL_MINIMA, VOL_MAXIMA = 1e-4, 5.0
PRECISAO_VOL = 1e-8
_PASSO_VEGA = 1e-3  # diferença central da vega da americana (o motor de diferença finita não a calcula)
_UM_PONTO = 0.01  # vega por 1 ponto percentual de vol

# Linha do tempo sintética do QuantLib: 1 dia corrido = 1 dia útil, ano = 252 dias (Business252 sem feriados).
_REFERENCIA = ql.Date(3, 1, 2000)
_CALENDARIO = ql.NullCalendar()
_CONTAGEM = ql.Business252(_CALENDARIO)


def _fixar_data_de_avaliacao() -> None:
    """O QuantLib avalia na data global `evaluationDate` (padrão: hoje); aqui ela é sempre a referência sintética."""
    if ql.Settings.instance().evaluationDate != _REFERENCIA:
        ql.Settings.instance().evaluationDate = _REFERENCIA


@dataclass(frozen=True)
class Provento:
    """Provento em dinheiro por ação com data-ex `du_ex` dias úteis depois de D (1 <= du_ex <= du da série)."""

    du_ex: int
    valor: float


@dataclass(frozen=True)
class Serie:
    """Insumos de uma série em D: tipo, fechamento bruto do objeto, strike, dias úteis até o vencimento, taxa
    contínua ao ano (base 252) e os proventos em dinheiro até o vencimento."""

    tipo: TipoOpcao
    spot: float
    strike: float
    du: int
    taxa: float
    proventos: tuple[Provento, ...] = ()

    def __post_init__(self) -> None:
        if self.spot <= 0 or self.strike <= 0 or self.du <= 0:
            raise ValueError(f"série sem precificação: spot {self.spot}, strike {self.strike}, du {self.du}")
        fora = [p for p in self.proventos if not 1 <= p.du_ex <= self.du or p.valor <= 0]
        if fora:
            raise ValueError(f"proventos fora de (D, vencimento] ou sem valor: {fora}")

    @property
    def t(self) -> float:
        return anos_uteis(self.du)

    @property
    def vp_proventos(self) -> float:
        """Valor presente dos proventos, descontados pela taxa até a data-ex."""
        return sum(p.valor * math.exp(-self.taxa * anos_uteis(p.du_ex)) for p in self.proventos)

    @property
    def spot_sem_proventos(self) -> float:
        return self.spot - self.vp_proventos


@dataclass(frozen=True)
class Gregas:
    iv: float
    delta: float
    gama: float
    theta: float
    vega: float


@dataclass(frozen=True)
class ResultadoBS:
    preco: Vetor
    delta: Vetor
    gama: Vetor
    theta: Vetor
    vega: Vetor


def black_scholes(
    call: NDArray[np.bool_], spot: Vetor, strike: Vetor, t: Vetor, taxa: Vetor, vol: Vetor
) -> ResultadoBS:
    """Preço e gregas de Black-Scholes, vetorizados (`spot` já sem o VP dos proventos; ver convenções do módulo)."""
    raiz_t = np.sqrt(t)
    d1 = (np.log(spot / strike) + (taxa + vol**2 / 2) * t) / (vol * raiz_t)
    d2 = d1 - vol * raiz_t
    desconto = strike * np.exp(-taxa * t)
    densidade = np.exp(-(d1**2) / 2) / math.sqrt(2 * math.pi)
    preco = np.where(call, spot * ndtr(d1) - desconto * ndtr(d2), desconto * ndtr(-d2) - spot * ndtr(-d1))
    delta = np.where(call, ndtr(d1), ndtr(d1) - 1)
    decaimento = -spot * densidade * vol / (2 * raiz_t)
    theta_ano = np.where(call, decaimento - taxa * desconto * ndtr(d2), decaimento + taxa * desconto * ndtr(-d2))
    return ResultadoBS(
        preco=preco,
        delta=delta,
        gama=densidade / (spot * vol * raiz_t),
        theta=theta_ano / DIAS_UTEIS_ANO,
        vega=spot * densidade * raiz_t * _UM_PONTO,
    )


def vol_implicita_europeia(preco: float, serie: Serie) -> float | None:
    """Vol implícita de Black-Scholes sobre `S − VP(proventos)` (vollib); None sem solução."""
    spot = serie.spot_sem_proventos
    if preco <= 0 or spot <= 0:
        return None
    try:
        vol = float(_iv_vollib(preco, spot, serie.strike, serie.t, serie.taxa, "c" if serie.tipo == "call" else "p"))
    except (PriceIsAboveMaximum, PriceIsBelowIntrinsic, VolatilityValueException):
        return None
    return vol if math.isfinite(vol) and vol > 0 else None


def gregas_europeias(precos: Sequence[float], series: Sequence[Serie]) -> list[Gregas | None]:
    """Vol implícita (série a série) e gregas (vetorizadas) de cada série; None onde não há vol implícita."""
    if len(precos) != len(series):
        raise ValueError("um preço por série")
    vols = [vol_implicita_europeia(p, s) for p, s in zip(precos, series, strict=True)]
    com_vol = [i for i, v in enumerate(vols) if v is not None]
    resultado: list[Gregas | None] = [None] * len(series)
    if not com_vol:
        return resultado
    sel = [series[i] for i in com_vol]
    bs = black_scholes(
        np.array([s.tipo == "call" for s in sel]),
        np.array([s.spot_sem_proventos for s in sel]),
        np.array([s.strike for s in sel]),
        np.array([s.t for s in sel]),
        np.array([s.taxa for s in sel]),
        np.array([vols[i] for i in com_vol]),
    )
    for k, i in enumerate(com_vol):
        vol = vols[i]
        assert vol is not None
        resultado[i] = Gregas(
            iv=vol,
            delta=float(bs.delta[k]),
            gama=float(bs.gama[k]),
            theta=float(bs.theta[k]),
            vega=float(bs.vega[k]),
        )
    return resultado


def preco_europeia(serie: Serie, vol: float) -> float:
    """Preço de Black-Scholes de uma série (sobre `S − VP(proventos)`)."""
    bs = black_scholes(
        np.array([serie.tipo == "call"]),
        np.array([serie.spot_sem_proventos]),
        np.array([serie.strike]),
        np.array([serie.t]),
        np.array([serie.taxa]),
        np.array([vol]),
    )
    return float(bs.preco[0])


class Americana:
    """Uma série americana com proventos em dinheiro discretos, no motor de diferença finita do QuantLib."""

    def __init__(self, serie: Serie, *, passos_tempo: int, passos_preco: int):
        if not serie.proventos:
            raise ValueError("americana sem provento até o vencimento vale como europeia (use o Black-Scholes)")
        self._serie = serie
        _fixar_data_de_avaliacao()
        self._vol = ql.SimpleQuote(0.3)
        self._spot = ql.SimpleQuote(serie.spot)
        processo = ql.BlackScholesMertonProcess(
            ql.QuoteHandle(self._spot),
            ql.YieldTermStructureHandle(ql.FlatForward(_REFERENCIA, 0.0, _CONTAGEM, ql.Continuous)),
            ql.YieldTermStructureHandle(ql.FlatForward(_REFERENCIA, serie.taxa, _CONTAGEM, ql.Continuous)),
            ql.BlackVolTermStructureHandle(
                ql.BlackConstantVol(_REFERENCIA, _CALENDARIO, ql.QuoteHandle(self._vol), _CONTAGEM)
            ),
        )
        tipo = ql.Option.Call if serie.tipo == "call" else ql.Option.Put
        self._opcao = ql.VanillaOption(
            ql.PlainVanillaPayoff(tipo, serie.strike), ql.AmericanExercise(_REFERENCIA, _REFERENCIA + serie.du)
        )
        dividendos = ql.DividendVector(
            [_REFERENCIA + p.du_ex for p in serie.proventos], [p.valor for p in serie.proventos]
        )
        self._opcao.setPricingEngine(ql.FdBlackScholesVanillaEngine(processo, dividendos, passos_tempo, passos_preco))

    def preco(self, vol: float) -> float:
        _fixar_data_de_avaliacao()
        self._vol.setValue(vol)
        return float(self._opcao.NPV())

    def vol_implicita(self, preco: float) -> float | None:
        """A vol em [VOL_MINIMA, VOL_MAXIMA] cujo preço é `preco`; None se ele está fora dessa faixa."""
        if preco <= 0 or not self.preco(VOL_MINIMA) <= preco <= self.preco(VOL_MAXIMA):
            return None
        try:
            vol = ql.Brent().solve(lambda v: self.preco(v) - preco, PRECISAO_VOL, 0.3, VOL_MINIMA, VOL_MAXIMA)
        except RuntimeError:
            return None
        return float(vol)

    def gregas(self, preco: float) -> Gregas | None:
        vol = self.vol_implicita(preco)
        if vol is None:
            return None
        vol_abaixo = max(vol - _PASSO_VEGA, VOL_MINIMA / 2)
        acima, abaixo = self.preco(vol + _PASSO_VEGA), self.preco(vol_abaixo)
        passo = vol + _PASSO_VEGA - vol_abaixo
        self._vol.setValue(vol)
        return Gregas(
            iv=vol,
            delta=float(self._opcao.delta()),
            gama=float(self._opcao.gamma()),
            theta=float(self._opcao.theta()) / DIAS_UTEIS_ANO,
            vega=(acima - abaixo) / passo * _UM_PONTO,
        )
