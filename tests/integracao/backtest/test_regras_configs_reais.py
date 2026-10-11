"""Carga das configs reais de custos e tributação do repositório (Tarefa 1.0 do backtest)."""

from datetime import date
from decimal import Decimal

from mercado.regras.custos import ARQUIVO_CUSTOS, carregar_custos, custo, custos_vigentes
from mercado.regras.tributacao import ARQUIVO_TRIBUTACAO, carregar_tributacao, regras_ir
from mercado.regras.vigencia import INICIO_COBERTURA


def test_custos_reais_carregam_e_cobrem_de_2010_ate_hoje() -> None:
    tabela = carregar_custos(ARQUIVO_CUSTOS)
    assert tabela.vigencias[0].inicio == INICIO_COBERTURA
    assert tabela.vigencias[-1].fim is None
    # Critério de sucesso: 2013-03-31 e 2013-04-01 usam tabelas diferentes.
    assert tabela.em(date(2013, 3, 31)) != tabela.em(date(2013, 4, 1))
    assert custo(date(2013, 3, 31), "vista", Decimal("10000"), tabela=custos_vigentes()) == Decimal("3.45")
    assert custo(date(2013, 4, 1), "vista", Decimal("10000"), tabela=custos_vigentes()) == Decimal("3.25")
    # Leilão muda em 2013-12-02; tabela de 2021-02-02; marca "V" só na tabela oficial atual.
    assert custo(date(2013, 12, 1), "leilao", Decimal("10000"), tabela=custos_vigentes()) == Decimal("3.25")
    assert custo(date(2013, 12, 2), "leilao", Decimal("10000"), tabela=custos_vigentes()) == Decimal("3.45")
    assert custo(date(2021, 2, 2), "vista", Decimal("10000"), tabela=custos_vigentes()) == Decimal("3.00")
    assert custo(date(2026, 10, 9), "opcao", Decimal("1000"), tabela=custos_vigentes()) == Decimal("1.34")
    assert custo(date(2026, 10, 9), "exercicio", Decimal("10000"), tabela=custos_vigentes()) == Decimal("3.00")
    assert tabela.em(date(2025, 7, 31)).taxas["vista"].confianca == "?"
    assert tabela.em(date(2025, 8, 1)).taxas["vista"].confianca == "V"


def test_tributacao_real_carrega_e_jcp_muda_em_2026() -> None:
    tabela = carregar_tributacao(ARQUIVO_TRIBUTACAO)
    assert tabela.vigencias[0].inicio == INICIO_COBERTURA
    assert tabela.vigencias[-1].fim is None
    assert regras_ir(date(2025, 12, 31)).jcp == Decimal("0.15")
    assert regras_ir(date(2026, 1, 2)).jcp == Decimal("0.175")
    for d in (date(2012, 1, 2), date(2026, 10, 9)):
        regras = regras_ir(d)
        assert regras.aliquota == {"comum": Decimal("0.15"), "day_trade": Decimal("0.20")}
        assert regras.irrf.aliquota == {"comum": Decimal("0.00005"), "day_trade": Decimal("0.01")}
        assert regras.irrf.dispensa_ate == Decimal("1.00")
        assert regras.irrf.incide_no_exercicio is False
        assert regras.isencao.limite_vendas_mes == Decimal("20000.00")
        assert regras.isencao_aplica("acao", day_trade=False, venda_por_exercicio=False)
        assert not regras.isencao_aplica("etf", day_trade=False, venda_por_exercicio=False)
        assert not regras.isencao_aplica("opcao", day_trade=False, venda_por_exercicio=False)
        assert not regras.isencao_aplica("acao", day_trade=False, venda_por_exercicio=True)
        assert not regras.pode_compensar("comum", "day_trade")
