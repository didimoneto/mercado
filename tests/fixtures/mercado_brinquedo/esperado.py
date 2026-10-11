"""Resultados esperados do mercado de brinquedo, calculados à mão (as contas estão em `LEIAME.md`).

Nada aqui usa o código do motor: as fórmulas repetem as regras da techspec com os números do brinquedo, e as
constantes intermediárias foram conferidas à mão (LEIAME). Os testes de integração comparam a Rodada com isto.
"""

from __future__ import annotations

from decimal import Decimal

from fixtures.mercado_brinquedo import CAPITAL, PREGOES, cdi, fechamento

TAXA_LEILAO_2012 = Decimal("0.000345")  # 0,0345% (config/regras/custos.yaml, vigência 2010-01-01..2013-03-31)


def caixa_rendendo_cdi(saldo: Decimal, de: int, ate: int) -> Decimal:
    """`saldo` no fechamento do pregão `de` levado ao fechamento do pregão `ate`: em cada pregão i em (de, ate], o
    caixa do fechamento de i−1 rende o CDI de i−1 (% ao dia), sem arredondar."""
    for i in range(de + 1, ate + 1):
        saldo = saldo + saldo * cdi(i - 1) / 100
    return saldo


def cdi_acumulado(de: int = 0, ate: int = len(PREGOES) - 1) -> Decimal:
    """Fator do CDI acumulado do fechamento do pregão `de` ao fechamento do `ate`: Π (1 + CDI_i/100), i em [de, ate)."""
    fator = Decimal(1)
    for i in range(de, ate):
        fator *= 1 + cdi(i) / 100
    return fator


# --- 100% CDI: nenhuma Ordem --------------------------------------------------------------------------------------


def patrimonio_cdi() -> list[Decimal]:
    """Patrimônio no fechamento de cada pregão da Rodada "100% CDI" (só caixa)."""
    return [caixa_rendendo_cdi(CAPITAL, 0, i) for i in range(len(PREGOES))]


# --- buy & hold BOVA11: abrir em PREGOES[0], sem stop, convicção 5, config de benchmark (teto por ativo 100%) ------

BH_QUANTIDADE_DIMENSIONADA = 1666  # floor(100.000 / 60,00): teto por ativo = exposição = caixa = R$ 100 mil
BH_ABERTURA = Decimal("60.05")  # abertura do pregão 1 (2012-01-03): 60,10 − 0,05
BH_SLIPPAGE_BPS = Decimal(5)  # volume médio R$ 120 mi ≥ R$ 100 mi
BH_PRECO = Decimal("60.09")  # 60,05 × 1,0005 = 60,080025 → tick acima
BH_QUANTIDADE = 1663  # 1664 × 60,09 = 99.989,76 + 34,50 de custo > 100.000; 1663 cabe
BH_FINANCEIRO = Decimal("99929.67")  # 1663 × 60,09
BH_CUSTO = Decimal("34.48")  # 99.929,67 × 0,0345% = 34,4757... → 34,48
BH_CAIXA_APOS_COMPRA = CAPITAL - BH_FINANCEIRO - BH_CUSTO  # 35,85


def patrimonio_bh() -> list[Decimal]:
    """Patrimônio no fechamento de cada pregão do buy & hold de BOVA11."""
    saida = [CAPITAL]  # pregão 0: a Ordem só executa no pregão seguinte
    # Pregão 1: compra na abertura; depois o caixa de R$ 100 mil do fechamento do pregão 0 rende o CDI do pregão 0.
    caixa = BH_CAIXA_APOS_COMPRA + CAPITAL * cdi(0) / 100
    saida.append(caixa + BH_QUANTIDADE * fechamento("BOVA11", 1))
    for i in range(2, len(PREGOES)):
        caixa = caixa + caixa * cdi(i - 1) / 100
        saida.append(caixa + BH_QUANTIDADE * fechamento("BOVA11", i))
    return saida


# --- gatilhos, eventos, proventos e deslistagem (configuração padrão, `ordens_eventos()`) -------------------------
# As contas estão em LEIAME.md ("Gatilhos, eventos e proventos").

BBDC4_QUANTIDADE = 192  # patrimônio no pregão 2 = 100.000 × 1,00039270² = 100.078,55; 1.000,79 / (30,20 − 25,00)
BBDC4_PRECO = Decimal("30.36")  # abertura do pregão 3: 30,32 × 1,001 = 30,35032 → tick acima
BBDC4_CUSTO = Decimal("2.01")  # 192 × 30,36 = 5.829,12 × 0,0345% = 2,011
JCP_BRUTO = Decimal("76.80")  # 192 × 0,40, creditado no data-ex (pregão 15: sem data de pagamento)
JCP_IR = Decimal("11.52")  # 15% (2012)
JCP_LIQUIDO = JCP_BRUTO - JCP_IR  # 65,28
DIVIDENDO = Decimal("96.00")  # 192 × 0,50, creditado no pagamento (pregão 25)
BBDC4_DEPOIS_DO_DESDOBRAMENTO = 384  # 192 × 2 no data-ex (pregão 40)
BBDC4_STOP_DEPOIS = Decimal("12.50")  # 25,00 / 2
DIVIDENDO_TARDIO = Decimal("76.80")  # 384 × 0,20: data-ex no pregão 43, liberado no 45, pago no 50

VALE3_DIMENSIONADA = 501  # teto por ativo: 20% × 100.078,55 / 39,92 = 501,4 (o risco daria 1.087)
VALE3_QUANTIDADE = 500  # participação: 10% de 5.000
VALE3_PRECO_SAIDA = Decimal("39.38")  # prazo: abertura do pregão 11 = 39,58 × 0,995 = 39,3821 → tick abaixo

OGXP3_PRECO_DESLISTAGEM = Decimal("4.50")  # fechamento do pregão 25 (último negócio): 5,00 − 0,02 × 25

PETR4_ALVO = Decimal("21.00")  # pregão 16: abertura 20,83 < 21,00 ≤ máxima 21,03
PETR4_DT_COMPRA = Decimal("21.11")  # pregão 21: abertura 21,08 × 1,001 = 21,10108 → tick acima
PETR4_DT_STOP = Decimal("20.87")  # 20,90 × 0,999 = 20,8791 → tick abaixo (mínima 20,85)
TAXA_DAY_TRADE_2012 = Decimal("0.00025")  # 0,025%


# --- IR mensal (configuração padrão, `ordens_ir()`) ---------------------------------------------------------------
# As contas estão em LEIAME.md ("IR mensal"). Taxas de 2012: leilão e à vista 0,0345%, day trade 0,025%. IR: 15%
# comum, 20% day trade, isenção de ações à vista com vendas ≤ R$ 20 mil no mês, IRRF 0,005% (vendas comuns) e 1%
# (day trade positivo do pregão), dispensado até R$ 1,00 no mês.

ALIQUOTA_COMUM, ALIQUOTA_DAY_TRADE = Decimal("0.15"), Decimal("0.20")
IRRF_COMUM, IRRF_DAY_TRADE = Decimal("0.00005"), Decimal("0.01")
CENTAVO = Decimal("0.01")


def _centavo(valor: Decimal) -> Decimal:
    return valor.quantize(CENTAVO, rounding="ROUND_HALF_UP")


def _custo(financeiro: Decimal, taxa: Decimal = TAXA_LEILAO_2012) -> Decimal:
    return _centavo(financeiro * taxa)


# (pregão, ativo, lado, quantidade, preço, custo): as execuções na ordem do motor (no leilão, vendas antes das compras).
IR_VALE3, IR_OGXP3, IR_BOVA11 = 500, 1000, 333  # decididas no pregão 0, patrimônio 100.000 (ver LEIAME)
IR_PETR4_FEV, IR_BBDC4, IR_PETR4_MAR = 951, 924, 915  # teto por ativo / risco com o patrimônio da decisão
IR_EXECUCOES: list[tuple[int, str, str, int, Decimal, Decimal]] = [
    (1, "VALE3", "compra", IR_VALE3, Decimal("40.18"), _custo(IR_VALE3 * Decimal("40.18"))),  # 39,98 × 1,005 ↑
    (1, "OGXP3", "compra", IR_OGXP3, Decimal("5.01"), _custo(IR_OGXP3 * Decimal("5.01"))),  # 4,99 × 1,0025 ↑
    (1, "BOVA11", "compra", IR_BOVA11, Decimal("60.09"), _custo(IR_BOVA11 * Decimal("60.09"))),  # 60,05 × 1,0005 ↑
    (6, "OGXP3", "venda", IR_OGXP3, Decimal("4.87"), _custo(IR_OGXP3 * Decimal("4.87"))),  # prazo: 4,89 × 0,9975 ↓
    (6, "VALE3", "venda", IR_VALE3, Decimal("39.58"), _custo(IR_VALE3 * Decimal("39.58"))),  # prazo: 39,78 × 0,995 ↓
    (26, "PETR4", "compra", IR_PETR4_FEV, Decimal("21.36"), _custo(IR_PETR4_FEV * Decimal("21.36"))),  # 21,33 × 1,001
    # stop 21,24 × 0,999 = 21,21876 ↓ (mínima 21,10), taxa de day trade
    (
        26,
        "PETR4",
        "venda",
        IR_PETR4_FEV,
        Decimal("21.21"),
        _custo(IR_PETR4_FEV * Decimal("21.21"), TAXA_DAY_TRADE_2012),
    ),
    (31, "BOVA11", "venda", IR_BOVA11, Decimal("63.01"), _custo(IR_BOVA11 * Decimal("63.01"))),  # prazo: 63,05 × 0,9995
    (43, "BBDC4", "compra", IR_BBDC4, Decimal("17.18"), _custo(IR_BBDC4 * Decimal("17.18"))),  # 17,16 × 1,001 ↑
    (46, "PETR4", "compra", IR_PETR4_MAR, Decimal("22.36"), _custo(IR_PETR4_MAR * Decimal("22.36"))),  # 22,33 × 1,001
    # alvo 22,50 (ordem limitada, máxima 22,53), taxa de day trade
    (
        46,
        "PETR4",
        "venda",
        IR_PETR4_MAR,
        Decimal("22.50"),
        _custo(IR_PETR4_MAR * Decimal("22.50"), TAXA_DAY_TRADE_2012),
    ),
    (53, "BBDC4", "venda", IR_BBDC4, Decimal("17.64"), _custo(IR_BBDC4 * Decimal("17.64"))),  # prazo: 17,66 × 0,999 ↓
]


def _liquido(pregao: int, ativo: str, lado: str) -> Decimal:
    """Financeiro − custo (venda) ou financeiro + custo (compra) da execução."""
    ((q, preco, custo),) = [(x[3], x[4], x[5]) for x in IR_EXECUCOES if x[:3] == (pregao, ativo, lado)]
    return q * preco - custo if lado == "venda" else q * preco + custo


IR_RESULTADOS = {  # resultado de cada venda sobre o custo médio (com os custos de compra e de venda)
    "VALE3": _liquido(6, "VALE3", "venda") - _liquido(1, "VALE3", "compra"),  # 19.783,17 − 20.096,93 = −313,76
    "OGXP3": _liquido(6, "OGXP3", "venda") - _liquido(1, "OGXP3", "compra"),  # 4.868,32 − 5.011,73 = −143,41
    "PETR4_FEV": _liquido(26, "PETR4", "venda") - _liquido(26, "PETR4", "compra"),  # day trade: −154,70
    "BOVA11": _liquido(31, "BOVA11", "venda") - _liquido(1, "BOVA11", "compra"),  # 20.975,09 − 20.016,87 = 958,22
    "PETR4_MAR": _liquido(46, "PETR4", "venda") - _liquido(46, "PETR4", "compra"),  # day trade: 115,89
    "BBDC4": _liquido(53, "BBDC4", "venda") - _liquido(43, "BBDC4", "compra"),  # 16.293,74 − 15.879,80 = 413,94
}

# Jan: vendas de ações 4.870,00 + 19.790,00 = 24.660,00 > 20 mil → sem isenção; comum −457,17 → prejuízo.
IR_JAN_VENDAS = Decimal("24660.00")
IR_JAN_RESULTADO = IR_RESULTADOS["VALE3"] + IR_RESULTADOS["OGXP3"]  # −457,17
IR_JAN_IRRF = _centavo(IR_JAN_VENDAS * IRRF_COMUM)  # 1,233 → 1,23 (> R$ 1: retido no pregão 21, vira crédito)
# Fev: ETF (sem isenção) 958,22 − prejuízo 457,17 = 501,05 × 15% = 75,1575 → 75,16; day trade −154,70 fica.
IR_FEV_BASE = IR_RESULTADOS["BOVA11"] + IR_JAN_RESULTADO  # 501,05
IR_FEV_IMPOSTO = _centavo(IR_FEV_BASE * ALIQUOTA_COMUM)  # 75,16
IR_FEV_IRRF = _centavo(IR_BOVA11 * Decimal("63.01") * IRRF_COMUM)  # 20.982,33 × 0,005% = 1,049 → 1,05
IR_FEV_DARF = IR_FEV_IMPOSTO - IR_JAN_IRRF - IR_FEV_IRRF  # 75,16 − 2,28 = 72,88, pago no pregão 59 (27/03)
# Mar: BBDC4 vendas 16.299,36 ≤ 20 mil → ganho 413,94 isento (IRRF 0,81 dispensado); day trade 115,89 abate o
# prejuízo de day trade de fev (154,70 → 38,81); IRRF de 1% = 1,1589 → 1,16, retido e sem IR a abater (crédito).
IR_MAR_VENDAS = IR_BBDC4 * Decimal("17.64")  # 16.299,36
IR_MAR_PREJUIZO_DT = -IR_RESULTADOS["PETR4_FEV"] - IR_RESULTADOS["PETR4_MAR"]  # 38,81
IR_MAR_IRRF_DT = _centavo(IR_RESULTADOS["PETR4_MAR"] * IRRF_DAY_TRADE)  # 1,16

# (pregão, valor) dos débitos de IR no caixa, depois da marcação do pregão.
IR_DEBITOS: list[tuple[int, Decimal]] = [(21, IR_JAN_IRRF), (40, IR_FEV_IRRF), (59, IR_FEV_DARF), (59, IR_MAR_IRRF_DT)]


def patrimonio_ir() -> list[Decimal]:
    """Patrimônio no fechamento de cada pregão da Rodada do IR: em cada pregão, as execuções no caixa (na ordem do
    motor), depois o CDI do pregão anterior sobre o caixa do fechamento anterior, depois a marcação; os débitos de IR
    saem depois da marcação (o caixa do fechamento já sem eles rende o CDI do dia seguinte)."""
    caixa = CAPITAL
    posicoes: dict[str, int] = {}
    saida: list[Decimal] = []
    for i in range(len(PREGOES)):
        anterior = caixa
        for pregao, ativo, lado, q, preco, custo in IR_EXECUCOES:
            if pregao != i:
                continue
            if lado == "compra":
                caixa -= q * preco + custo
                posicoes[ativo] = posicoes.get(ativo, 0) + q
            else:
                caixa += q * preco - custo
                posicoes[ativo] -= q
        if i > 0:
            caixa += anterior * cdi(i - 1) / 100
        for pregao, valor in IR_DEBITOS:
            if pregao == i:
                caixa -= valor
        saida.append(caixa + sum((q * fechamento(a, i) for a, q in posicoes.items()), Decimal(0)))
    return saida


# --- Rodada de opções (`ordens_opcoes()`; contas no LEIAME, "Opções") ------------------------------------------------

TAXA_OPCAO_2012 = Decimal("0.00134")  # 0,134% sobre o prêmio
TAXA_EXERCICIO_2012 = TAXA_LEILAO_2012  # exercício = à vista comum (0,0345%) sobre strike × quantidade


def _taxa(valor: Decimal, taxa: Decimal) -> Decimal:
    return (valor * taxa).quantize(Decimal("0.01"), rounding="ROUND_HALF_UP")


def _opc(pregao: int, tese: str, ativo: str, lado: str, q: int, preco: str, taxa: Decimal = TAXA_OPCAO_2012):
    valor = q * Decimal(preco)
    return (pregao, tese, ativo, lado, q, Decimal(preco), _taxa(valor, taxa) if valor else Decimal(0))


V = 53  # vencimento 2012-03-19: PETR4 a 22,65
OPCOES_EXECUCOES: list[tuple[int, str, str, str, int, Decimal, Decimal]] = [
    _opc(2, "pc", "PETRO23", "venda", 800, "2.70"),  # 3,01 − 10% = 2,709 ↓ (série < R$ 100 mil/dia: k = 10%)
    _opc(3, "acoes-vc", "PETR4", "compra", 907, "20.21", TAXA_LEILAO_2012),  # 20,18 × 1,001 ↑
    _opc(5, "vc", "PETRC22", "venda", 900, "0.39"),  # 0,44 − 0,044 = 0,396 ↓ (907 livres → 900)
    _opc(6, "call", "PETRC21", "compra", 1000, "0.95"),  # 0,86 + 0,086 = 0,946 ↑ (participação 1.000)
    _opc(7, "put", "PETRO19", "compra", 1000, "0.63"),  # 0,565 + 0,0565 = 0,6215 ↑
    _opc(8, "ta", "PETRC21", "compra", 1000, "0.97"),  # 0,88 + 0,088 ↑
    _opc(8, "ta", "PETRC22", "venda", 1000, "0.41"),  # 0,464 − 0,0464 = 0,4176 ↓
    _opc(9, "tb", "PETRO23", "compra", 500, "2.97"),  # 2,695 + 0,2695 = 2,9645 ↑
    _opc(9, "tb", "PETRO20", "venda", 500, "0.68"),  # 0,765 − 0,0765 = 0,6885 ↓
    # Vencimento (pregão 53), na ordem das Teses: call, pc, put, ta, tb, vc.
    _opc(V, "call", "PETRC21", "venda", 1000, "0"),  # exercida: a perna sai a zero
    _opc(V, "call", "PETR4", "compra", 1000, "21.00", TAXA_EXERCICIO_2012),  # 22,65 − 21 = 1,65 ITM
    _opc(V, "pc", "PETRO23", "compra", 800, "0"),
    _opc(V, "pc", "PETR4", "compra", 800, "23.00", TAXA_EXERCICIO_2012),  # 23 − 22,65 = 0,35 ITM
    _opc(V, "put", "PETRO19", "venda", 1000, "0"),  # pó (19 < 22,65)
    _opc(V, "ta", "PETRC21", "venda", 1000, "1.65"),  # trava: liquidada pelo intrínseco
    _opc(V, "ta", "PETRC22", "compra", 1000, "0.65"),
    _opc(V, "tb", "PETRO23", "venda", 500, "0.35"),
    _opc(V, "tb", "PETRO20", "compra", 500, "0"),  # pó
    _opc(V, "vc", "PETRC22", "compra", 900, "0"),
    _opc(V, "vc", "PETR4", "venda", 900, "22.00", TAXA_EXERCICIO_2012),  # entrega as 900 cobertas
]
OPCOES_PETR4_FINAL = 907 + 1000 + 800 - 900
OPCOES_DESFECHOS = {
    "call": ["exercicio"],
    "pc": ["exercicio"],
    "put": ["po"],
    "ta": ["liquidada", "liquidada"],
    "tb": ["liquidada", "po"],
    "vc": ["exercicio"],
}


def caixa_opcoes(debitos_ir: dict[int, Decimal]) -> list[Decimal]:
    """Caixa no fechamento de cada pregão da Rodada de opções: as execuções (na ordem do motor), o CDI do pregão
    anterior sobre o caixa do fechamento anterior e os débitos de IR (`debitos_ir`: pregão → total)."""
    caixa = CAPITAL
    saida: list[Decimal] = []
    for i in range(len(PREGOES)):
        anterior = caixa

        def executar(no_vencimento: bool, i: int = i) -> Decimal:
            fluxo = Decimal(0)
            for pregao, _, _, lado, q, preco, custo in OPCOES_EXECUCOES:
                if pregao == i and (pregao == V) is no_vencimento:
                    fluxo += -(q * preco + custo) if lado == "compra" else q * preco - custo
            return fluxo

        caixa += executar(False)  # passo 3 (leilão)
        if i > 0:
            caixa += anterior * cdi(i - 1) / 100  # passo 5
        caixa += executar(True)  # passo 6 (vencimento)
        caixa -= debitos_ir.get(i, Decimal(0))  # passo 9
        saida.append(caixa)
    return saida
