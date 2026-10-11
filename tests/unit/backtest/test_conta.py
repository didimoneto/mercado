"""Conta simulada: custo médio, caixa, posições e as invariantes (caixa ≥ 0, posição > 0, patrimônio)."""

from __future__ import annotations

from datetime import date
from decimal import Decimal

import pytest
from hypothesis import given, settings
from hypothesis import strategies as st

from mercado.backtest.conta import (
    CaixaInsuficiente,
    Conta,
    Posicao,
    PosicaoInsuficiente,
    ao_centavo,
    financeiro,
)
from mercado.backtest.ordens import Gatilhos

D = Decimal
HOJE = date(2012, 1, 3)


def _comprar(
    conta: Conta, ativo: str, quantidade: int, preco: Decimal, custo: Decimal, gatilhos: Gatilhos | None = None
) -> Decimal:
    return conta.comprar(
        ativo,
        quantidade,
        preco,
        custo,
        classe="acao",
        id_tese="t",
        aberta_em=HOJE,
        conviccao=3,
        gatilhos=gatilhos or Gatilhos(),
    )


def test_financeiro_e_centavo():
    assert financeiro(3, D("10.005")) == D("30.02")  # 30,015 → meio para cima
    assert ao_centavo(D("0.005")) == D("0.01")


def test_compra_abre_a_posicao_com_os_gatilhos_da_compra():
    conta = Conta.nova(D("10000"))
    gatilhos = Gatilhos(stop=D("19"), alvo=D("25"), prazo_pregoes=5)
    _comprar(conta, "PETR4", 100, D("20.00"), D("0"), gatilhos)
    assert conta.posicoes["PETR4"] == Posicao("PETR4", 100, D("20.00"), "acao", "t", HOJE, 3, gatilhos)
    with pytest.raises(ValueError, match="compra de 0"):
        _comprar(conta, "PETR4", 0, D("20.00"), D("0"))


def test_compra_debita_e_custo_medio_inclui_custos():
    conta = Conta.nova(D("10000"))
    total = _comprar(conta, "PETR4", 100, D("20.00"), D("0.69"))
    assert total == D("2000.69") and conta.caixa == D("7999.31")
    assert conta.posicoes["PETR4"].custo_medio == D("20.0069")


def test_aumentar_posicao_pondera_o_custo_medio():
    conta = Conta.nova(D("10000"))
    _comprar(conta, "PETR4", 100, D("20.00"), D("0"))
    _comprar(conta, "PETR4", 300, D("24.00"), D("0"))
    assert conta.posicoes["PETR4"].quantidade == 400
    assert conta.posicoes["PETR4"].custo_medio == D("23.00")


def test_venda_credita_e_devolve_resultado_sobre_custo_medio():
    conta = Conta.nova(D("10000"))
    _comprar(conta, "PETR4", 100, D("20.00"), D("1.00"))
    venda = conta.vender("PETR4", 40, D("25.00"), D("0.35"))
    assert venda.financeiro == D("1000.00")
    assert venda.resultado == D("1000.00") - D("0.35") - 40 * D("20.01")
    assert conta.posicoes["PETR4"].quantidade == 60
    assert conta.posicoes["PETR4"].custo_medio == D("20.01")  # a venda não muda o custo médio do resto
    conta.vender("PETR4", 60, D("25.00"), D("0"))
    assert "PETR4" not in conta.posicoes


def test_venda_a_descoberto_e_proibida():
    conta = Conta.nova(D("10000"))
    with pytest.raises(PosicaoInsuficiente):
        conta.vender("PETR4", 1, D("20"), D("0"))
    _comprar(conta, "PETR4", 100, D("20.00"), D("0"))
    with pytest.raises(PosicaoInsuficiente):
        conta.vender("PETR4", 101, D("20"), D("0"))
    assert conta.posicoes["PETR4"].quantidade == 100


def test_caixa_nunca_fica_negativo():
    conta = Conta.nova(D("1000"))
    with pytest.raises(CaixaInsuficiente):
        _comprar(conta, "PETR4", 100, D("10.00"), D("0.01"))
    assert conta.caixa == D("1000") and not conta.posicoes
    with pytest.raises(CaixaInsuficiente):
        Conta(caixa=D("-1"))


def test_posicao_zerada_ou_negativa_nao_existe():
    with pytest.raises(PosicaoInsuficiente):
        Posicao("PETR4", 0, D(0), "acao", "t", HOJE, 3)
    with pytest.raises(ValueError, match="convicção 0"):
        Posicao("PETR4", 100, D(20), "acao", "t", HOJE, 0)


def test_patrimonio_e_caixa_mais_posicoes():
    conta = Conta.nova(D("10000"))
    _comprar(conta, "PETR4", 100, D("20.00"), D("0"))
    _comprar(conta, "VALE3", 50, D("40.00"), D("0"))
    precos = {"PETR4": D("21.00"), "VALE3": D("39.00")}
    assert conta.valor_posicoes(precos) == D("4050.00")
    assert conta.patrimonio(precos) == D("6000.00") + D("4050.00")


def test_estado_inicial_dos_campos_de_ir_e_direitos():
    conta = Conta.nova(D("100000"))
    assert conta.ir_a_pagar == 0 and conta.direitos == []
    assert conta.prejuizos == {"comum": 0, "day_trade": 0}


def test_ajustar_gatilhos():
    conta = Conta.nova(D("10000"))
    _comprar(conta, "PETR4", 100, D("20.00"), D("0"))
    gatilhos = Gatilhos(stop=D("19"), alvo=D("25"), prazo_pregoes=5)
    conta.ajustar_gatilhos("PETR4", gatilhos)
    assert conta.posicoes["PETR4"].gatilhos == gatilhos and conta.posicoes["PETR4"].conviccao == 3
    with pytest.raises(PosicaoInsuficiente):
        conta.ajustar_gatilhos("VALE3", Gatilhos())


_OPERACAO = st.tuples(
    st.sampled_from(["compra", "venda"]),
    st.sampled_from(["PETR4", "VALE3"]),
    st.integers(min_value=1, max_value=500),
    st.decimals(min_value=D("1.00"), max_value=D("80.00"), places=2),
)


@settings(max_examples=200, deadline=None)
@given(st.lists(_OPERACAO, max_size=40))
def test_invariantes_em_qualquer_sequencia(operacoes: list[tuple[str, str, int, Decimal]]):
    conta = Conta.nova(D("20000"))
    entrou = saiu = D(0)
    ultimo: dict[str, Decimal] = {}
    for lado, ativo, quantidade, preco in operacoes:
        custo = ao_centavo(financeiro(quantidade, preco) * D("0.000345"))
        try:
            if lado == "compra":
                saiu += _comprar(conta, ativo, quantidade, preco, custo)
            else:
                entrou += conta.vender(ativo, quantidade, preco, custo).financeiro - custo
        except (CaixaInsuficiente, PosicaoInsuficiente):
            pass
        ultimo[ativo] = preco
        assert conta.caixa >= 0
        assert all(p.quantidade > 0 for p in conta.posicoes.values())
        assert conta.caixa == D("20000") - saiu + entrou
        precos = {a: ultimo[a] for a in conta.posicoes}
        assert conta.patrimonio(precos) == conta.caixa + sum(
            (p.quantidade * precos[p.ativo] for p in conta.posicoes.values()), D(0)
        )
