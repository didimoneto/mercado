"""Opções no laço do motor: gatilhos de estrutura (pelo objeto e pelo prêmio), prazo e fechamento por Ordem que
esperam haver negócio, exercício antecipado na data-com, deslistagem e desdobramento do objeto, marcação das pernas
no patrimônio e a invariante de cobertura conferida em todo pregão."""

from __future__ import annotations

from decimal import Decimal

import polars as pl
import pytest
from fixtures import mercado_brinquedo as b

from mercado.backtest import motor as motor_mod
from mercado.backtest.config import cfg_backtest_padrao
from mercado.backtest.conta import Conta
from mercado.backtest.estruturas import Estrutura, Perna
from mercado.backtest.marcacao import marcar
from mercado.backtest.motor import Motor
from mercado.backtest.ordens import Gatilhos

D = Decimal
P = b.PREGOES
CFG = cfg_backtest_padrao()


def _rodar(ordens, quadros=None, fim=None):  # type: ignore[no-untyped-def]
    painel = b.painel(quadros) if fim is None else b.painel(quadros, fim=fim)
    return Motor.novo(painel, CFG).rodar(ordens)


def _call(d: int, serie: str = "PETRC21", **campos):  # type: ignore[no-untyped-def]
    padrao = {"stop": D("19.00"), "id_tese": "c"}
    return b.ordem("PETR4", P[d], instrumento="call", series=[serie], **{**padrao, **campos})


def _eventos(resultado, tipo: str, id_tese: str = "c"):  # type: ignore[no-untyped-def]
    return [(P.index(e.data), e.detalhe) for e in resultado.eventos if e.tipo == tipo and e.id_tese == id_tese]


def _opcoes(resultado, id_tese: str = "c"):  # type: ignore[no-untyped-def]
    return [x for x in resultado.execucoes if x.id_tese == id_tese and x.classe == "opcao"]


def test_gatilho_pelo_objeto_agenda_o_encerramento_que_espera_haver_negocio():
    # Entra no 6 (PETRC21 negocia nos pares); a mínima de PETR4 no 6 (20,10) toca o stop 20,15: encerramento
    # agendado; no 7 a série não negocia (adiado) e no 8 vende.
    resultado = _rodar([_call(5, stop=D("20.15"))])
    assert [i for i, _ in _eventos(resultado, "gatilho")] == [6]
    assert [i for i, _ in _eventos(resultado, "saida_agendada")] == [6]
    assert [(i, "PETRC21 sem negócio" in d) for i, d in _eventos(resultado, "saida_adiada")] == [(7, True)]
    compra, venda = _opcoes(resultado)
    assert (P.index(venda.data), venda.lado, venda.motivo_saida) == (8, "venda", "stop")
    assert venda.resultado == venda.financeiro - venda.custo - compra.financeiro - compra.custo
    assert resultado.conta.estruturas == {}


def test_alvo_pelo_premio():
    # PETRC22: 0,40 + 0,008·i; máxima = prêmio + 0,05 alcança o alvo 0,60 no pregão 19; sai no leilão do 20.
    ordem = _call(5, "PETRC22", stop=D("0.30"), alvo=D("0.60"), referencia_gatilho="premio")
    resultado = _rodar([ordem])
    assert [(i, d.startswith("alvo pelo premio")) for i, d in _eventos(resultado, "gatilho")] == [(19, True)]
    _, venda = _opcoes(resultado)
    assert (P.index(venda.data), venda.motivo_saida) == (20, "alvo")


def test_prazo_da_estrutura():
    resultado = _rodar([_call(5, "PETRC22", prazo_pregoes=3)])  # entra no 6: pregões 6, 7, 8 → sai no 9
    assert [i for i, _ in _eventos(resultado, "prazo_vencido")] == [8]
    _, venda = _opcoes(resultado)
    assert (P.index(venda.data), venda.motivo_saida) == (9, "prazo")


def test_fechamento_por_ordem_sem_negocio_fica_agendado_ate_haver():
    fechar = b.ordem("PETR4", P[8], instrumento="call", acao="fechar", id_tese="c")
    resultado = _rodar([_call(5), fechar])  # executaria no 9 (ímpar): agenda; vende no 10
    assert [i for i, _ in _eventos(resultado, "saida_agendada")] == [9]
    _, venda = _opcoes(resultado)
    assert (P.index(venda.data), venda.motivo_saida, venda.ordem) == (10, "fechamento", fechar)


def _com_provento_petr4(evento: b.EventoBrinquedo) -> dict[str, pl.DataFrame]:
    quadros = b.quadros()
    linha = b._quadro("proventos", [b._linha_provento("PETR4", evento)])
    quadros["proventos"] = pl.concat([quadros["proventos"], linha])
    return quadros


def test_exercicio_antecipado_na_data_com_tira_o_direito_ao_dividendo():
    # Dividendo de 0,50 com data-com no 40: PETR4 a 22,00, PETRC21 negocia a 1,20 (extrínseco 0,20 < 0,50).
    quadros = _com_provento_petr4(
        b.EventoBrinquedo("dividendo", aprovacao=20, data_com=40, pagamento=45, valor=D("0.50"))
    )
    ordens = [
        b.ordem("PETR4", P[2], stop=D("19.00"), id_tese="acoes"),
        b.ordem("PETR4", P[9], instrumento="venda_coberta", series=["PETRC21"], stop=D("19.00"), id_tese="vc"),
    ]
    resultado = _rodar(ordens, quadros)
    (fato,) = [f for f in resultado.fatos_opcoes if f.estrutura.id_tese == "vc"]
    assert fato.tipo == "exercicio_antecipado"
    venda = next(x for x in resultado.execucoes if x.motivo_saida == "exercicio_antecipado" and x.ativo == "PETR4")
    assert (P.index(venda.data), venda.preco, venda.quantidade) == (40, D("21.00"), fato.estrutura.quantidade)
    direito = [e for e in resultado.eventos if e.tipo == "provento_direito" and e.ativo == "PETR4"]
    restante = resultado.conta.posicoes["PETR4"].quantidade
    assert f"× {restante} " in direito[0].detalhe  # só as ações que sobraram na data-com têm direito


def test_dividendo_menor_que_o_extrinseco_nao_exerce():
    quadros = _com_provento_petr4(b.EventoBrinquedo("dividendo", aprovacao=20, data_com=40, valor=D("0.10")))
    ordens = [
        b.ordem("PETR4", P[2], stop=D("19.00"), id_tese="acoes"),
        b.ordem("PETR4", P[9], instrumento="venda_coberta", series=["PETRC21"], stop=D("19.00"), id_tese="vc"),
    ]
    resultado = _rodar(ordens, quadros)
    assert [f.tipo for f in resultado.fatos_opcoes] == ["vencimento"]


def test_deslistagem_do_objeto_liquida_as_estruturas_dele():
    quadros = b.quadros()
    sem = (pl.col("ticker") == "PETR4") & (pl.col("data") >= P[20])
    quadros["precos"] = quadros["precos"].filter(~sem)  # PETR4 para de negociar depois do 19
    resultado = _rodar([_call(5, "PETRC22")], quadros)
    (fato,) = resultado.fatos_opcoes
    assert fato.tipo == "liquidacao_opcoes" and fato.fechamento_objeto == b.fechamento("PETR4", 19)
    (_, x) = _opcoes(resultado)
    assert (x.motivo_saida, x.preco, x.custo) == ("po", 0, 0)  # strike 22 contra 20,95: fora do dinheiro
    assert [e.tipo for e in resultado.eventos if e.tipo == "liquidacao_opcoes"] == ["liquidacao_opcoes"]


def test_desdobramento_do_objeto_multiplica_as_pernas_e_mantem_a_cobertura():
    quadros = _com_provento_petr4(b.EventoBrinquedo("desdobramento", aprovacao=20, data_com=30, fator=D("2")))
    ordens = [
        b.ordem("PETR4", P[2], stop=D("19.00"), id_tese="acoes"),  # 909 ações
        b.ordem("PETR4", P[4], instrumento="venda_coberta", series=["PETRC22"], stop=D("19.00"), id_tese="vc"),
    ]
    motor = Motor.novo(b.painel(quadros), CFG)
    for t in P[:32]:
        motor.processar_ate_fechamento(t)
        motor.receber_ordens(t, [o for o in ordens if o.data_decisao == t])
    estrutura = motor.conta.estruturas["vc"]
    assert estrutura.quantidade == 2 * 900 and motor.conta.acoes_cobertas("PETR4") == 1800
    assert motor.conta.posicoes["PETR4"].quantidade == 1818 and motor.conta.acoes_livres("PETR4") == 18
    assert [e.tipo for e in motor.eventos if e.id_tese == "vc" and e.tipo == "estrutura_ajustada"]


def test_pernas_marcadas_entram_no_patrimonio():
    resultado = _rodar([_call(5)], fim=P[9])
    dia = resultado.patrimonio[-1]  # pregão 9: PETRC21 sem negócio, marcada pelo modelo
    painel = b.painel()
    for t in P[:9]:
        painel.em(t)
    visao = painel.em(P[9])
    (estrutura,) = resultado.conta.estruturas.values()
    preco = marcar(estrutura.pernas[0].serie, visao, CFG.opcoes).preco
    assert dia.valor_posicoes == estrutura.quantidade * preco
    assert dia.patrimonio == dia.caixa + dia.valor_posicoes
    assert resultado.marcacoes_por_modelo == 2  # pregões 7 e 9


def test_invariante_de_cobertura_conferida_em_todo_pregao(monkeypatch: pytest.MonkeyPatch):
    chamadas = []
    original = motor_mod.verificar_cobertura

    def espiao(conta):  # type: ignore[no-untyped-def]
        chamadas.append(dict(conta.estruturas))
        original(conta)

    monkeypatch.setattr(motor_mod, "verificar_cobertura", espiao)
    _rodar(b.ordens_opcoes())
    assert len(chamadas) == len(P)
    assert any(len(c) == 6 for c in chamadas)  # as seis estruturas abertas ao mesmo tempo


def test_fechar_com_encerramento_ja_agendado_fica_registrado_como_nao_executado():
    # Gatilho no 6 agenda o encerramento; o `fechar` decidido no mesmo 6 não executa no 7 e fica na trilha.
    fechar = b.ordem("PETR4", P[6], instrumento="call", acao="fechar", id_tese="c")
    resultado = _rodar([_call(5, stop=D("20.15")), fechar])
    (nao,) = resultado.nao_executadas
    assert (nao.ordem, P.index(nao.data)) == (fechar, 7)
    assert "já há encerramento da estrutura agendado por stop" in nao.motivo
    _, venda = _opcoes(resultado)
    assert (P.index(venda.data), venda.motivo_saida) == (8, "stop")


def _trava_de_credito(d: int, **campos):  # type: ignore[no-untyped-def]
    # Trava de alta com puts (compra PETRO20, vende PETRO23): custo de recompra = 2,20 − 0,03·i, cai com a alta.
    padrao = {"stop": D("2.10"), "referencia_gatilho": "premio", "id_tese": "tc"}
    ordem = b.ordem("PETR4", P[d], instrumento="trava_alta", series=["PETRO23", "PETRO20"], **{**padrao, **campos})
    return ordem


def test_trava_de_credito_pelo_premio_dispara_o_alvo_pela_queda_do_custo_de_recompra():
    # Recompra 1,81 no 13 e 1,78 no 14: o alvo 1,80 é alcançado na abertura do 14; encerra no leilão do 15.
    resultado = _rodar([_trava_de_credito(5, alvo=D("1.80"))])
    assert _eventos(resultado, "gatilho", "tc") == [(14, "alvo pelo premio atingido na abertura (gap) a 1.78")]
    saidas = [x for x in _opcoes(resultado, "tc") if x.motivo_saida is not None]
    assert {(P.index(x.data), x.motivo_saida) for x in saidas} == {(15, "alvo")} and len(saidas) == 2
    assert "tc" not in resultado.conta.estruturas


def test_ajuste_do_stop_da_trava_de_credito_pelo_premio():
    # Recompra 1,96 no pregão 8: o stop 2,00 (acima) é aceito; 1,90 (abaixo) é recusado.
    ajustar = {"acao": "ajustar", "series": [], "id_tese": "tc", "instrumento": "trava_alta"}
    aceito = b.ordem("PETR4", P[8], stop=D("2.00"), referencia_gatilho="premio", **ajustar)
    recusado = b.ordem("PETR4", P[9], stop=D("1.90"), referencia_gatilho="premio", **ajustar)
    resultado = _rodar([_trava_de_credito(5), aceito, recusado])
    assert [(i, d.startswith("stop 2.00,")) for i, d in _eventos(resultado, "ajuste_gatilhos", "tc")] == [(8, True)]
    (recusa,) = _eventos(resultado, "ordem_recusada", "tc")
    assert recusa[0] == 9 and "não fica acima do preço de referência 1.93" in recusa[1]
    assert _eventos(resultado, "gatilho", "tc") == []  # a recompra só cai: o stop 2,00 nunca é tocado


def _conta_coberta(stop: Decimal, acoes: int = 900) -> Conta:
    """`acoes` PETR4 (stop dado), 900 delas cobertas por uma venda coberta de 900 PETRC22, abertas no pregão 0."""
    conta = Conta.nova(D("100000"))
    conta.comprar(
        "PETR4", acoes, D("20.00"), D("0"), classe="acao", id_tese="acoes", aberta_em=P[0], conviccao=5,
        gatilhos=Gatilhos(stop=stop),
    )  # fmt: skip
    serie = b.painel().em(P[0]).serie_opcao("PETRC22")
    assert serie is not None
    vc = Estrutura("vc", "venda_coberta", "PETR4", (Perna(serie, -1, D("0.40")),), 900, P[0], 5)
    conta.abrir_estrutura(vc, D("360"))
    return conta


def test_gatilho_de_acoes_cobertas_agenda_a_saida_que_espera_a_cobertura_acabar():
    # Stop 25 acima do preço: dispara na abertura do 1, mas as 900 ações cobrem a venda coberta. A saída fica agendada
    # (não some da trilha), adiada a cada pregão enquanto coberta; o `fechar` da venda coberta (decidido no 3,
    # recompra no leilão do 4, depois das saídas) libera as ações e o stop, ainda atingido no 4, vende as 900.
    fechar = b.ordem("PETR4", P[3], instrumento="venda_coberta", acao="fechar", id_tese="vc")
    motor = Motor.novo(b.painel(), CFG, _conta_coberta(D("25.00")), capital_inicial=D("100000"))
    resultado = motor.rodar([fechar], inicio=P[1], fim=P[6])
    assert [i for i, _ in _eventos(resultado, "gatilho", "acoes")] == [1, 4]
    ((dia, detalhe),) = _eventos(resultado, "saida_agendada", "acoes")
    assert dia == 1 and "900 ações cobrem venda coberta" in detalhe
    adiadas = _eventos(resultado, "saida_adiada", "acoes")
    assert [i for i, _ in adiadas] == [2, 3, 4] and all("cobrem venda coberta" in d for _, d in adiadas)
    (venda,) = [x for x in resultado.execucoes if x.ativo == "PETR4"]
    assert (P.index(venda.data), venda.quantidade, venda.motivo_saida) == (4, 900, "stop")
    assert "PETR4" not in resultado.conta.posicoes and resultado.conta.estruturas == {}


def test_gatilho_de_posicao_parcialmente_coberta_vende_as_livres_e_agenda_as_cobertas():
    # 1800 PETR4, 900 cobertas; o stop 19,87 só é tocado no 1: as 900 livres saem pelo stop no pregão e as 900
    # cobertas ficam com a saída agendada (não se perdem), adiada a cada pregão enquanto cobertas.
    motor = Motor.novo(b.painel(), CFG, _conta_coberta(D("19.87"), acoes=1800), capital_inicial=D("100000"))
    resultado = motor.rodar([], inicio=P[1], fim=P[5])
    assert [i for i, _ in _eventos(resultado, "gatilho", "acoes")] == [1]
    (venda,) = [x for x in resultado.execucoes if x.ativo == "PETR4"]
    assert (P.index(venda.data), venda.quantidade, venda.motivo_saida) == (1, 900, "stop")
    ((dia, detalhe),) = _eventos(resultado, "saida_agendada", "acoes")
    assert dia == 1 and "900 sem execução" in detalhe and "900 ações cobrem venda coberta" in detalhe
    adiadas = _eventos(resultado, "saida_adiada", "acoes")
    assert [i for i, _ in adiadas] == [2, 3, 4, 5, 5]  # o último: fim da Rodada
    assert all("cobrem venda coberta" in d for _, d in adiadas[:-1])
    assert resultado.conta.posicoes["PETR4"].quantidade == 900


def test_prazo_de_acoes_cobertas_agenda_a_saida_em_vez_de_se_calar():
    conta = _conta_coberta(D("15.00"))
    conta.ajustar_gatilhos("PETR4", Gatilhos(stop=D("15.00"), prazo_pregoes=2))
    resultado = Motor.novo(b.painel(), CFG, conta, capital_inicial=D("100000")).rodar([], inicio=P[1], fim=P[3])
    assert [i for i, _ in _eventos(resultado, "prazo_vencido", "acoes")] == [1]  # pregões 0 e 1
    assert [i for i, _ in _eventos(resultado, "saida_adiada", "acoes")] == [2, 3, 3]  # o último: fim da Rodada
    assert resultado.conta.posicoes["PETR4"].quantidade == 900
