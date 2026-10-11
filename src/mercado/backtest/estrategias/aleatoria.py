"""Estratégia aleatória (RF-29): Ordens válidas sorteadas de uma semente fixa; várias sementes = várias Rodadas.

Em cada pregão, com vaga (menos de `max_posicoes` posições na Conta), sorteia se abre uma posição (`abrir_pct`); se
abre, sorteia uma ação/ETF do Universo de `t` com negócio em `t` e fora da carteira, a convicção (1–5), o stop
(`stop_min_pct`–`stop_max_pct` abaixo do fechamento de `t`), o alvo (`alvo_min_pct`–`alvo_max_pct` acima) e o prazo
(`prazo_min_pregoes`–`prazo_max_pregoes`). As saídas vêm do stop, do alvo e do prazo (o motor). As Regras de risco do
analista dimensionam (RF-30). Sem habilidade nenhuma, a média das sementes deve ficar perto do benchmark menos os
custos (o detector de viés da sanidade).

O sorteio é `random.Random(semente)` (Mersenne Twister, estável entre versões do Python), consumido na mesma ordem a
cada pregão: a mesma semente sobre a mesma base gera as mesmas Ordens.
"""

from __future__ import annotations

import random
from decimal import Decimal

from mercado.backtest.conta import Conta
from mercado.backtest.estrategias.base import Estrategia, abaixo, acima, nova_ordem
from mercado.backtest.estrategias.config import CfgAleatoria
from mercado.backtest.ordens import CONVICCOES, Ordem
from mercado.backtest.painel import VisaoPregao

_CASAS_SORTEIO = Decimal("0.000001")


class Aleatoria(Estrategia):
    nome = "aleatoria"

    def __init__(self, cfg: CfgAleatoria, semente: int):
        self.cfg = cfg
        self.semente = semente
        self._sorteio = random.Random(semente)

    def decidir(self, visao: VisaoPregao, conta: Conta) -> list[Ordem]:
        t, cfg = visao.t, self.cfg
        if len(conta.posicoes) >= cfg.max_posicoes or self._fracao() >= cfg.abrir:
            return []
        candidatos = []
        for ticker in sorted(visao.universo() - set(conta.posicoes)):
            barra = visao.barra(ticker)
            if barra is not None:
                candidatos.append((ticker, barra.fechamento))
        if not candidatos:
            return []
        ticker, fechamento = self._sorteio.choice(candidatos)
        conviccao = self._sorteio.randint(CONVICCOES.start, CONVICCOES.stop - 1)
        stop = abaixo(fechamento, self._entre(cfg.stop_min, cfg.stop_max))
        alvo = acima(fechamento, self._entre(cfg.alvo_min, cfg.alvo_max))
        prazo = self._sorteio.randint(cfg.prazo_min_pregoes, cfg.prazo_max_pregoes)
        if stop <= 0:
            return []
        return [
            nova_ordem(
                t,
                id_tese=f"{self.nome}-{self.semente}-{t.isoformat()}",
                tese=f"Estratégia aleatória (semente {self.semente}): {ticker} sorteado, sem tese",
                acao="abrir",
                instrumento="acao",
                ativo=ticker,
                stop=stop,
                alvo=alvo,
                conviccao=conviccao,
                prazo_pregoes=prazo,
            )
        ]

    def _fracao(self) -> Decimal:
        """Um sorteio uniforme em [0, 1) como `Decimal` com 6 casas (exato e igual em toda plataforma)."""
        return Decimal(repr(self._sorteio.random())).quantize(_CASAS_SORTEIO)

    def _entre(self, minimo: Decimal, maximo: Decimal) -> Decimal:
        return minimo + (maximo - minimo) * self._fracao()
