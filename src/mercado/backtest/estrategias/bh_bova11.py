"""Buy & hold de BOVA11 (RF-26): compra o ETF no primeiro pregão e segura até o fim da Rodada.

Sem stop nem prazo (configuração de benchmark: teto por ativo 100%, sem stop obrigatório), o tamanho sai dos tetos e
do caixa. Enquanto a Conta não tem o ativo (a Ordem do pregão anterior não executou), a compra é repetida.
"""

from __future__ import annotations

from mercado.backtest.conta import Conta
from mercado.backtest.estrategias.base import Estrategia, nova_ordem
from mercado.backtest.estrategias.config import CfgBhBova11
from mercado.backtest.ordens import Ordem
from mercado.backtest.painel import VisaoPregao


class BuyHold(Estrategia):
    nome = "bh_bova11"

    def __init__(self, cfg: CfgBhBova11):
        self.ativo = cfg.ativo

    def decidir(self, visao: VisaoPregao, conta: Conta) -> list[Ordem]:
        if self.ativo in conta.posicoes:
            return []
        return [
            nova_ordem(
                visao.t,
                id_tese=f"{self.nome}-{self.ativo}",
                tese=f"Estratégia de referência: buy & hold de {self.ativo} (benchmark)",
                acao="abrir",
                instrumento="acao",
                ativo=self.ativo,
            )
        ]
