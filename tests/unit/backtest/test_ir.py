"""IR mensal (`backtest.ir`): custo médio, day trade (FIFO intradiário), isenção, alíquotas, IRRF, compensação de
prejuízos por categoria, DARF no mês seguinte, ganchos de opções e o registro mensal (`ir.parquet`).

Casos calculados à mão a partir da Lei 11.033/2004 e da IN RFB 1.585/2015 (regras de `config/regras/tributacao.yaml`:
15% comum, 20% day trade, isenção de ações à vista com vendas ≤ R$ 20.000,00 no mês, IRRF de 0,005% sobre as vendas
comuns e de 1% sobre o resultado positivo do day trade, dispensa do IRRF até R$ 1,00 no mês, prejuízo transportado
por categoria). Cada teste traz a conta; os valores são comparados centavo a centavo.
"""

from __future__ import annotations

from dataclasses import replace
from datetime import date
from decimal import Decimal
from pathlib import Path

import polars as pl
import pytest

from mercado.backtest import ir
from mercado.backtest.conta import Conta, DebitoIR, Fracionamento, financeiro
from mercado.backtest.eventos import AjusteCorporativo
from mercado.backtest.execucao import Execucao, Lado, MotivoSaida
from mercado.backtest.ordens import Gatilhos

D = Decimal
JAN, FEV, MAR = date(2025, 1, 31), date(2025, 2, 28), date(2025, 3, 31)
"""Últimos pregões de jan, fev e mar/2025 (as apurações)."""
DIA = date(2025, 1, 15)
SEM_PREJUIZO = {"comum": D(0), "day_trade": D(0)}


def _exec(
    lado: Lado,
    quantidade: int,
    preco: str,
    custo: str = "0",
    *,
    ativo: str = "ABCD3",
    classe: str = "acao",
    resultado: str | Decimal | None = None,
    motivo: MotivoSaida | None = "fechamento",
    t: date = DIA,
) -> Execucao:
    return Execucao(
        data=t,
        ativo=ativo,
        id_tese="tese",
        lado=lado,
        quantidade_pedida=quantidade,
        quantidade=quantidade,
        preco=D(preco),
        abertura=D(preco),
        slippage_bps=D(0),
        financeiro=financeiro(quantidade, D(preco)),
        custo=D(custo),
        tipo_custo="leilao",
        classe=classe,
        resultado=None if resultado is None else D(resultado),
        motivo_saida=motivo if lado == "venda" else None,
    )


def _venda(financeiro_: str, resultado: str, *, classe: str = "acao", t: date = DIA, **kw: object) -> Execucao:
    """Venda de 100 unidades com o financeiro e o resultado dados (o custo médio já foi aplicado pela Conta)."""
    return _exec("venda", 100, str(D(financeiro_) / 100), classe=classe, resultado=resultado, t=t, **kw)


def _apurar(
    t: date,
    *execucoes: Execucao,
    prejuizos: dict[str, Decimal] | None = None,
    credito: str = "0",
) -> ir.ApuracaoMensal:
    por_dia: dict[date, list[Execucao]] = {}
    for x in execucoes:
        por_dia.setdefault(x.data, []).append(x)
    pregoes = [ir.classificar_pregao(d, xs) for d, xs in sorted(por_dia.items())]
    return ir.apurar_mes(t, pregoes, prejuizos=prejuizos or SEM_PREJUIZO, credito_irrf=D(credito))


# --- 4.2 custo médio e day trade --------------------------------------------------------------------------------------


def test_custo_medio_ponderado_com_custos_vem_da_conta():
    # Compra 100 a 10,00 (custo 0,35) e 200 a 13,00 (custo 0,90): custo total 1.000,35 + 2.600,90 = 3.601,25;
    # custo médio 3.601,25 / 300 = 12,004166...  Venda de 150 a 14,00 com custo 0,73 noutro pregão:
    # 2.100,00 − 0,73 − 150 × 12,004166... = 2.099,27 − 1.800,625 = 298,645 (operação comum).
    conta = Conta.nova(D(100_000))
    kw = {"classe": "acao", "id_tese": "t", "aberta_em": date(2025, 1, 2), "conviccao": 3, "gatilhos": Gatilhos()}
    conta.comprar("ABCD3", 100, D("10.00"), D("0.35"), **kw)
    conta.comprar("ABCD3", 200, D("13.00"), D("0.90"), **kw)
    venda = conta.vender("ABCD3", 150, D("14.00"), D("0.73"))
    assert venda.resultado == D("298.645")
    (op,) = ir.classificar_pregao(DIA, [_exec("venda", 150, "14.00", "0.73", resultado=venda.resultado)]).operacoes
    assert (op.categoria, op.quantidade, op.venda, op.resultado) == ("comum", 150, D("2100.00"), D("298.645"))


def test_day_trade_compra_e_venda_no_mesmo_pregao():
    # 900 ações compradas a 20,00 no leilão (custo 0,0345% = 6,21) e vendidas a 21,00 no mesmo pregão (taxa day
    # trade 0,025% = 4,725 → 4,73): 18.900,00 − 4,73 − (18.000,00 + 6,21) = 889,06 de day trade.
    pregao = ir.classificar_pregao(
        DIA, [_exec("compra", 900, "20.00", "6.21"), _exec("venda", 900, "21.00", "4.73", resultado="889.06")]
    )
    (op,) = pregao.operacoes
    assert (op.categoria, op.quantidade, op.resultado) == ("day_trade", 900, D("889.06"))
    # IRRF de 1% sobre o resultado positivo do day trade: 8,8906 → 8,89; nada de 0,005% (não é venda comum).
    assert (pregao.irrf["comum"], pregao.irrf["day_trade"]) == (D(0), D("8.89"))


def test_day_trade_de_acao_nao_tem_isencao_mesmo_com_vendas_abaixo_de_20_mil():
    # O mesmo day trade: vendas de 18.900 (< 20 mil), mas day trade não é isento: IR 20% de 889,06 = 177,812 →
    # 177,81; IRRF 8,89 (> R$ 1) abatido → DARF 168,92.
    ap = _apurar(
        JAN,
        _exec("compra", 900, "20.00", "6.21", t=JAN),
        _exec("venda", 900, "21.00", "4.73", resultado="889.06", t=JAN),
    )
    dt = ap.categorias["day_trade"]
    assert (dt.resultado, dt.base, dt.imposto, dt.irrf) == (D("889.06"), D("889.06"), D("177.81"), D("8.89"))
    assert (ap.vendas_isencao, ap.isento, ap.ganho_isento) == (D(0), True, D(0))
    assert (ap.irrf_abatido, ap.darf) == (D("8.89"), D("168.92"))


def test_fifo_intradiario_pareia_venda_antes_da_compra_e_quantidades_parciais():
    # Venda de 300 (posição antiga, resultado 300,00 sobre o custo médio) e recompra de 100 a 12,00 no mesmo pregão:
    # 100 vendidas pareiam com a compra (day trade): 100 × (14,00 − 12,00) = 200,00 (sem custos aqui); as outras
    # 200 são comuns com 200/300 do resultado: 200,00.
    pregao = ir.classificar_pregao(
        DIA, [_exec("venda", 300, "14.00", resultado="300.00"), _exec("compra", 100, "12.00")]
    )
    ops = {op.categoria: op for op in pregao.operacoes}
    assert (ops["day_trade"].quantidade, ops["day_trade"].resultado, ops["day_trade"].venda) == (100, D(200), D(1400))
    assert (ops["comum"].quantidade, ops["comum"].resultado, ops["comum"].venda) == (200, D(200), D(2800))


def test_saida_parcial_no_pregao_da_entrada_e_o_resto_no_seguinte():
    # Compra de 300 a 10,00 no leilão; o stop vende 100 a 9,50 no mesmo pregão (participação) e 200 a 9,40 no
    # seguinte: day trade de 100 × (9,50 − 10,00) = −50,00 no 1º pregão; comum de −120,00 no 2º.
    dia2 = date(2025, 1, 16)
    p1 = ir.classificar_pregao(DIA, [_exec("compra", 300, "10.00"), _exec("venda", 100, "9.50", resultado="-50.00")])
    p2 = ir.classificar_pregao(dia2, [_exec("venda", 200, "9.40", resultado="-120.00", t=dia2)])
    assert [(o.categoria, o.resultado) for o in p1.operacoes] == [("day_trade", D("-50.00"))]
    assert [(o.categoria, o.resultado) for o in p2.operacoes] == [("comum", D("-120.00"))]
    # Resultado negativo de day trade não tem IRRF; a venda comum de 1.880,00 tem 0,005% = 0,094 → 0,09.
    assert (p1.irrf["day_trade"], p2.irrf["comum"]) == (D(0), D("0.09"))


def test_ativos_diferentes_nao_pareiam():
    pregao = ir.classificar_pregao(
        DIA, [_exec("compra", 100, "10.00", ativo="WXYZ3"), _exec("venda", 100, "11.00", resultado="100")]
    )
    assert [o.categoria for o in pregao.operacoes] == ["comum"]


def test_execucao_de_outro_pregao_e_recusada():
    with pytest.raises(ValueError, match="classificada no pregão"):
        ir.classificar_pregao(DIA, [_exec("venda", 100, "10", resultado="0", t=JAN)])


# --- 4.3 isenção, alíquotas e IRRF ------------------------------------------------------------------------------------


def test_venda_de_acao_de_10_mil_com_lucro_e_isenta():
    # Ação: vendas de 10.000,00 no mês (≤ 20 mil) com ganho de 1.000,00 → isento. IRRF 0,005% = 0,50 ≤ R$ 1:
    # dispensado.
    ap = _apurar(JAN, _venda("10000.00", "1000.00", t=JAN))
    assert (ap.vendas_isencao, ap.isento, ap.ganho_isento) == (D("10000.00"), True, D("1000.00"))
    assert (ap.categorias["comum"].base, ap.imposto, ap.irrf, ap.darf) == (D(0), D(0), D(0), D(0))


def test_venda_de_etf_de_10_mil_com_lucro_paga_ir():
    # ETF não tem isenção: base 1.000,00 × 15% = 150,00; IRRF 0,50 dispensado (≤ R$ 1) → DARF 150,00.
    ap = _apurar(JAN, _venda("10000.00", "1000.00", classe="etf", t=JAN))
    comum = ap.categorias["comum"]
    assert (ap.vendas_isencao, ap.ganho_isento) == (D(0), D(0))
    assert (comum.resultado, comum.base, comum.aliquota, comum.imposto, comum.irrf) == (
        D("1000.00"),
        D("1000.00"),
        D("0.15"),
        D("150.00"),
        D(0),
    )
    assert ap.darf == D("150.00")


def test_vendas_de_acoes_acima_de_20_mil_pagam_ir_com_irrf_abatido():
    # Ações: 25.000,00 de vendas (> 20 mil), ganho 2.000,00 → 300,00; IRRF 25.000 × 0,005% = 1,25 (> R$ 1):
    # DARF 298,75.
    ap = _apurar(JAN, _venda("15000.00", "1500.00", t=JAN), _venda("10000.00", "500.00", ativo="WXYZ3", t=JAN))
    assert (ap.vendas_isencao, ap.isento, ap.ganho_isento) == (D("25000.00"), False, D(0))
    assert (ap.categorias["comum"].imposto, ap.irrf, ap.irrf_abatido, ap.darf) == (
        D("300.00"),
        D("1.25"),
        D("1.25"),
        D("298.75"),
    )


def test_limite_da_isencao_e_inclusivo():
    ap = _apurar(JAN, _venda("20000.00", "800.00", t=JAN))
    assert (ap.vendas_isencao, ap.isento, ap.darf) == (D("20000.00"), True, D(0))
    ap = _apurar(JAN, _venda("20000.01", "800.00", t=JAN))
    assert (ap.isento, ap.categorias["comum"].imposto) == (False, D("120.00"))


def test_etf_e_opcoes_nao_contam_no_limite_e_pagam_mesmo_com_acoes_isentas():
    # Ações: 12.000 com ganho 600 (isento: só ações contam no limite); ETF 15.000 com ganho 400 e opção 3.000 com
    # ganho 200 pagam: (400 + 200) × 15% = 90,00. IRRF: (12.000 + 15.000 + 3.000) × 0,005% = 1,50 → retido e abatido.
    ap = _apurar(
        JAN,
        _venda("12000.00", "600.00", t=JAN),
        _venda("15000.00", "400.00", classe="etf", ativo="BOVA11", t=JAN),
        _venda("3000.00", "200.00", classe="opcao", ativo="ABCDA10", t=JAN),
    )
    assert (ap.vendas_isencao, ap.isento, ap.ganho_isento) == (D("12000.00"), True, D("600.00"))
    assert (ap.categorias["comum"].resultado, ap.categorias["comum"].imposto) == (D("600.00"), D("90.00"))
    assert (ap.irrf, ap.darf) == (D("1.50"), D("88.50"))


def test_venda_por_exercicio_fica_fora_da_isencao_e_do_irrf():
    # Ações vendidas no exercício de uma call lançada: 10.000 com ganho 500 → tributado (75,00), sem IRRF.
    pregao = ir.classificar_pregao(JAN, [_venda("10000.00", "500.00", motivo="exercicio", t=JAN)])
    assert pregao.irrf["comum"] == 0
    ap = ir.apurar_mes(JAN, [pregao], prejuizos=SEM_PREJUIZO, credito_irrf=D(0))
    assert (ap.vendas_isencao, ap.ganho_isento, ap.categorias["comum"].imposto) == (D(0), D(0), D("75.00"))


def test_irrf_das_opcoes_sobre_a_soma_positiva_dos_premios_do_pregao():
    # Vende 5.000,00 de prêmio numa série e compra 2.000,00 noutra: soma algébrica 3.000,00 × 0,005% = 0,15.
    vendas = _exec("venda", 1000, "5.00", ativo="ABCDA10", classe="opcao", resultado="300")
    compras = _exec("compra", 1000, "2.00", ativo="ABCDX10", classe="opcao")
    assert ir.classificar_pregao(DIA, [vendas, compras]).irrf["comum"] == D("0.15")
    # Comprou mais do que vendeu: soma negativa, sem IRRF.
    mais_compras = _exec("compra", 3000, "2.00", ativo="ABCDX10", classe="opcao")
    assert ir.classificar_pregao(DIA, [vendas, mais_compras]).irrf["comum"] == 0


@pytest.mark.parametrize("venda_antes", [False, True])
def test_irrf_das_opcoes_desconta_so_a_parte_comum_das_compras(venda_antes: bool):
    # ABCDA10: vende 5.000,00 de prêmio. ABCDX10: compra 1.000 a 1,00 e vende 400 a 1,50 no mesmo pregão (em qualquer
    # ordem): 400 pareadas em day trade (ganho 600,00 − 400,00 = 200,00 → IRRF day trade 1% = 2,00); só as 600
    # compradas sem par (600,00) saem da soma dos prêmios: 5.000,00 − 600,00 = 4.400,00 × 0,005% = 0,22.
    outra = _exec("venda", 1000, "5.00", ativo="ABCDA10", classe="opcao", resultado="300")
    compra = _exec("compra", 1000, "1.00", ativo="ABCDX10", classe="opcao")
    venda = _exec("venda", 400, "1.50", ativo="ABCDX10", classe="opcao", resultado="200")
    serie = [venda, compra] if venda_antes else [compra, venda]
    pregao = ir.classificar_pregao(DIA, [outra, *serie])
    assert (pregao.irrf["comum"], pregao.irrf["day_trade"]) == (D("0.22"), D("2.00"))


def test_irrf_do_mes_ate_um_real_e_dispensado_por_categoria():
    # Dois pregões com 0,50 de IRRF comum cada: 1,00 no mês → dispensado; três: 1,50 → retido.
    dias = [date(2025, 1, d) for d in (13, 14, 15)]
    dois = _apurar(JAN, *(_venda("10000.00", "0", classe="etf", t=d) for d in dias[:2]))
    tres = _apurar(JAN, *(_venda("10000.00", "0", classe="etf", t=d) for d in dias))
    assert (dois.categorias["comum"].irrf, tres.categorias["comum"].irrf) == (D(0), D("1.50"))


def test_opcao_que_vira_po_e_perda_do_titular():
    # Call comprada por 0,80 × 1.000 + 1,07 de custo vira pó: venda a zero, resultado −801,07 (comum, sem IRRF).
    po = _exec("venda", 1000, "0", ativo="ABCDA10", classe="opcao", resultado="-801.07", motivo="po")
    pregao = ir.classificar_pregao(DIA, [po])
    assert [(o.categoria, o.resultado) for o in pregao.operacoes] == [("comum", D("-801.07"))]
    assert pregao.irrf["comum"] == 0


@pytest.mark.parametrize(
    ("caso", "lado", "valor", "premio", "esperado"),
    [
        ("titular de call compra a strike + prêmio pago", "compra", "2100.00", "80.00", "2180.00"),
        ("lançador de call vende a strike + prêmio recebido", "venda", "2100.00", "-80.00", "2180.00"),
        ("titular de put vende a strike − prêmio pago", "venda", "1900.00", "60.00", "1840.00"),
        ("lançador de put compra a strike − prêmio recebido", "compra", "1900.00", "-60.00", "1840.00"),
    ],
)
def test_premio_incorporado_ao_custo_ou_ao_preco_no_exercicio(caso, lado, valor, premio, esperado):
    assert ir.valor_com_premio(lado, D(valor), D(premio)) == D(esperado), caso


def test_fracao_de_evento_e_alienacao_comum_a_vista():
    frac = Fracionamento("ABCD3", D("0.5"), 5, 2, D("0.5"), D("10.00"), D("2.50"))
    ajuste = AjusteCorporativo(DIA, DIA, ("grupamento",), Gatilhos(), Gatilhos(), frac, "etf")
    op = ir.operacao_da_fracao(ajuste)
    assert op is not None
    assert (op.categoria, op.classe, op.quantidade, op.venda, op.resultado) == (
        "comum",
        "etf",
        D("0.5"),
        D("10.00"),
        D("2.50"),
    )
    sem = AjusteCorporativo(
        DIA,
        DIA,
        ("desdobramento",),
        Gatilhos(),
        Gatilhos(),
        Fracionamento("ABCD3", D(2), 5, 10, D(0), D(0), D(0)),
        "acao",
    )
    assert ir.operacao_da_fracao(sem) is None


# --- 4.4 compensação de prejuízos por categoria ----------------------------------------------------------------------


def test_prejuizo_comum_compensa_ganho_comum_nos_meses_seguintes_e_irrf_vira_credito():
    # Jan: ações 30.000 com perda de 1.000 → prejuízo comum 1.000; IRRF 1,50 retido sem IR a abater → crédito 1,50.
    jan = _apurar(JAN, _venda("30000.00", "-1000.00", t=JAN))
    assert (jan.categorias["comum"].prejuizo_acumulado, jan.irrf, jan.irrf_credito_final, jan.darf) == (
        D("1000.00"),
        D("1.50"),
        D("1.50"),
        D(0),
    )
    # Fev: ETF 12.000 com ganho 1.500: usa os 1.000 → base 500 → 75,00; IRRF 0,60 dispensado; crédito 1,50 → 73,50.
    fev = _apurar(
        FEV, _venda("12000.00", "1500.00", classe="etf", t=FEV), prejuizos=dict(jan_prejuizos(jan)), credito="1.50"
    )
    comum = fev.categorias["comum"]
    assert (comum.prejuizo_anterior, comum.prejuizo_usado, comum.base, comum.imposto, comum.prejuizo_acumulado) == (
        D("1000.00"),
        D("1000.00"),
        D("500.00"),
        D("75.00"),
        D(0),
    )
    assert (fev.irrf_credito_anterior, fev.irrf_abatido, fev.irrf_credito_final, fev.darf) == (
        D("1.50"),
        D("1.50"),
        D(0),
        D("73.50"),
    )


def jan_prejuizos(ap: ir.ApuracaoMensal) -> dict[str, Decimal]:
    return {c.categoria: c.prejuizo_acumulado for c in ap.categorias.values()}


def test_prejuizo_de_day_trade_nao_compensa_lucro_comum():
    # Mesmo mês: day trade com perda de 500,00 e ETF com ganho comum de 800,00 → comum paga 120,00 e o prejuízo de
    # day trade (500,00) fica para o day trade dos meses seguintes.
    ap = _apurar(
        JAN,
        _exec("compra", 100, "20.00", t=JAN),
        _exec("venda", 100, "15.00", resultado="-500.00", t=JAN),
        _venda("9000.00", "800.00", classe="etf", ativo="BOVA11", t=JAN),
    )
    comum, dt = ap.categorias["comum"], ap.categorias["day_trade"]
    assert (comum.base, comum.imposto, comum.prejuizo_usado) == (D("800.00"), D("120.00"), D(0))
    assert (dt.resultado, dt.prejuizo_acumulado, dt.imposto) == (D("-500.00"), D("500.00"), D(0))
    # Fev: day trade com ganho de 300,00 usa 300 do prejuízo de day trade; o prejuízo comum (zero) não muda.
    fev = _apurar(
        FEV,
        _exec("compra", 100, "20.00", t=FEV),
        _exec("venda", 100, "23.00", resultado="300.00", t=FEV),
        prejuizos=jan_prejuizos(ap),
    )
    dt = fev.categorias["day_trade"]
    assert (dt.prejuizo_usado, dt.base, dt.prejuizo_acumulado, fev.darf) == (D("300.00"), D(0), D("200.00"), D(0))


def test_prejuizo_comum_nao_compensa_ganho_de_day_trade():
    ap = _apurar(
        FEV,
        _exec("compra", 100, "20.00", t=FEV),
        _exec("venda", 100, "25.00", resultado="500.00", t=FEV),
        prejuizos={"comum": D("1000.00"), "day_trade": D(0)},
    )
    dt = ap.categorias["day_trade"]
    # 500 × 20% = 100,00; IRRF 1% = 5,00 abatido → DARF 95,00.
    assert (dt.base, dt.imposto, ap.categorias["comum"].prejuizo_acumulado, ap.darf) == (
        D("500.00"),
        D("100.00"),
        D("1000.00"),
        D("95.00"),
    )


def test_perda_com_acoes_em_mes_isento_vira_prejuizo_compensavel():
    # Vendas de ações de 15.000 (≤ 20 mil) com perda de 400: a isenção é do ganho; a perda é transportada.
    ap = _apurar(JAN, _venda("15000.00", "-400.00", t=JAN))
    assert (ap.isento, ap.ganho_isento, ap.categorias["comum"].prejuizo_acumulado) == (True, D(0), D("400.00"))


def test_mes_isento_com_perda_em_acoes_abate_ganho_de_etf_no_mesmo_mes():
    # Ações (isento): 8.000 com perda 300; ETF ganho 1.000 → comum = 1.000 − 300 = 700 → 105,00.
    ap = _apurar(
        JAN, _venda("8000.00", "-300.00", t=JAN), _venda("9000.00", "1000.00", classe="etf", ativo="BOVA11", t=JAN)
    )
    assert (ap.ganho_isento, ap.categorias["comum"].resultado, ap.categorias["comum"].imposto) == (
        D(0),
        D("700.00"),
        D("105.00"),
    )


def test_apuracao_recusa_pregao_de_outro_mes():
    pregao = ir.classificar_pregao(FEV, [_venda("100", "1", t=FEV)])
    with pytest.raises(ValueError, match="fora do mês"):
        ir.apurar_mes(JAN, [pregao], prejuizos=SEM_PREJUIZO, credito_irrf=D(0))


def test_mes_sem_operacoes():
    ap = ir.apurar_mes(JAN, [], prejuizos={"comum": D(7), "day_trade": D(3)}, credito_irrf=D("0.40"))
    assert (ap.imposto, ap.darf, ap.irrf_credito_final, ap.isento) == (D(0), D(0), D("0.40"), True)
    assert [c.prejuizo_acumulado for c in ap.categorias.values()] == [D(7), D(3)]


# --- 4.5 DARF no mês seguinte ----------------------------------------------------------------------------------------


def _conta_com_apuracao(caixa: str = "1000.00") -> Conta:
    conta = Conta.nova(D(caixa))
    ap = _apurar(JAN, _venda("25000.00", "2000.00", t=JAN))  # IR 300,00, IRRF 1,25, DARF 298,75
    ir.registrar_apuracao(conta, ap)
    return conta


def test_registrar_apuracao_leva_prejuizos_credito_e_debitos_para_a_conta():
    conta = _conta_com_apuracao()
    assert conta.ir_pendente == [
        DebitoIR(date(2025, 1, 1), "irrf", D("1.25"), date(2025, 1, 1)),
        DebitoIR(date(2025, 1, 1), "darf", D("298.75"), date(2025, 2, 1)),
    ]
    assert (conta.ir_a_pagar, conta.saldo_irrf, conta.prejuizos) == (D("300.00"), D(0), SEM_PREJUIZO)


def test_irrf_sai_na_apuracao_e_darf_no_ultimo_pregao_do_mes_seguinte():
    conta = _conta_com_apuracao()
    (irrf,) = ir.pagar_ir(conta, JAN, ultimo_pregao_do_mes=True)
    assert (irrf.tipo, irrf.pago, irrf.restante, conta.caixa) == ("irrf", D("1.25"), D(0), D("998.75"))
    assert ir.pagar_ir(conta, date(2025, 2, 27), ultimo_pregao_do_mes=False) == []
    (darf,) = ir.pagar_ir(conta, FEV, ultimo_pregao_do_mes=True)
    assert (darf.tipo, darf.mes_apuracao, darf.pago, darf.em_atraso) == ("darf", date(2025, 1, 1), D("298.75"), False)
    assert (conta.caixa, conta.ir_pendente) == (D("700.00"), [])


def test_darf_sem_caixa_paga_o_que_der_e_o_resto_fica_em_atraso():
    conta = _conta_com_apuracao(caixa="101.25")
    ir.pagar_ir(conta, JAN, ultimo_pregao_do_mes=True)  # IRRF 1,25 → caixa 100,00
    (parcial,) = ir.pagar_ir(conta, FEV, ultimo_pregao_do_mes=True)
    assert (parcial.pago, parcial.restante, conta.caixa, conta.ir_a_pagar) == (D(100), D("198.75"), D(0), D("198.75"))
    # Sem caixa no pregão seguinte: nada; com caixa que não cobre o que falta, também nada (sem pagamentos picados);
    # quando o caixa cobre, paga o atrasado inteiro em qualquer pregão.
    assert ir.pagar_ir(conta, date(2025, 3, 3), ultimo_pregao_do_mes=False) == []
    conta.creditar(D(100))
    assert ir.pagar_ir(conta, date(2025, 3, 3), ultimo_pregao_do_mes=True) == []
    assert conta.caixa == D(100)
    conta.creditar(D(400))
    (atrasado,) = ir.pagar_ir(conta, date(2025, 3, 4), ultimo_pregao_do_mes=False)
    assert (atrasado.pago, atrasado.restante, atrasado.em_atraso) == (D("198.75"), D(0), True)
    assert (conta.caixa, conta.ir_pendente) == (D("301.25"), [])


def test_darf_no_vencimento_sem_nenhum_caixa_registra_a_falta():
    conta = _conta_com_apuracao(caixa="1.25")
    ir.pagar_ir(conta, JAN, ultimo_pregao_do_mes=True)
    (falta,) = ir.pagar_ir(conta, FEV, ultimo_pregao_do_mes=True)
    assert (falta.pago, falta.restante, falta.em_atraso) == (D(0), D("298.75"), False)


def test_debito_que_vence_agora_tem_prioridade_sobre_atrasado_que_o_caixa_nao_cobre():
    """DARF de janeiro em atraso (R$ 200) e DARF de fevereiro vencendo em 31/03 (R$ 80) com R$ 150 de caixa: o
    atrasado não cabe inteiro e é pulado; o que vence agora paga com o mesmo caixa (simplificação documentada em
    `pagar_ir`)."""
    conta = Conta(
        caixa=D(150),
        ir_pendente=[
            DebitoIR(date(2025, 1, 1), "darf", D(200), date(2025, 2, 1)),
            DebitoIR(date(2025, 2, 1), "darf", D(80), date(2025, 3, 1)),
        ],
    )
    (pago,) = ir.pagar_ir(conta, MAR, ultimo_pregao_do_mes=True)
    assert (pago.mes_apuracao, pago.pago, pago.restante, pago.em_atraso) == (date(2025, 2, 1), D(80), D(0), False)
    assert (conta.caixa, conta.ir_pendente) == (D(70), [DebitoIR(date(2025, 1, 1), "darf", D(200), date(2025, 2, 1))])


# --- registro mensal -------------------------------------------------------------------------------------------------


def test_quadro_ir_uma_linha_por_mes_e_volta_igual_do_parquet(tmp_path: Path):
    jan = _apurar(JAN, _venda("30000.00", "-1000.00", t=JAN))
    fev = _apurar(FEV, _venda("12000.00", "1500.00", classe="etf", t=FEV), prejuizos=jan_prejuizos(jan), credito="1.50")
    caminho = ir.gravar_ir([jan, fev], tmp_path / "rodada" / "ir.parquet")
    lido = pl.read_parquet(caminho)
    assert lido.schema == pl.Schema(ir.SCHEMA_IR)
    assert lido.to_dicts() == ir.quadro_ir([jan, fev]).to_dicts()
    linhas = lido.to_dicts()
    assert [r["mes"] for r in linhas] == [date(2025, 1, 1), date(2025, 2, 1)]
    assert (linhas[0]["prejuizo_acumulado_comum"], linhas[1]["prejuizo_usado_comum"], linhas[1]["darf"]) == (
        D("1000.00"),
        D("1000.00"),
        D("73.50"),
    )
    assert (linhas[1]["aliquota_day_trade"], linhas[1]["vencimento_darf"]) == (D("0.2"), date(2025, 3, 1))


def test_quadro_ir_vazio_tem_o_schema():
    assert ir.quadro_ir([]).schema == pl.Schema(ir.SCHEMA_IR)


def test_mes_seguinte_vira_o_ano():
    assert ir.mes_seguinte(date(2025, 12, 1)) == date(2026, 1, 1)
    assert ir.mes_seguinte(date(2025, 1, 1)) == date(2025, 2, 1)


# --- lançador de opções (Tarefa 5) ------------------------------------------------------------------------------------


def test_abertura_de_opcao_vendida_nao_realiza_e_o_premio_entra_no_irrf():
    # Vende 1.000 calls a 0,60 (abertura do lançador, sem resultado): nenhuma operação no mês, mas o prêmio de 600,00
    # entra na soma dos prêmios do pregão (600,00 × 0,005% = 0,03).
    abertura = _exec("venda", 1000, "0.60", ativo="ABCDA10", classe="opcao", motivo=None)
    pregao = ir.classificar_pregao(DIA, [abertura])
    assert pregao.operacoes == () and pregao.irrf["comum"] == D("0.03")


def test_venda_de_acao_sem_resultado_continua_sendo_erro():
    with pytest.raises(ValueError, match="sem resultado"):
        ir.classificar_pregao(DIA, [_exec("venda", 100, "10.00", motivo=None)])


def test_recompra_do_lancador_realiza_o_resultado_na_compra():
    # Recompra 1.000 calls a 0,20 (vendidas antes a 0,60 líquido de custos): ganho 400,00 − 0,27 de custo = 399,73,
    # operação comum de opções; a compra sai da soma dos prêmios (sem IRRF).
    recompra = replace(
        _exec("compra", 1000, "0.20", "0.27", ativo="ABCDA10", classe="opcao", resultado="399.73"),
        motivo_saida="fechamento",
    )
    pregao = ir.classificar_pregao(DIA, [recompra])
    (op,) = pregao.operacoes
    assert (op.classe, op.categoria, op.venda, op.resultado) == ("opcao", "comum", D(0), D("399.73"))
    assert pregao.irrf["comum"] == 0
    apuracao = ir.apurar_mes(JAN, [pregao], prejuizos=SEM_PREJUIZO, credito_irrf=D(0))
    assert apuracao.categorias["comum"].imposto == D("59.96")  # 15% de 399,73


def test_po_da_opcao_vendida_e_ganho_do_lancador():
    po = replace(_exec("compra", 1000, "0", ativo="ABCDA10", classe="opcao", resultado="598.40"), motivo_saida="po")
    (op,) = ir.classificar_pregao(DIA, [po]).operacoes
    assert (op.resultado, op.venda_por_exercicio) == (D("598.40"), False)


def test_venda_e_recompra_da_opcao_no_mesmo_pregao_e_day_trade():
    # Abre vendida a 0,60 e recompra a 0,50 no mesmo pregão: 1.000 pareadas, day trade de 600,00 − 500,00 = 100,00.
    abertura = _exec("venda", 1000, "0.60", ativo="ABCDA10", classe="opcao", motivo=None)
    recompra = _exec("compra", 1000, "0.50", ativo="ABCDA10", classe="opcao", resultado="100")
    pregao = ir.classificar_pregao(DIA, [abertura, recompra])
    (op,) = pregao.operacoes
    assert (op.categoria, op.resultado) == ("day_trade", D("100.00"))
    assert pregao.irrf["day_trade"] == D("1.00")


def test_darf_nao_usa_o_caixa_reservado():
    conta = _conta_com_apuracao(caixa="400.00")
    conta.estruturas["pc"] = _put_coberta_reservando(D("300"))
    (irrf,) = ir.pagar_ir(conta, JAN, ultimo_pregao_do_mes=True)
    (darf,) = ir.pagar_ir(conta, FEV, ultimo_pregao_do_mes=True)
    assert (darf.pago, darf.restante) == (D("400.00") - irrf.pago - D("300"), D("298.75") - (D("98.75")))
    assert conta.caixa == D("300") == conta.caixa_reservado


def _put_coberta_reservando(valor: Decimal):  # type: ignore[no-untyped-def]
    from mercado.backtest.estruturas import Estrutura, Perna
    from mercado.backtest.painel import SerieOpcao

    serie = SerieOpcao("ABCDM30", date(2025, 3, 21), "ABCD3", "put", "europeia", valor / 100)
    return Estrutura("pc", "put_coberta", "ABCD3", (Perna(serie, -1, D("0.10")),), 100, DIA, 3, Gatilhos(), valor / 100)


def test_entregas_do_exercicio_no_mesmo_dia_nao_sao_day_trade():
    # Compra 1.000 ABCD3 pelo exercício de uma call e vende 900 pelo exercício de uma venda coberta no mesmo pregão:
    # nada é negociado no pregão (abertura None), então nada pareia em day trade (IN 1.585, art. 65).
    compra = replace(_exec("compra", 1000, "21.00"), abertura=None, tipo_custo="exercicio")
    venda = replace(
        _exec("venda", 900, "22.00", resultado="1200", motivo="exercicio"), abertura=None, tipo_custo="exercicio"
    )
    pregao = ir.classificar_pregao(DIA, [compra, venda])
    (op,) = pregao.operacoes
    assert (op.categoria, op.resultado, op.venda_por_exercicio) == ("comum", D("1200"), True)
    assert pregao.irrf["day_trade"] == 0
