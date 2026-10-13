"""Trades sintéticos (`backtest.trades.Trade`) para os testes do revisor: um trade fechado de ação com os campos
padrão e os dados trocados por nome; `ligado` o embrulha num `revisor.treino.TradeDoTreino`."""

from __future__ import annotations

from datetime import date
from decimal import Decimal
from typing import Any

from mercado.backtest.trades import Trade
from mercado.revisor.treino import Entrada, Revisao, TradeDoTreino

D = Decimal
ENTRADA, SAIDA = date(2012, 1, 6), date(2012, 1, 19)


def trade(id_tese: str, pnl: str, retorno: float | None, **campos: Any) -> Trade:
    base: dict[str, Any] = dict(
        id_tese=id_tese, tese="t", instrumento="acao", ativo=id_tese.split("-")[-1], pernas="", conviccao=3,
        stop=D("19"), alvo=D("21"), referencia_gatilho="objeto", data_entrada=ENTRADA, quantidade=100,
        preco_entrada=D("20"), data_saida=SAIDA, preco_saida=D("21"), motivo_saida="alvo", aberto=False,
        day_trade=False, pregoes=5, valor_entrada=D("2000"), pnl_bruto=D(pnl), custos=D("0"), proventos=D("0"),
        pnl_liquido=D(pnl), retorno=retorno, mfe=None, mae=None, alvo_antes_do_stop=None,
    )  # fmt: skip
    base.update(campos)
    return Trade(**base)


def ligado(
    t: Trade, d: date | None = None, entrada: Entrada | None = None, revisoes: tuple[Revisao, ...] = ()
) -> TradeDoTreino:
    """O trade ligado (por padrão, sem Decisão de entrada nem revisões)."""
    return TradeDoTreino(t, d, entrada, revisoes)
