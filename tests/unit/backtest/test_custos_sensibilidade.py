"""Custos +50% da análise de sensibilidade (Tarefa 7): `regras.custos.TabelaCustos` (escalada) e
`execucao.multiplicador_custos` da configuração do motor, passada explicitamente (`Cobranca`) a todo custo."""

from __future__ import annotations

from datetime import date
from decimal import Decimal

import pytest
from fixtures import mercado_brinquedo as b

from mercado.backtest.config import CfgBacktest, carregar_cfg_backtest
from mercado.backtest.execucao_opcoes import execucao_de_perna
from mercado.backtest.motor import Motor
from mercado.backtest.referencia import com_custos
from mercado.config import RAIZ_PROJETO
from mercado.regras.custos import TabelaCustos, custo, custos_vigentes, tabela_custos_padrao

BENCHMARK = carregar_cfg_backtest(RAIZ_PROJETO / "config" / "backtest_benchmark.yaml")


def test_tabela_escalada_multiplica_a_taxa_antes_de_arredondar():
    d = date(2012, 1, 3)
    normal = custo(d, "leilao", Decimal("99929.67"), tabela=custos_vigentes())
    assert normal == Decimal("34.48")
    assert custo(d, "leilao", Decimal("99929.67"), tabela=TabelaCustos(tabela_custos_padrao())) == normal
    assert custos_vigentes().cobranca("leilao").custo(d, Decimal("99929.67")) == normal
    caro = custos_vigentes().escalada(Decimal("1.5"))
    assert custo(d, "leilao", Decimal("99929.67"), tabela=caro) == Decimal("51.71")  # 99.929,67 × 0,0345% × 1,5
    assert custo(d, "leilao", Decimal("99929.67"), tabela=caro.escalada(Decimal(2))) == Decimal("103.43")  # × 3
    assert custo(d, "leilao", Decimal("99929.67"), tabela=custos_vigentes()) == normal  # nada ambiente mudou


@pytest.mark.parametrize("fator", [Decimal(0), Decimal(-1), 1.5])
def test_fator_invalido(fator: object):
    with pytest.raises(ValueError, match="fator"):
        TabelaCustos(tabela_custos_padrao(), fator)  # type: ignore[arg-type]


def test_configuracao_padrao_tem_multiplicador_1_e_recarrega_do_dump():
    assert BENCHMARK.execucao.multiplicador_custos == 1
    dump = BENCHMARK.model_dump(mode="json")
    assert dump["execucao"]["multiplicador_custos"] == "1"
    assert CfgBacktest.model_validate(dump) == BENCHMARK


def test_com_custos_muda_a_versao_e_o_motor_cobra_mais():
    sensivel = com_custos(BENCHMARK, Decimal("1.5"))
    assert com_custos(BENCHMARK, Decimal(1)) is BENCHMARK
    assert sensivel.versao == f"{BENCHMARK.versao}+custosx1.5"
    assert sensivel.execucao.multiplicador_custos == Decimal("1.5")
    assert CfgBacktest.model_validate(sensivel.model_dump(mode="json")) == sensivel
    normal = Motor.novo(b.painel(), BENCHMARK).rodar([b.ordem("BOVA11", b.INICIO)])
    caro = Motor.novo(b.painel(), sensivel).rodar([b.ordem("BOVA11", b.INICIO)])
    assert normal.execucoes[0].custo == Decimal("34.48")  # LEIAME, buy & hold
    assert caro.execucoes[0].custo > normal.execucoes[0].custo
    assert caro.patrimonio_final < normal.patrimonio_final
    assert sensivel.custos() == custos_vigentes().escalada(Decimal("1.5"))
    assert BENCHMARK.custos() == custos_vigentes()


def test_custo_sem_tabela_e_erro():
    """`custo` sem a tabela falha (não cai em silêncio nas taxas vigentes, sem o fator da Rodada)."""
    with pytest.raises(TypeError, match="tabela"):
        custo(b.INICIO, "opcao", Decimal(100))  # type: ignore[call-arg]


def test_perna_sem_cobranca_ou_sem_financeiro_nao_tem_custo() -> None:
    cobranca = custos_vigentes().escalada(Decimal("1.5")).cobranca("opcao")
    cobrada = execucao_de_perna("PETRC21", "compra", 100, Decimal("1.00"), b.INICIO, cobranca, id_tese="t", pedida=100)
    assert (cobrada.tipo_custo, cobrada.custo) == ("opcao", cobranca.custo(b.INICIO, Decimal("100.00")))
    assert cobrada.custo > custo(b.INICIO, "opcao", Decimal("100.00"), tabela=custos_vigentes())
    sem_cobranca = execucao_de_perna("PETRC21", "venda", 100, Decimal("1.00"), b.INICIO, None, id_tese="t", pedida=100)
    a_zero = execucao_de_perna("PETRC21", "venda", 100, Decimal(0), b.INICIO, cobranca, id_tese="t", pedida=100)
    assert (sem_cobranca.tipo_custo, sem_cobranca.custo) == (None, Decimal(0))
    assert (a_zero.tipo_custo, a_zero.custo) == (None, Decimal(0))
