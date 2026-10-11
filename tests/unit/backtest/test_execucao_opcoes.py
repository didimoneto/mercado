"""Execução de opções no leilão (RF-05, RF-13): só com negócio em todas as pernas, slippage max(1 tick, k × prêmio)
por faixa de liquidez da série, taxa de opções, lote de 100, participação, caixa livre e ações livres."""

from __future__ import annotations

from decimal import Decimal

import pytest
from fixtures import mercado_brinquedo as b

from mercado.backtest.config import cfg_backtest_padrao
from mercado.backtest.conta import Conta
from mercado.backtest.estruturas import montar_pernas, reserva_unitaria
from mercado.backtest.execucao import NaoExecutada
from mercado.backtest.execucao_opcoes import abrir_estrutura, fechar_estrutura, k_slippage_opcao, preco_opcao
from mercado.backtest.ordens import Gatilhos
from mercado.backtest.risco import AberturaEstrutura
from mercado.regras.custos import custo, custos_vigentes

D = Decimal
P = b.PREGOES
CFG = cfg_backtest_padrao()


@pytest.mark.parametrize(
    ("abertura", "k", "lado", "esperado"),
    [
        ("0.86", "0.10", "compra", "0.95"),  # 0,946 → tick acima
        ("0.44", "0.10", "venda", "0.39"),  # 0,396 → tick abaixo
        ("0.05", "0.02", "compra", "0.06"),  # 2% de 0,05 < 1 tick: vale o tick
        ("0.01", "0.05", "venda", "0.01"),  # nunca abaixo de 1 tick
        ("2.00", "0.02", "venda", "1.96"),
    ],
)
def test_preco_com_slippage_de_opcao(abertura: str, k: str, lado: str, esperado: str):
    assert preco_opcao(D(abertura), D(k), lado) == D(esperado)  # type: ignore[arg-type]


def test_k_pela_faixa_de_volume_da_serie():
    faixas = CFG.opcoes.slippage
    assert k_slippage_opcao(D("5000000"), faixas) == D("0.02")
    assert k_slippage_opcao(D("100000"), faixas) == D("0.05")
    assert k_slippage_opcao(D("99999.99"), faixas) == D("0.10")


def _aceita(instrumento: str, tickers: list[str], decisao: int, quantidade: int, ativo: str = "PETR4"):
    visao = b.painel().em(P[decisao])
    series = [visao.serie_opcao(t) for t in tickers]
    assert all(s is not None for s in series)
    pernas = montar_pernas(instrumento, series)  # type: ignore[arg-type]
    assert not isinstance(pernas, str)
    ordem = b.ordem(ativo, P[decisao], instrumento=instrumento, series=tickers, id_tese=f"t-{instrumento}")
    return AberturaEstrutura(
        ordem,
        quantidade,
        pernas,
        tuple(D("1") for _ in pernas),
        reserva_unitaria(instrumento, pernas),  # type: ignore[arg-type]
    )


def _executar(aceita: AberturaEstrutura, conta: Conta, t: int):  # type: ignore[no-untyped-def]
    return abrir_estrutura(aceita, b.painel().em(P[t]), conta, CFG)


def test_compra_de_call_na_abertura_com_slippage_e_taxa_de_opcoes():
    conta = Conta.nova(D("100000"))
    execucoes = _executar(_aceita("call", ["PETRC21"], 5, 800), conta, 6)
    assert not isinstance(execucoes, NaoExecutada)
    (x,) = execucoes
    abertura = b.SERIE["PETRC21"].premio(6)  # 0,86; volume da série < R$ 100 mil: k = 10%
    assert (x.lado, x.ativo, x.quantidade, x.abertura, x.preco) == ("compra", "PETRC21", 800, abertura, D("0.95"))
    assert (x.classe, x.tipo_custo, x.custo) == (
        "opcao",
        "opcao",
        custo(P[6], "opcao", D("760.00"), tabela=custos_vigentes()),
    )
    assert x.resultado is None
    estrutura = conta.estruturas["t-call"]
    assert estrutura.quantidade == 800 and estrutura.pernas[0].premio_medio == (D("760.00") + x.custo) / 800
    assert conta.caixa == D("100000") - D("760.00") - x.custo


def test_opcao_sem_negocio_nao_executa():
    conta = Conta.nova(D("100000"))
    resultado = _executar(_aceita("call", ["PETRC21"], 4, 800), conta, 5)  # PETRC21 não negocia nos ímpares
    assert isinstance(resultado, NaoExecutada) and "PETRC21 sem negócio" in resultado.motivo
    assert conta.estruturas == {} and conta.caixa == D("100000")


def test_trava_so_executa_com_negocio_nas_duas_pernas():
    conta = Conta.nova(D("100000"))
    resultado = _executar(_aceita("trava_alta", ["PETRC21", "PETRC22"], 6, 500), conta, 7)
    assert isinstance(resultado, NaoExecutada) and "PETRC21" in resultado.motivo
    assert conta.estruturas == {}
    execucoes = _executar(_aceita("trava_alta", ["PETRC21", "PETRC22"], 7, 500), conta, 8)
    assert not isinstance(execucoes, NaoExecutada)
    assert [(x.ativo, x.lado, x.quantidade) for x in execucoes] == [
        ("PETRC21", "compra", 500),
        ("PETRC22", "venda", 500),
    ]


def test_participacao_corta_todas_as_pernas_igual():
    conta = Conta.nova(D("100000"))
    execucoes = _executar(_aceita("trava_baixa", ["PETRO23", "PETRO20"], 7, 2500), conta, 8)
    assert not isinstance(execucoes, NaoExecutada)
    assert {x.quantidade for x in execucoes} == {1000}  # 10% de 10.000 negociadas em cada série
    assert "participação" in (execucoes[0].motivo_parcial or "")


def test_caixa_livre_limita_em_lotes_de_100():
    conta = Conta.nova(D("500"))
    execucoes = _executar(_aceita("call", ["PETRC21"], 5, 1000), conta, 6)
    assert not isinstance(execucoes, NaoExecutada)
    (x,) = execucoes
    assert x.quantidade == 500 and "caixa livre" in (x.motivo_parcial or "")  # 500 × 0,95 = 475 + custo
    assert conta.caixa >= 0


def test_put_coberta_precisa_do_caixa_da_reserva():
    conta = Conta.nova(D("5000"))
    execucoes = _executar(_aceita("put_coberta", ["PETRO23"], 7, 1000), conta, 8)
    assert not isinstance(execucoes, NaoExecutada)
    (x,) = execucoes
    assert x.lado == "venda" and x.quantidade == 200  # 23 × 200 = 4.600 reservados (o prêmio recebido ajuda)
    assert conta.caixa_reservado == D("4600") and conta.caixa_livre >= 0


def test_venda_coberta_limitada_as_acoes_livres_e_sem_acoes_nao_executa():
    conta = Conta.nova(D("100000"))
    sem = _executar(_aceita("venda_coberta", ["PETRC22"], 7, 500), conta, 8)
    assert isinstance(sem, NaoExecutada) and "ações livres" in sem.motivo
    conta.comprar(
        "PETR4", 350, D("20"), D("0"), classe="acao", id_tese="a", aberta_em=P[1], conviccao=5, gatilhos=Gatilhos()
    )
    execucoes = _executar(_aceita("venda_coberta", ["PETRC22"], 7, 500), conta, 8)
    assert not isinstance(execucoes, NaoExecutada)
    assert execucoes[0].quantidade == 300 and conta.acoes_cobertas("PETR4") == 300


def test_encerramento_vende_a_comprada_recompra_a_vendida_com_resultado():
    conta = Conta.nova(D("100000"))
    abertas = _executar(_aceita("trava_alta", ["PETRC21", "PETRC22"], 7, 500), conta, 8)
    assert not isinstance(abertas, NaoExecutada)
    estrutura = conta.estruturas["t-trava_alta"]
    feitas = fechar_estrutura(estrutura, b.painel().em(P[10]), conta, CFG, "fechamento")
    assert not isinstance(feitas, str)
    venda, recompra = feitas
    assert (venda.ativo, venda.lado, recompra.ativo, recompra.lado) == ("PETRC21", "venda", "PETRC22", "compra")
    longa, curta = estrutura.pernas
    assert venda.resultado == venda.financeiro - venda.custo - 500 * longa.premio_medio
    assert recompra.resultado == 500 * curta.premio_medio - recompra.financeiro - recompra.custo
    assert venda.motivo_saida == recompra.motivo_saida == "fechamento"
    assert conta.estruturas == {}


def test_encerramento_sem_negocio_nao_executa_nada():
    conta = Conta.nova(D("100000"))
    _executar(_aceita("call", ["PETRC21"], 5, 500), conta, 6)
    estrutura = conta.estruturas["t-call"]
    motivo = fechar_estrutura(estrutura, b.painel().em(P[7]), conta, CFG, "stop")
    assert isinstance(motivo, str) and "PETRC21 sem negócio" in motivo
    assert conta.estruturas["t-call"] == estrutura
