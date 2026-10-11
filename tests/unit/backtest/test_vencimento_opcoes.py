"""Vencimento e exercício das estruturas (RF-14, RF-15): exercício ≥ R$ 0,01 ITM ou pó pela regra da época (pré e
pós mai/2021), entrega do objeto ao strike com custo de exercício e prêmio no custo/preço, liquidação pelo intrínseco
quando falta caixa ou ações (e nas travas), put coberta sem caixa (liquidação registrada) e exercício antecipado."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date
from decimal import Decimal

import pytest
from fixtures import mercado_brinquedo as b

from mercado.backtest import exercicio as ex
from mercado.backtest.config import cfg_backtest_padrao
from mercado.backtest.conta import CaixaInsuficiente, Conta
from mercado.backtest.estruturas import Estrutura, Perna, montar_pernas
from mercado.backtest.ordens import Gatilhos
from mercado.backtest.painel import Barra, SerieOpcao
from mercado.regras.custos import custo

CFG = cfg_backtest_padrao()
CUSTOS = CFG.custos()
D = Decimal
P = b.PREGOES
V = b.PREGAO_VENCIMENTO  # 53: PETR4 fecha a 22,65
PM = D("0.50")  # prêmio médio de cada perna nos testes


def _serie(ticker: str) -> SerieOpcao:
    serie = b.painel().em(P[10]).serie_opcao(ticker)
    assert serie is not None
    return serie


def _estrutura(instrumento: str, tickers: list[str], q: int = 300, *, series: list[SerieOpcao] | None = None):
    pernas = montar_pernas(instrumento, series or [_serie(t) for t in tickers])  # type: ignore[arg-type]
    assert not isinstance(pernas, str)
    reserva = {"put_coberta": pernas[0][0].strike}.get(instrumento, D(0))
    if instrumento in ("trava_alta", "trava_baixa") and (instrumento, pernas[0][0].tipo) in (
        ("trava_alta", "put"),
        ("trava_baixa", "call"),
    ):
        reserva = abs(pernas[0][0].strike - pernas[1][0].strike)
    return Estrutura(
        id_tese=f"t-{instrumento}",
        instrumento=instrumento,  # type: ignore[arg-type]
        objeto="PETR4",
        pernas=tuple(Perna(s, sinal, PM) for s, sinal in pernas),
        quantidade=q,
        aberta_em=P[10],
        conviccao=3,
        reserva_unitaria=reserva,
    )


def _conta(caixa: str = "100000", acoes: int = 0) -> Conta:
    conta = Conta.nova(D(caixa))
    if acoes:
        conta.comprar(
            "PETR4",
            acoes,
            D("20.00"),
            D("0"),
            classe="acao",
            id_tese="acoes",
            aberta_em=P[1],
            conviccao=5,
            gatilhos=Gatilhos(),
        )
    return conta


def _vencer(conta: Conta, e: Estrutura, t: int = V) -> ex.FatoOpcao:
    conta.abrir_estrutura(e, D(0))
    return ex.vencer(e, b.painel().em(P[t]), conta, CFG)


def test_call_comprada_itm_compra_o_objeto_ao_strike_com_o_premio_no_custo():
    conta = _conta()
    fato = _vencer(conta, _estrutura("call", ["PETRC21"]))
    perna, entrega = fato.execucoes
    assert (perna.ativo, perna.lado, perna.preco, perna.resultado, perna.motivo_saida) == (
        "PETRC21",
        "venda",
        0,
        0,
        "exercicio",
    )
    taxa = custo(P[V], "exercicio", D("6300.00"), tabela=CUSTOS)
    assert (entrega.ativo, entrega.lado, entrega.preco, entrega.tipo_custo, entrega.custo) == (
        "PETR4",
        "compra",
        D("21.00"),
        "exercicio",
        taxa,
    )
    posicao = conta.posicoes["PETR4"]
    assert posicao.quantidade == 300
    assert posicao.custo_medio == (D("6300.00") + taxa + 300 * PM) / 300  # prêmio pago soma ao custo
    assert conta.caixa == D("100000") - D("6300.00") - taxa
    assert fato.desfechos[0][2] == "exercicio" and fato.desfechos[0][1].automatico is False  # 2012: manual


def test_exercicio_cobra_pela_tabela_de_custos_da_configuracao():
    """O custo do exercício vem da configuração da Rodada (custos +50% da sensibilidade), não de estado ambiente."""
    conta = _conta()
    conta.abrir_estrutura(e := _estrutura("call", ["PETRC21"]), D(0))
    execucao = CFG.execucao.model_copy(update={"multiplicador_custos": D("1.5")})
    cfg_caro = CFG.model_copy(update={"execucao": execucao})
    caro = cfg_caro.custos()
    _, entrega = ex.vencer(e, b.painel().em(P[V]), conta, cfg_caro).execucoes
    assert entrega.custo == custo(P[V], "exercicio", D("6300.00"), tabela=caro)
    assert entrega.custo > custo(P[V], "exercicio", D("6300.00"), tabela=CUSTOS)


def test_call_comprada_sem_caixa_e_liquidada_pelo_intrinseco():
    conta = _conta("1000")
    fato = _vencer(conta, _estrutura("call", ["PETRC21"]))
    (x,) = fato.execucoes
    assert (x.preco, x.tipo_custo, x.motivo_saida) == (D("1.65"), "opcao", "exercicio")
    assert x.resultado == D("495.00") - x.custo - 300 * PM
    assert fato.desfechos[0][2] == "liquidada" and "não paga o exercício" in fato.detalhe
    assert "PETR4" not in conta.posicoes and conta.caixa == D("1000") + D("495.00") - x.custo


def test_put_comprada_fora_do_dinheiro_vira_po():
    conta = _conta()
    fato = _vencer(conta, _estrutura("put", ["PETRO19"]))
    (x,) = fato.execucoes
    assert (x.preco, x.financeiro, x.custo, x.motivo_saida, x.resultado) == (0, 0, 0, "po", -300 * PM)
    assert conta.estruturas == {} and conta.caixa == D("100000")


def test_put_comprada_itm_com_acoes_vende_ao_strike_e_sem_acoes_liquida():
    conta = _conta(acoes=300)
    fato = _vencer(conta, _estrutura("put", ["PETRO23"]))
    perna, venda = fato.execucoes
    taxa = custo(P[V], "exercicio", D("6900.00"), tabela=CUSTOS)
    assert (venda.lado, venda.preco, venda.motivo_saida, venda.custo) == ("venda", D("23.00"), "exercicio", taxa)
    assert venda.resultado == D("6900.00") - taxa - 300 * D("20.00") - 300 * PM  # prêmio pago sai do preço
    assert "PETR4" not in conta.posicoes
    sem_acoes = _conta()
    fato = _vencer(sem_acoes, _estrutura("put", ["PETRO23"]))
    (x,) = fato.execucoes
    assert (x.preco, fato.desfechos[0][2]) == (D("0.35"), "liquidada")  # nunca venda a descoberto


def test_venda_coberta_exercida_entrega_as_acoes_cobertas_com_o_premio_no_preco():
    conta = _conta(acoes=300)
    fato = _vencer(conta, _estrutura("venda_coberta", ["PETRC22"]))
    perna, venda = fato.execucoes
    assert (perna.lado, perna.resultado, perna.motivo_saida) == ("compra", 0, "exercicio")
    taxa = custo(P[V], "exercicio", D("6600.00"), tabela=CUSTOS)
    assert venda.resultado == D("6600.00") - taxa - 300 * D("20.00") + 300 * PM  # prêmio recebido soma ao preço
    assert venda.id_tese == "t-venda_coberta" and "PETR4" not in conta.posicoes
    assert conta.acoes_cobertas("PETR4") == 0


def test_venda_coberta_fora_do_dinheiro_vira_po_com_o_ganho_do_premio():
    conta = _conta(acoes=300)
    serie = _serie("PETRC22")
    antes = SerieOpcao("PETRC22", P[30], serie.objeto, serie.tipo, serie.estilo, serie.strike)  # PETR4 a 21,50 no 30
    fato = _vencer(conta, _estrutura("venda_coberta", [], series=[antes]), t=30)
    (x,) = fato.execucoes
    assert (x.lado, x.preco, x.motivo_saida, x.resultado) == ("compra", 0, "po", 300 * PM)
    assert conta.posicoes["PETR4"].quantidade == 300 and conta.acoes_livres("PETR4") == 300


def test_put_coberta_exercida_compra_com_o_caixa_reservado():
    conta = _conta("10000")
    fato = _vencer(conta, _estrutura("put_coberta", ["PETRO23"]))
    _, compra = fato.execucoes
    taxa = custo(P[V], "exercicio", D("6900.00"), tabela=CUSTOS)
    assert (compra.lado, compra.preco, compra.custo) == ("compra", D("23.00"), taxa)
    assert conta.posicoes["PETR4"].custo_medio == (D("6900.00") + taxa - 300 * PM) / 300  # prêmio recebido abate
    assert conta.caixa == D("10000") - D("6900.00") - taxa and conta.caixa_reservado == 0


def test_put_coberta_sem_caixa_para_o_exercicio_e_liquidada_e_registrada():
    conta = _conta("10000")
    e = _estrutura("put_coberta", ["PETRO23"])
    conta.abrir_estrutura(e, D(0))
    conta.caixa = D("2000")  # invariante quebrada por fora: o motor nunca deixa
    fato = ex.vencer(e, b.painel().em(P[V]), conta, CFG)
    (x,) = fato.execucoes
    assert (x.lado, x.preco, fato.desfechos[0][2]) == ("compra", D("0.35"), "liquidada")
    assert "caixa livre com a reserva" in fato.detalhe and "PETR4" not in conta.posicoes
    sem_nada = _conta("10000")
    conta_e = _estrutura("put_coberta", ["PETRO23"])
    sem_nada.abrir_estrutura(conta_e, D(0))
    sem_nada.caixa = D("50")
    with pytest.raises(CaixaInsuficiente):
        ex.vencer(conta_e, b.painel().em(P[V]), sem_nada, CFG)
    assert "t-put_coberta" in sem_nada.estruturas  # nada pela metade


def test_travas_liquidam_as_duas_pernas_pelo_intrinseco():
    conta = _conta()
    fato = _vencer(conta, _estrutura("trava_alta", ["PETRC21", "PETRC22"]))
    longa, curta = fato.execucoes
    assert (longa.lado, longa.preco, curta.lado, curta.preco) == ("venda", D("1.65"), "compra", D("0.65"))
    assert conta.caixa == D("100000") + D("495.00") - longa.custo - D("195.00") - curta.custo
    conta = _conta()
    fato = _vencer(conta, _estrutura("trava_baixa", ["PETRO23", "PETRO20"]))
    longa, curta = fato.execucoes
    assert (longa.preco, longa.motivo_saida, curta.preco, curta.motivo_saida) == (D("0.35"), "exercicio", 0, "po")
    assert [d for _, _, d in fato.desfechos] == ["liquidada", "po"]


def test_trava_de_credito_paga_a_diferenca_com_a_reserva():
    conta = _conta("1000")
    fato = _vencer(conta, _estrutura("trava_baixa", ["PETRC21", "PETRC22"]))  # vende 21, compra 22: crédito
    curta, longa = sorted(fato.execucoes, key=lambda x: x.lado)
    assert conta.caixa == D("1000") - (D("495.00") + curta.custo) + (D("195.00") - longa.custo)
    assert conta.caixa_reservado == 0


@dataclass
class _VisaoFalsa:
    """Só o que `vencer` lê: o fechamento do objeto até o vencimento e a série (sem linha nova)."""

    t: date
    fechamento: Decimal

    def ultima_barra(self, ticker: str, ate: date | None = None) -> Barra:
        f = self.fechamento
        return Barra(self.t, f, f, f, f, 10, 100, f * 100, "acao", self.t)

    def opcao(self, chave: str) -> None:
        return None


@pytest.mark.parametrize(
    ("vencimento", "automatico"),
    [(date(2021, 4, 19), False), (date(2021, 5, 21), True)],  # 3ª segunda (manual) e 3ª sexta (automático)
)
@pytest.mark.parametrize(("fechamento", "desfecho"), [("21.01", "exercicio"), ("21.005", "po"), ("20.50", "po")])
def test_exercicio_pela_regra_da_epoca(vencimento: date, automatico: bool, fechamento: str, desfecho: str):
    serie = SerieOpcao("PETRD21", vencimento, "PETR4", "call", "americana", D("21.00"))
    e = Estrutura("t", "call", "PETR4", (Perna(serie, 1, PM),), 100, date(2021, 3, 1), 3)
    conta = _conta()
    conta.abrir_estrutura(e, D(0))
    fato = ex.vencer(e, _VisaoFalsa(vencimento, D(fechamento)), conta, CFG)  # type: ignore[arg-type]
    (_, decisao, obtido) = fato.desfechos[0]
    assert obtido == desfecho and decisao.automatico is automatico


def _venda_coberta_c21(conta: Conta) -> Estrutura:
    e = _estrutura("venda_coberta", ["PETRC21"])
    conta.abrir_estrutura(e, D(0))
    return e


def test_exercicio_antecipado_quando_o_dividendo_supera_o_extrinseco():
    cfg = cfg_backtest_padrao()
    conta = _conta(acoes=300)
    e = _venda_coberta_c21(conta)
    visao = b.painel().em(P[40])  # PETR4 22,00; PETRC21 negocia a 1,20: extrínseco 0,20
    assert ex.exercer_antecipado(e, visao, conta, cfg, D("0.20")) is None  # igual não exerce
    fato = ex.exercer_antecipado(e, visao, conta, cfg, D("0.50"))
    assert fato is not None and fato.tipo == "exercicio_antecipado"
    _, venda = fato.execucoes
    assert (venda.preco, venda.motivo_saida) == (D("21.00"), "exercicio_antecipado")
    assert "PETR4" not in conta.posicoes and conta.estruturas == {}
    assert "extrínseco 0.20" in fato.detalhe


def test_exercicio_antecipado_nao_vale_para_europeia_nem_fora_do_dinheiro():
    cfg = cfg_backtest_padrao()
    conta = _conta(acoes=300)
    serie = _serie("PETRC21")
    europeia = SerieOpcao("PETRC2E", serie.vencimento, "PETR4", "call", "europeia", serie.strike)
    e = Estrutura("eu", "venda_coberta", "PETR4", (Perna(europeia, -1, PM),), 300, P[10], 3)
    conta.abrir_estrutura(e, D(0))
    assert ex.exercer_antecipado(e, b.painel().em(P[40]), conta, cfg, D("5.00")) is None
    conta = _conta(acoes=300)
    e = _venda_coberta_c21(conta)
    assert ex.exercer_antecipado(e, b.painel().em(P[10]), conta, cfg, D("5.00")) is None  # PETR4 a 20,50 < 21


def test_strike_com_10_casas_no_limiar_decide_uma_vez_desfecho_motivo_e_preco():
    # Strike ajustado 21,0049999999 vai ao centavo (meio para cima) antes da decisão: 21,00, intrínseco 0,01 a 21,01.
    # Antes, a decisão via 0,0050000001 (pó) e o preço da perna saía a 0,01 com motivo "exercicio".
    vencimento = date(2021, 5, 21)
    baixa = SerieOpcao("PETRE21", vencimento, "PETR4", "call", "americana", D("21.0049999999"))
    alta = SerieOpcao("PETRE22", vencimento, "PETR4", "call", "americana", D("22.00"))
    e = Estrutura("t", "trava_alta", "PETR4", (Perna(baixa, 1, PM), Perna(alta, -1, PM)), 100, date(2021, 3, 1), 3)
    conta = _conta()
    conta.abrir_estrutura(e, D(0))
    fato = ex.vencer(e, _VisaoFalsa(vencimento, D("21.01")), conta, CFG)  # type: ignore[arg-type]
    assert [(d, decisao.intrinseco) for _, decisao, d in fato.desfechos] == [("liquidada", D("0.01")), ("po", 0)]
    longa, curta = fato.execucoes
    assert (longa.preco, longa.motivo_saida, curta.preco, curta.motivo_saida) == (D("0.01"), "exercicio", 0, "po")


def test_exercicio_tira_a_estrutura_da_conta_na_mesma_operacao():
    conta = _conta()
    e = _estrutura("call", ["PETRC21"])
    conta.abrir_estrutura(e, D(0))
    fato = ex.vencer(e, b.painel().em(P[V]), conta, CFG)
    assert [d for _, _, d in fato.desfechos] == ["exercicio"]
    assert conta.estruturas == {} and conta.posicoes["PETR4"].quantidade == 300
