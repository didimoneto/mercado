"""Rodada do IR mensal no mercado de brinquedo (Tarefa 4.0): um mês com prejuízo comum, um com ETF tributado depois de
compensar o prejuízo e day trade com perda, e um com ações isentas e day trade com ganho compensado, contra os
valores calculados à mão em `fixtures/mercado_brinquedo/esperado.py` (contas no LEIAME, "IR mensal"), inclusive o
`ir.parquet` gravado e o patrimônio de todos os pregões com os débitos de IR."""

from __future__ import annotations

from datetime import date
from decimal import Decimal
from pathlib import Path

import polars as pl
import pytest
from fixtures import mercado_brinquedo as b
from fixtures.mercado_brinquedo import esperado as e

from mercado.backtest import ir
from mercado.backtest.config import cfg_backtest_padrao
from mercado.backtest.motor import Motor
from mercado.backtest.resultado import ResultadoRodada

P = b.PREGOES
D = Decimal
ZERO = D(0)


@pytest.fixture(scope="module")
def rodada() -> ResultadoRodada:
    return Motor.novo(b.painel(), cfg_backtest_padrao()).rodar(b.ordens_ir())


def _linha_esperada(
    mes: date,
    apuracao: date,
    *,
    vendas: Decimal = ZERO,
    isento: bool,
    ganho_isento: Decimal = ZERO,
    comum: tuple[Decimal, Decimal, Decimal, Decimal, Decimal, Decimal, Decimal] = (ZERO,) * 7,
    day_trade: tuple[Decimal, Decimal, Decimal, Decimal, Decimal, Decimal, Decimal] = (ZERO,) * 7,
    credito: tuple[Decimal, Decimal, Decimal] = (ZERO,) * 3,
    darf: Decimal = ZERO,
) -> dict[str, object]:
    """Uma linha de `ir.parquet`; por categoria: (resultado, prejuízo anterior, prejuízo usado, base, imposto,
    prejuízo acumulado, IRRF); crédito de IRRF: (anterior, abatido, final)."""
    linha: dict[str, object] = {
        "mes": mes,
        "data_apuracao": apuracao,
        "vendas_isencao": vendas,
        "limite_isencao": D("20000.00"),
        "isento": isento,
        "ganho_isento": ganho_isento,
    }
    for nome, valores, aliquota in (("comum", comum, e.ALIQUOTA_COMUM), ("day_trade", day_trade, e.ALIQUOTA_DAY_TRADE)):
        resultado, anterior, usado, base, imposto, acumulado, irrf = valores
        linha |= {
            f"resultado_{nome}": resultado,
            f"prejuizo_anterior_{nome}": anterior,
            f"prejuizo_usado_{nome}": usado,
            f"base_{nome}": base,
            f"aliquota_{nome}": aliquota,
            f"imposto_{nome}": imposto,
            f"prejuizo_acumulado_{nome}": acumulado,
            f"irrf_{nome}": irrf,
        }
    linha |= {
        "irrf_credito_anterior": credito[0],
        "irrf_abatido": credito[1],
        "irrf_credito_final": credito[2],
        "darf": darf,
        "vencimento_darf": date(mes.year, mes.month + 1, 1),
    }
    return linha


IR_ESPERADO = [
    _linha_esperada(
        date(2012, 1, 1),
        P[21],
        vendas=e.IR_JAN_VENDAS,
        isento=False,
        comum=(e.IR_JAN_RESULTADO, ZERO, ZERO, ZERO, ZERO, -e.IR_JAN_RESULTADO, e.IR_JAN_IRRF),
        credito=(ZERO, ZERO, e.IR_JAN_IRRF),
    ),
    _linha_esperada(
        date(2012, 2, 1),
        P[40],
        isento=True,  # nenhuma venda de ação no mês: nada a isentar
        comum=(
            e.IR_RESULTADOS["BOVA11"],
            -e.IR_JAN_RESULTADO,
            -e.IR_JAN_RESULTADO,
            e.IR_FEV_BASE,
            e.IR_FEV_IMPOSTO,
            ZERO,
            e.IR_FEV_IRRF,
        ),
        day_trade=(e.IR_RESULTADOS["PETR4_FEV"], ZERO, ZERO, ZERO, ZERO, -e.IR_RESULTADOS["PETR4_FEV"], ZERO),
        credito=(e.IR_JAN_IRRF, e.IR_JAN_IRRF + e.IR_FEV_IRRF, ZERO),
        darf=e.IR_FEV_DARF,
    ),
    _linha_esperada(
        date(2012, 3, 1),
        P[59],  # o último pregão da Rodada apura o mês dela (um DARF dele venceria em abril, fora dela)
        vendas=e.IR_MAR_VENDAS,
        isento=True,
        ganho_isento=e.IR_RESULTADOS["BBDC4"],
        day_trade=(
            e.IR_RESULTADOS["PETR4_MAR"],
            -e.IR_RESULTADOS["PETR4_FEV"],
            e.IR_RESULTADOS["PETR4_MAR"],
            ZERO,
            ZERO,
            e.IR_MAR_PREJUIZO_DT,
            e.IR_MAR_IRRF_DT,
        ),
        credito=(ZERO, ZERO, e.IR_MAR_IRRF_DT),
    ),
]


def test_nenhuma_ordem_recusada_nem_perdida(rodada: ResultadoRodada):
    assert not rodada.recusadas and not rodada.nao_executadas


def test_execucoes_e_resultados_calculados_a_mao(rodada: ResultadoRodada):
    feitas = [(P.index(x.data), x.ativo, x.lado, x.quantidade, x.preco, x.custo) for x in rodada.execucoes]
    assert feitas == e.IR_EXECUCOES
    vendas = {(x.ativo, P.index(x.data)): (x.resultado, x.day_trade) for x in rodada.execucoes if x.lado == "venda"}
    assert vendas == {
        ("VALE3", 6): (e.IR_RESULTADOS["VALE3"], False),
        ("OGXP3", 6): (e.IR_RESULTADOS["OGXP3"], False),
        ("PETR4", 26): (e.IR_RESULTADOS["PETR4_FEV"], True),
        ("BOVA11", 31): (e.IR_RESULTADOS["BOVA11"], False),
        ("PETR4", 46): (e.IR_RESULTADOS["PETR4_MAR"], True),
        ("BBDC4", 53): (e.IR_RESULTADOS["BBDC4"], False),
    }


def test_quantidades_vem_do_patrimonio_da_decisao():
    # Conferência das quantidades do esperado com o patrimônio calculado à mão (teto de 20% por ativo; risco de 1%).
    patrimonio = e.patrimonio_ir()
    assert int(patrimonio[25] * D("0.20") / b.fechamento("PETR4", 25)) == e.IR_PETR4_FEV  # 101.076,55 → 951
    assert int(patrimonio[42] * D("0.01") / (b.fechamento("BBDC4", 42) - D("16.00"))) == e.IR_BBDC4  # 101.680,48 → 924
    assert int(patrimonio[45] * D("0.20") / b.fechamento("PETR4", 45)) == e.IR_PETR4_MAR  # 101.839,96 → 915


def test_ir_parquet_bate_centavo_a_centavo(rodada: ResultadoRodada, tmp_path: Path):
    caminho = ir.gravar_ir(rodada.apuracoes_ir, tmp_path / "ir.parquet")
    assert pl.read_parquet(caminho).to_dicts() == IR_ESPERADO


def test_criterios_isencao_etf_e_day_trade(rodada: ResultadoRodada):
    jan, fev, mar = rodada.apuracoes_ir
    # Ações de R$ 16 mil com lucro em março: isentas. ETF com lucro em fevereiro: paga IR (depois do prejuízo).
    assert (mar.isento, mar.ganho_isento, mar.categorias["comum"].imposto) == (True, e.IR_RESULTADOS["BBDC4"], ZERO)
    assert (fev.vendas_isencao, fev.categorias["comum"].imposto) == (ZERO, e.IR_FEV_IMPOSTO)
    # O prejuízo de day trade de fevereiro não abate o ganho comum do mesmo mês; abate o day trade de março.
    assert fev.categorias["comum"].base == e.IR_FEV_BASE
    assert fev.categorias["day_trade"].prejuizo_acumulado == -e.IR_RESULTADOS["PETR4_FEV"]
    assert mar.categorias["day_trade"].prejuizo_usado == e.IR_RESULTADOS["PETR4_MAR"]
    # Vendas de ações de R$ 24,66 mil em janeiro: sem isenção, prejuízo comum transportado.
    assert (jan.isento, jan.categorias["comum"].prejuizo_acumulado) == (False, -e.IR_JAN_RESULTADO)


def test_irrf_na_apuracao_e_darf_no_ultimo_pregao_do_mes_seguinte(rodada: ResultadoRodada):
    pagamentos = [(P.index(p.data), p.tipo, p.pago, p.restante, p.em_atraso) for p in rodada.pagamentos_ir]
    assert pagamentos == [
        (21, "irrf", e.IR_JAN_IRRF, ZERO, False),
        (40, "irrf", e.IR_FEV_IRRF, ZERO, False),
        (59, "darf", e.IR_FEV_DARF, ZERO, False),
        (59, "irrf", e.IR_MAR_IRRF_DT, ZERO, False),
    ]
    tipos = [(P.index(ev.data), ev.tipo) for ev in rodada.eventos if ev.tipo.startswith("ir_")]
    assert tipos == [
        (21, "ir_apuracao"),
        (21, "ir_pagamento"),
        (40, "ir_apuracao"),
        (40, "ir_pagamento"),
        (59, "ir_apuracao"),
        (59, "ir_pagamento"),
        (59, "ir_pagamento"),
    ]
    conta = rodada.conta
    assert (conta.ir_pendente, conta.saldo_irrf) == ([], e.IR_MAR_IRRF_DT)
    assert conta.prejuizos == {"comum": ZERO, "day_trade": e.IR_MAR_PREJUIZO_DT}


def test_patrimonio_de_todos_os_pregoes_com_os_debitos_de_ir(rodada: ResultadoRodada):
    # O débito sai depois da marcação: o fechamento registrado e o caixa que rende o CDI do dia seguinte já estão
    # sem ele (`patrimonio_ir` aplica o CDI sobre o caixa do fechamento anterior, já debitado).
    assert [dia.patrimonio for dia in rodada.patrimonio] == e.patrimonio_ir()
    for dia in rodada.patrimonio:
        assert dia.caixa >= 0 and dia.patrimonio == dia.caixa + dia.valor_posicoes
