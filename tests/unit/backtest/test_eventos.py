"""Eventos corporativos (desdobramento, grupamento com fração, bonificação), direitos e créditos de proventos (JCP 15%
e 17,5%), a política do grupo de eventos, o cancelamento de compras no data-ex e a regra de deslistagem."""

from __future__ import annotations

from datetime import date
from decimal import Decimal

import pytest

from mercado.backtest import eventos as ev
from mercado.backtest.conta import Conta, Direito
from mercado.backtest.ordens import Gatilhos
from mercado.backtest.painel import Provento

D = Decimal
COM, EX = date(2025, 5, 2), date(2025, 5, 5)


def _provento(
    tipo: str,
    *,
    valor: str | None = None,
    fator: str | None = None,
    pagamento: date | None = None,
    ticker: str = "ABCD3",
    data_com: date = COM,
    data_ex: date = EX,
    liberado: date = date(2025, 4, 1),
) -> Provento:
    return Provento(
        ticker=ticker,
        isin="BRABCDACNOR1",
        tipo=tipo,
        data_aprovacao=date(2025, 3, 31),
        data_com=data_com,
        data_ex=data_ex,
        data_pagamento=pagamento,
        valor=None if valor is None else D(valor),
        fator=None if fator is None else D(fator),
        parcela=1,
        liberado_em=liberado,
    )


def _conta(
    quantidade: int,
    preco: str = "20",
    stop: str | None = "18",
    alvo: str | None = "26",
    aberta_em: date = date(2025, 4, 1),
) -> Conta:
    conta = Conta.nova(D("100000"))
    gatilhos = Gatilhos(None if stop is None else D(stop), None if alvo is None else D(alvo), 10)
    conta.comprar(
        "ABCD3",
        quantidade,
        D(preco),
        D(0),
        classe="acao",
        id_tese="t",
        aberta_em=aberta_em,
        conviccao=5,
        gatilhos=gatilhos,
    )
    return conta


def _grupo(*proventos: Provento) -> ev.GrupoEventos:
    (grupo,) = ev.agrupar(proventos)
    return grupo


# --- agrupamento ----------------------------------------------------------------------------------------------------


def test_agrupar_por_ativo_e_data_ex():
    a = _provento("dividendo", valor="1")
    b = _provento("desdobramento", fator="2")
    c = _provento("jcp", valor="0.5", ticker="WXYZ4")
    d = _provento("subscricao", valor="10", fator="0.1")
    grupos = list(ev.agrupar([a, b, c, d]))
    assert [(g.ticker, g.dinheiro, g.razao, g.sem_ajuste) for g in grupos] == [
        ("ABCD3", (a,), (b,), (d,)),
        ("WXYZ4", (c,), (), ()),
    ]
    assert grupos[0].razao_total == D(2) and grupos[1].razao_total is None


def test_varios_eventos_no_mesmo_data_ex_multiplicam_as_razoes():
    grupo = _grupo(_provento("desdobramento", fator="2"), _provento("bonificacao", fator="1.1"))
    assert grupo.razao_total == D("2.2")


def test_tipo_desconhecido_e_erro():
    with pytest.raises(ValueError, match="desconhecido"):
        list(ev.agrupar([_provento("amortizacao", valor="1")]))


def test_evento_sem_razao_e_erro():
    with pytest.raises(ValueError, match="sem razão"):
        _ = _grupo(_provento("grupamento")).razao_total


# --- desdobramento, grupamento e bonificação -----------------------------------------------------------------------


def test_desdobramento_1_para_2_preserva_patrimonio_e_custo_total():
    conta = _conta(300)
    caixa = conta.caixa
    antes = conta.patrimonio({"ABCD3": D("20")})
    ajuste = ev.aplicar_razao(conta, _grupo(_provento("desdobramento", fator="2")), D("20"), EX)
    posicao = conta.posicoes["ABCD3"]
    assert (posicao.quantidade, posicao.custo_medio) == (600, D("10"))
    assert conta.patrimonio({"ABCD3": D("10")}) == antes  # sem fração: nada vira dinheiro
    assert conta.caixa == caixa
    assert posicao.gatilhos == Gatilhos(D("9"), D("13"), 10)
    assert ajuste.gatilhos_antes == Gatilhos(D("18"), D("26"), 10)
    assert ajuste.fracionamento.fracao == 0 and ajuste.fracionamento.valor_fracao == 0
    assert ajuste.tipos == ("desdobramento",)


def test_grupamento_10_para_1_com_fracao_em_dinheiro():
    conta = _conta(1005, preco="2", stop="1.50", alvo="3.05")
    caixa = conta.caixa
    ajuste = ev.aplicar_razao(conta, _grupo(_provento("grupamento", fator="0.1")), D("2.10"), EX)
    posicao = conta.posicoes["ABCD3"]
    frac = ajuste.fracionamento
    assert (frac.quantidade_antes, frac.quantidade_depois, frac.fracao) == (1005, 100, D("0.5"))
    assert posicao.quantidade == 100
    assert posicao.custo_medio == D("20")  # custo total 2.010 / 100,5 ações
    # Fração de 0,5 ação ao preço equivalente depois do grupamento (2,10 / 0,1 = 21,00).
    assert frac.valor_fracao == D("10.50")
    assert frac.resultado_fracao == D("10.50") - D("0.5") * D("20")
    assert conta.caixa == caixa + D("10.50")
    # Patrimônio preservado, exceto pela fração (que vira dinheiro ao preço equivalente).
    assert conta.patrimonio({"ABCD3": D("21")}) == caixa + D("10.50") + 100 * D("21")
    assert posicao.gatilhos == Gatilhos(D("15"), D("30.50"), 10)


def test_grupamento_que_nao_deixa_acao_inteira_liquida_tudo():
    conta = _conta(5, preco="2")
    caixa = conta.caixa
    ajuste = ev.aplicar_razao(conta, _grupo(_provento("grupamento", fator="0.1")), D("2"), EX)
    assert "ABCD3" not in conta.posicoes
    assert ajuste.fracionamento.quantidade_depois == 0
    assert conta.caixa == caixa + D("10.00")  # 0,5 ação × 20,00


def test_bonificacao_de_25_por_cento():
    conta = _conta(100, preco="25")
    ajuste = ev.aplicar_razao(conta, _grupo(_provento("bonificacao", fator="1.25")), D("25"), EX)
    posicao = conta.posicoes["ABCD3"]
    assert (posicao.quantidade, posicao.custo_medio) == (125, D("20"))
    assert ajuste.fracionamento.fracao == 0
    assert posicao.gatilhos.stop == D("14.40") and posicao.gatilhos.alvo == D("20.80")


def test_razao_com_dizima_nao_inventa_fracao():
    """A base guarda 7:1 como 0,142857142850: 700 ações viram 100, não 99 + fração."""
    conta = _conta(700, preco="1")
    ajuste = ev.aplicar_razao(conta, _grupo(_provento("grupamento", fator="0.142857142850")), D("1"), EX)
    assert (ajuste.fracionamento.quantidade_depois, ajuste.fracionamento.fracao) == (100, 0)


def test_gatilhos_pela_razao_ao_centavo():
    assert ev.gatilhos_pela_razao(Gatilhos(D("10.01"), None, 3), D(3)) == Gatilhos(D("3.34"), None, 3)
    assert ev.gatilhos_pela_razao(Gatilhos(), D(2)) == Gatilhos()


def test_razao_nao_positiva_e_recusada():
    conta = _conta(100)
    with pytest.raises(ValueError, match="positiva"):
        conta.aplicar_razao("ABCD3", D(0), D(1), Gatilhos())


# --- direitos e créditos -------------------------------------------------------------------------------------------


def test_direito_com_pagamento_informado():
    direito = ev.criar_direito(_provento("dividendo", valor="0.75", pagamento=date(2025, 5, 20)), 300, EX)
    assert direito == Direito("ABCD3", "dividendo", COM, date(2025, 5, 20), date(2025, 5, 20), 300, D("0.75"))


def test_direito_sem_pagamento_e_creditado_no_data_ex():
    direito = ev.criar_direito(_provento("jcp", valor="0.40"), 300, EX)
    assert (direito.data_pagamento, direito.data_credito) == (None, EX)


def test_direito_tardio_com_pagamento_ja_passado_credita_na_liberacao():
    t = date(2025, 6, 2)
    direito = ev.criar_direito(_provento("dividendo", valor="1", pagamento=date(2025, 5, 20)), 10, t)
    assert direito.data_credito == t


def test_direito_exige_dinheiro_e_quantidade():
    with pytest.raises(ValueError, match="dinheiro"):
        ev.criar_direito(_provento("desdobramento", fator="2"), 10, EX)
    with pytest.raises(ValueError, match="quantidade"):
        ev.criar_direito(_provento("dividendo", valor="1"), 0, EX)


def _direito(tipo: str, valor: str, quantidade: int = 1000, credito: date = EX) -> Direito:
    return Direito("ABCD3", tipo, COM, None, credito, quantidade, D(valor))


def test_dividendo_e_creditado_bruto():
    credito = ev.valor_do_credito(_direito("dividendo", "0.333"), EX)
    assert (credito.bruto, credito.ir_retido, credito.liquido) == (D("333.00"), D(0), D("333.00"))
    assert credito.pagamento_informado is False


@pytest.mark.parametrize(
    ("t", "ir", "liquido"),
    [
        (date(2025, 12, 30), D("60.00"), D("340.00")),  # 15% até 2025
        (date(2026, 1, 2), D("70.00"), D("330.00")),  # 17,5% desde 2026
    ],
)
def test_jcp_liquido_do_ir_vigente_na_data_do_credito(t: date, ir: Decimal, liquido: Decimal):
    credito = ev.valor_do_credito(_direito("jcp", "0.40", credito=t), t)
    assert (credito.bruto, credito.ir_retido, credito.liquido) == (D("400.00"), ir, liquido)


def test_ir_do_jcp_ao_centavo():
    credito = ev.valor_do_credito(_direito("jcp", "0.0123", quantidade=333), date(2025, 1, 2))
    assert credito.bruto == D("4.10")  # 4,0959
    assert credito.ir_retido == D("0.62")  # 0,615 → meio para cima
    assert credito.liquido == D("3.48")


def test_creditar_so_os_direitos_que_venceram():
    conta = Conta.nova(D("1000"))
    hoje, depois = date(2025, 5, 5), date(2025, 5, 20)
    conta.direitos = [_direito("dividendo", "1", 10, depois), _direito("dividendo", "0.5", 10, hoje)]
    creditos = ev.creditar_direitos(conta, hoje)
    assert [c.bruto for c in creditos] == [D("5.00")]
    assert conta.caixa == D("1005.00")
    assert [d.data_credito for d in conta.direitos] == [depois]
    assert [c.bruto for c in ev.creditar_direitos(conta, depois)] == [D("10.00")]
    assert conta.direitos == [] and conta.caixa == D("1015.00")


# --- política do grupo (aplicar_grupo) ----------------------------------------------------------------------------


def _sem_preco() -> Decimal:
    raise AssertionError("o preço da data-com só é pedido quando há razão a aplicar")


def test_grupo_sem_posicao_agora_nem_na_data_com_nao_gera_fato():
    grupo = _grupo(_provento("dividendo", valor="1"), _provento("desdobramento", fator="2"))
    conta = Conta.nova(D("1000"))
    assert ev.aplicar_grupo(conta, grupo, na_data_com=0, preco_data_com=_sem_preco, t=EX) == []
    assert conta.direitos == [] and conta.caixa == D("1000")


def test_grupo_com_posicao_na_data_com_cria_direitos_registra_subscricao_e_ajusta():
    dividendo, jcp = _provento("dividendo", valor="0.5"), _provento("jcp", valor="0.4")
    subscricao, desdobramento = _provento("subscricao", valor="10", fator="0.1"), _provento("desdobramento", fator="2")
    conta = _conta(300)
    pedidos: list[date] = []

    def preco() -> Decimal:
        pedidos.append(COM)
        return D("20")

    fatos = ev.aplicar_grupo(
        conta, _grupo(dividendo, jcp, subscricao, desdobramento), na_data_com=300, preco_data_com=preco, t=EX
    )
    assert [type(f) for f in fatos] == [ev.DireitoCriado, ev.DireitoCriado, ev.SubscricaoIgnorada, ev.AjusteAplicado]
    assert [f.direito for f in fatos if isinstance(f, ev.DireitoCriado)] == conta.direitos
    assert [(d.tipo, d.quantidade) for d in conta.direitos] == [("dividendo", 300), ("jcp", 300)]
    (ajuste,) = [f.ajuste for f in fatos if isinstance(f, ev.AjusteAplicado)]
    assert ajuste.fracionamento.quantidade_depois == 600 and conta.posicoes["ABCD3"].quantidade == 600
    assert pedidos == [COM]


def test_grupo_quando_a_posicao_da_data_com_ja_saiu():
    grupo = _grupo(_provento("dividendo", valor="1"), _provento("desdobramento", fator="2"))
    conta = Conta.nova(D("1000"))
    fatos = ev.aplicar_grupo(conta, grupo, na_data_com=100, preco_data_com=_sem_preco, t=EX)
    assert [type(f) for f in fatos] == [ev.DireitoCriado, ev.SemEfeito]
    assert fatos[1] == ev.SemEfeito(("desdobramento",), EX, "posicao_saiu")
    assert [d.quantidade for d in conta.direitos] == [100]  # quem vendeu no data-ex recebe o da data-com


def test_grupo_com_posicao_aberta_depois_da_data_com():
    grupo = _grupo(_provento("jcp", valor="1"), _provento("grupamento", fator="0.1"))
    conta = _conta(300, aberta_em=EX)
    fatos = ev.aplicar_grupo(conta, grupo, na_data_com=0, preco_data_com=_sem_preco, t=EX)
    assert fatos == [ev.SemDireito(grupo.dinheiro[0]), ev.SemEfeito(("grupamento",), EX, "aberta_depois_da_data_com")]
    assert conta.direitos == [] and conta.posicoes["ABCD3"].quantidade == 300


def test_razao_tardia_nao_ajusta_posicao_reaberta_depois_da_data_com():
    """Desdobramento 1:2 com data-com em 02/05 e data-ex em 05/05, liberado só em 20/05. A posição da data-com (300) foi
    vendida e outra de 200 aberta em 15/05, já na escala de depois do evento: ela não é multiplicada (seriam 400 ações
    e o stop de 9 cairia para 4,50, dobrando o patrimônio do nada). O direito em dinheiro segue a data-com."""
    grupo = _grupo(
        _provento("dividendo", valor="1", liberado=date(2025, 5, 20)),
        _provento("desdobramento", fator="2", liberado=date(2025, 5, 20)),
    )
    conta = _conta(200, preco="10", stop="9", alvo=None, aberta_em=date(2025, 5, 15))
    fatos = ev.aplicar_grupo(conta, grupo, na_data_com=300, preco_data_com=_sem_preco, t=date(2025, 5, 20))
    assert [type(f) for f in fatos] == [ev.DireitoCriado, ev.SemEfeito]
    assert fatos[1] == ev.SemEfeito(("desdobramento",), EX, "aberta_depois_da_data_com")
    posicao = conta.posicoes["ABCD3"]
    assert (posicao.quantidade, posicao.gatilhos.stop, posicao.custo_medio) == (200, D("9"), D("10"))
    assert [d.quantidade for d in conta.direitos] == [300]


def test_razao_ajusta_posicao_aberta_na_propria_data_com():
    conta = _conta(300, aberta_em=COM)
    fatos = ev.aplicar_grupo(
        conta, _grupo(_provento("desdobramento", fator="2")), na_data_com=300, preco_data_com=lambda: D("20"), t=EX
    )
    assert [type(f) for f in fatos] == [ev.AjusteAplicado] and conta.posicoes["ABCD3"].quantidade == 600


def test_grupo_sem_razao_nao_pede_o_preco():
    conta = _conta(300)
    fatos = ev.aplicar_grupo(
        conta, _grupo(_provento("dividendo", valor="1")), na_data_com=300, preco_data_com=_sem_preco, t=EX
    )
    assert [type(f) for f in fatos] == [ev.DireitoCriado]


# --- compra na fila no data-ex -------------------------------------------------------------------------------------


def test_compra_decidida_antes_do_data_ex_de_razao_e_cancelada():
    desdobramento = _grupo(_provento("desdobramento", fator="2"))
    assert ev.cancela_abertura(desdobramento, COM)
    assert not ev.cancela_abertura(desdobramento, EX)  # tardio: decidida já com os preços ajustados
    assert not ev.cancela_abertura(_grupo(_provento("dividendo", valor="1")), COM)  # dinheiro não muda a escala
    assert not ev.cancela_abertura(_grupo(_provento("subscricao", valor="10", fator="0.1")), COM)


# --- deslistagem ---------------------------------------------------------------------------------------------------

_CALENDARIO = [date(2025, 5, d) for d in range(1, 31)]


def _contar(de: date, ate: date) -> int:
    return sum(1 for d in _CALENDARIO if de <= d <= ate)


@pytest.mark.parametrize(("dia_t", "esperado"), [(2, None), (22, None), (23, 21), (30, 28)])
def test_deslistagem_depois_do_limite(dia_t: int, esperado: int | None):
    """Pregões sem negócio estritamente entre o último negócio (dia 1) e t."""
    assert ev.deslistagem(date(2025, 5, 1), date(2025, 5, dia_t), contar_pregoes=_contar, limite=21) == esperado


def test_deslistagem_com_ultimo_negocio_no_proprio_pregao_e_erro():
    with pytest.raises(ValueError, match="antes do pregão"):
        ev.deslistagem(date(2025, 5, 2), date(2025, 5, 2), contar_pregoes=_contar, limite=21)
