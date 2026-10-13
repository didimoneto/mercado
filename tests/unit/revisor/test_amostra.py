"""Escolha da amostra estratificada (`mercado.revisor.amostra.escolher`): determinística, sem repetição, e a degradação
com menos trades que a amostra pede. Trades repetidos são recusados antes, na leitura (`revisor.treino.ler_trades`;
teste de integração `test_trade_repetido_no_parquet_recusado`)."""

from __future__ import annotations

import random

import pytest
from fixtures.trades_sinteticos import ligado, trade

from mercado.revisor.amostra import escolher
from mercado.revisor.config import cfg_ciclo_padrao
from mercado.revisor.treino import TradeDoTreino

PADRAO = cfg_ciclo_padrao().amostra


def _trades(n: int) -> list[TradeDoTreino]:
    # resultado = i − 20 (de −20 a n − 21), ids 'T000'..; embaralhados para provar que a ordem de entrada não importa
    lista = [ligado(trade(f"2012-01-05-{i + 1}-T{i:03d}", str(i - 20), None)) for i in range(n)]
    random.Random(42).shuffle(lista)
    return lista


def _cfg(piores: int = 10, melhores: int = 10, aleatorios: int = 10, semente: int = 0):
    return cfg_ciclo_padrao().amostra.model_copy(
        update={"piores": piores, "melhores": melhores, "aleatorios": aleatorios, "semente": semente}
    )


def test_padrao_10_piores_10_melhores_10_aleatorios():
    escolhidos = escolher(_trades(100), PADRAO)
    assert [x.estrato for x in escolhidos] == ["pior"] * 10 + ["melhor"] * 10 + ["aleatorio"] * 10
    assert [int(x.ligado.trade.pnl_liquido) for x in escolhidos[:10]] == list(range(-20, -10))
    assert [int(x.ligado.trade.pnl_liquido) for x in escolhidos[10:20]] == list(range(79, 69, -1))
    aleatorios = escolhidos[20:]
    assert all(-10 <= x.ligado.trade.pnl_liquido <= 69 for x in aleatorios)
    assert [x.ligado.trade.id_tese for x in aleatorios] == sorted(x.ligado.trade.id_tese for x in aleatorios)
    assert len({x.ligado.trade.id_tese for x in escolhidos}) == 30


def test_deterministica_pela_semente_e_independente_da_ordem_de_entrada():
    trades = _trades(100)
    ids = [x.ligado.trade.id_tese for x in escolher(trades, PADRAO)]
    assert [x.ligado.trade.id_tese for x in escolher(list(reversed(trades)), PADRAO)] == ids
    outra = [x.ligado.trade.id_tese for x in escolher(trades, _cfg(semente=1))]
    assert outra[:20] == ids[:20] and outra[20:] != ids[20:]


def test_desempate_pelo_id_da_tese():
    iguais = [ligado(trade(f"2012-01-05-{i}-X{i}", "0", None)) for i in (3, 1, 2)]
    escolhidos = escolher(iguais, _cfg(piores=1, melhores=1, aleatorios=0))
    assert [(x.estrato, x.ligado.trade.id_tese) for x in escolhidos] == [
        ("pior", "2012-01-05-1-X1"),
        ("melhor", "2012-01-05-2-X2"),
    ]


@pytest.mark.parametrize(
    ("n", "estratos"),
    [
        (0, []),
        (5, ["pior"] * 5),
        (15, ["pior"] * 10 + ["melhor"] * 5),
        (25, ["pior"] * 10 + ["melhor"] * 10 + ["aleatorio"] * 5),
    ],
)
def test_com_menos_trades_cada_estrato_leva_o_que_houver(n: int, estratos: list[str]):
    escolhidos = escolher(_trades(n), PADRAO)
    assert [x.estrato for x in escolhidos] == estratos
    assert len({x.ligado.trade.id_tese for x in escolhidos}) == n


def test_mesmo_id_de_tese_em_instrumentos_diferentes():
    """O objeto entregue no exercício de uma estrutura é um trade de ação com o id da Tese da estrutura."""
    estrutura = ligado(trade("2012-01-05-1-PETR4", "-5", None, instrumento="call"))
    entregue = ligado(trade("2012-01-05-1-PETR4", "-5", None))
    escolhidos = escolher([estrutura, entregue], _cfg(piores=1, melhores=1, aleatorios=0))
    assert [(x.estrato, x.ligado.trade.instrumento) for x in escolhidos] == [("pior", "acao"), ("melhor", "call")]
