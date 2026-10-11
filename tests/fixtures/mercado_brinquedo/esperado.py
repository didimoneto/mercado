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
