"""100% CDI (RF-26): nenhuma Ordem; o caixa rende o CDI do dia (passo 5 do motor)."""

from __future__ import annotations

from mercado.backtest.conta import Conta
from mercado.backtest.estrategias.base import Estrategia
from mercado.backtest.ordens import Ordem
from mercado.backtest.painel import VisaoPregao


class Cdi(Estrategia):
    nome = "cdi"

    def decidir(self, visao: VisaoPregao, conta: Conta) -> list[Ordem]:
        return []
