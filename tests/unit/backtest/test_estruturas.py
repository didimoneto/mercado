"""Estruturas de opções (RF-11, RF-16): pernas por instrumento, perda máxima, caixa reservado e as invariantes de
cobertura na Conta (ações travadas na venda coberta, caixa reservado na put coberta e na trava de crédito)."""

from __future__ import annotations

from dataclasses import replace
from datetime import date
from decimal import Decimal

import pytest

from mercado.backtest.conta import CaixaInsuficiente, Conta, PosicaoInsuficiente
from mercado.backtest.estruturas import (
    CoberturaQuebrada,
    Estrutura,
    Perna,
    montar_pernas,
    perda_maxima_unitaria,
    quantidade_pela_razao,
    reserva_unitaria,
    verificar_cobertura,
)
from mercado.backtest.ordens import Gatilhos
from mercado.backtest.painel import SerieOpcao

D = Decimal
VENC = date(2012, 3, 19)
T = date(2012, 1, 10)


def _serie(ticker: str, tipo: str, strike: str, *, vencimento: date = VENC, objeto: str = "PETR4") -> SerieOpcao:
    estilo = "americana" if tipo == "call" else "europeia"
    return SerieOpcao(ticker, vencimento, objeto, tipo, estilo, D(strike))  # type: ignore[arg-type]


C21, C22 = _serie("PETRC21", "call", "21"), _serie("PETRC22", "call", "22")
P20, P23 = _serie("PETRO20", "put", "20"), _serie("PETRO23", "put", "23")


@pytest.mark.parametrize(
    ("instrumento", "series", "esperado"),
    [
        ("call", [C21], [(C21, 1)]),
        ("put", [P20], [(P20, 1)]),
        ("venda_coberta", [C22], [(C22, -1)]),
        ("put_coberta", [P23], [(P23, -1)]),
        ("trava_alta", [C22, C21], [(C21, 1), (C22, -1)]),  # compra o strike menor, vende o maior
        ("trava_alta", [P20, P23], [(P20, 1), (P23, -1)]),
        ("trava_baixa", [C21, C22], [(C22, 1), (C21, -1)]),  # compra o strike maior, vende o menor
        ("trava_baixa", [P20, P23], [(P23, 1), (P20, -1)]),
    ],
)
def test_pernas_pelo_desenho_do_instrumento(instrumento: str, series: list[SerieOpcao], esperado: list[object]):
    assert list(montar_pernas(instrumento, series)) == esperado  # type: ignore[arg-type]


@pytest.mark.parametrize(
    ("instrumento", "series", "trecho"),
    [
        ("call", [P20], "precisa de uma call"),
        ("venda_coberta", [P23], "precisa de uma call"),
        ("put_coberta", [C21], "precisa de uma put"),
        ("trava_alta", [C21, P23], "tipos diferentes"),
        ("trava_alta", [C21, _serie("PETRD22", "call", "22", vencimento=date(2012, 4, 16))], "vencimentos"),
        ("trava_baixa", [C21, _serie("PETRC99", "call", "21")], "strikes iguais"),
        ("trava_alta", [C21, _serie("VALEC22", "call", "22", objeto="VALE3")], "objetos diferentes"),
    ],
)
def test_pernas_fora_do_desenho_sao_recusadas(instrumento: str, series: list[SerieOpcao], trecho: str):
    motivo = montar_pernas(instrumento, series)  # type: ignore[arg-type]
    assert isinstance(motivo, str) and trecho in motivo


def test_perda_maxima_e_reserva_por_instrumento():
    premios = {C21.chave: D("1.00"), C22.chave: D("0.40"), P20.chave: D("0.70"), P23.chave: D("2.90")}

    def calc(instrumento: str, series: list[SerieOpcao]) -> tuple[Decimal, Decimal]:
        pernas = montar_pernas(instrumento, series)  # type: ignore[arg-type]
        assert not isinstance(pernas, str)
        return perda_maxima_unitaria(instrumento, pernas, premios), reserva_unitaria(instrumento, pernas)  # type: ignore[arg-type]

    assert calc("call", [C21]) == (D("1.00"), 0)  # o prêmio
    assert calc("trava_alta", [C21, C22]) == (D("0.60"), 0)  # débito 1,00 − 0,40
    assert calc("trava_baixa", [P23, P20]) == (D("2.20"), 0)  # débito 2,90 − 0,70
    assert calc("trava_baixa", [C21, C22]) == (D("0.40"), D(1))  # crédito 0,60: largura 1 − 0,60; reserva a largura
    assert calc("trava_alta", [P20, P23]) == (D("0.80"), D(3))  # crédito 2,20: largura 3 − 2,20
    assert calc("put_coberta", [P23]) == (D("20.10"), D(23))  # strike − prêmio; reserva o strike
    assert calc("venda_coberta", [C22]) == (0, 0)  # o risco é o das ações


def _estrutura(instrumento: str, pernas: list[tuple[SerieOpcao, int]], quantidade: int = 100, reserva: str = "0"):
    return Estrutura(
        id_tese=f"tese-{instrumento}",
        instrumento=instrumento,  # type: ignore[arg-type]
        objeto="PETR4",
        pernas=tuple(Perna(s, sinal, D("0.50")) for s, sinal in pernas),  # type: ignore[arg-type]
        quantidade=quantidade,
        aberta_em=T,
        conviccao=3,
        gatilhos=Gatilhos(),
        reserva_unitaria=D(reserva),
    )


def test_estrutura_fora_do_desenho_nao_existe():
    with pytest.raises(CoberturaQuebrada, match="fora do desenho"):
        _estrutura("venda_coberta", [(C22, 1)])  # call comprada não é venda coberta
    with pytest.raises(CoberturaQuebrada, match="fora do desenho"):
        _estrutura("trava_alta", [(C21, -1), (C22, 1)])  # sinais trocados
    with pytest.raises(CoberturaQuebrada, match="quantidade"):
        _estrutura("call", [(C21, 1)], quantidade=0)


def _conta_com_acoes(quantidade: int = 300) -> Conta:
    conta = Conta.nova(D("100000"))
    conta.comprar(
        "PETR4",
        quantidade,
        D("20.00"),
        D("0"),
        classe="acao",
        id_tese="acoes",
        aberta_em=T,
        conviccao=5,
        gatilhos=Gatilhos(),
    )
    return conta


def test_venda_coberta_trava_as_acoes():
    conta = _conta_com_acoes(300)
    conta.abrir_estrutura(_estrutura("venda_coberta", [(C22, -1)], quantidade=200), D("80.00"))
    assert (conta.acoes_cobertas("PETR4"), conta.acoes_livres("PETR4")) == (200, 100)
    with pytest.raises(PosicaoInsuficiente, match="cobrem venda coberta"):
        conta.vender("PETR4", 101, D("20.00"), D("0"))
    conta.vender("PETR4", 100, D("20.00"), D("0"))  # as livres saem
    verificar_cobertura(conta)
    with pytest.raises(PosicaoInsuficiente, match="ações livres"):
        conta.abrir_estrutura(replace(_estrutura("venda_coberta", [(C21, -1)]), id_tese="outra"), D("50.00"))


def test_venda_coberta_sem_acoes_e_recusada_na_conta():
    conta = Conta.nova(D("100000"))
    with pytest.raises(PosicaoInsuficiente):
        conta.abrir_estrutura(_estrutura("venda_coberta", [(C22, -1)]), D("40.00"))
    assert conta.estruturas == {}


def test_put_coberta_reserva_caixa_que_nao_paga_compras():
    conta = Conta.nova(D("10000"))
    put = _estrutura("put_coberta", [(P23, -1)], quantidade=400, reserva="23")
    conta.abrir_estrutura(put, D("1100.00"))
    assert conta.caixa == D("11100.00")
    assert (conta.caixa_reservado, conta.caixa_livre) == (D("9200"), D("1900.00"))
    with pytest.raises(CaixaInsuficiente, match="caixa livre"):
        conta.comprar(
            "VALE3",
            100,
            D("20.00"),
            D("0"),
            classe="acao",
            id_tese="v",
            aberta_em=T,
            conviccao=5,
            gatilhos=Gatilhos(),
        )
    verificar_cobertura(conta)
    conta.caixa = D("9000")  # quebrada por fora (o motor nunca deixa)
    with pytest.raises(CoberturaQuebrada, match="caixa reservado"):
        verificar_cobertura(conta)


def test_put_coberta_sem_caixa_para_a_reserva_e_recusada():
    conta = Conta.nova(D("5000"))
    with pytest.raises(CaixaInsuficiente):
        conta.abrir_estrutura(_estrutura("put_coberta", [(P23, -1)], quantidade=300, reserva="23"), D("800.00"))
    assert conta.estruturas == {} and conta.caixa == D("5000")


def test_valor_das_pernas_no_patrimonio_e_reducao():
    conta = Conta.nova(D("1000"))
    trava = _estrutura("trava_alta", [(C21, 1), (C22, -1)], quantidade=200)
    conta.abrir_estrutura(trava, D("-120.00"))
    precos = {C21.chave: D("1.10"), C22.chave: D("0.45")}
    assert conta.valor_posicoes(precos) == 200 * D("1.10") - 200 * D("0.45")
    assert conta.patrimonio(precos) == D("880.00") + D("130.00")
    conta.reduzir_estrutura(trava.id_tese, 100, D("65.00"))
    assert conta.estruturas[trava.id_tese].quantidade == 100
    conta.reduzir_estrutura(trava.id_tese, 100, D("65.00"))
    assert conta.estruturas == {}


def test_cobertura_quebrada_por_fora_e_detectada():
    conta = _conta_com_acoes(200)
    conta.abrir_estrutura(_estrutura("venda_coberta", [(C22, -1)], quantidade=200), D("80.00"))
    del conta.posicoes["PETR4"]  # quebrada por fora (o motor nunca deixa)
    with pytest.raises(CoberturaQuebrada, match="venda coberta de 200 PETR4 com 0"):
        verificar_cobertura(conta)


def test_quantidade_das_pernas_pela_razao_arredonda_para_baixo():
    assert quantidade_pela_razao(300, D(2)) == 600
    assert quantidade_pela_razao(300, D("0.142857142850")) == 42  # 7:1
    assert quantidade_pela_razao(1000, D("0.1")) == 100
