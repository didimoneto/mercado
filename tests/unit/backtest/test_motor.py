"""Motor: ordem fixa dos 10 passos, as duas fases do pregão, fila de Ordens, CDI e registro de eventos."""

from __future__ import annotations

import copy
import logging
from datetime import date
from decimal import Decimal

import polars as pl
import pytest
from fixtures import mercado_brinquedo as b
from fixtures.mercado_brinquedo import esperado as e

from mercado.backtest.config import cfg_backtest_padrao
from mercado.backtest.conta import Conta, DebitoIR, Posicao, ao_centavo
from mercado.backtest.execucao import maximo_pelo_caixa
from mercado.backtest.motor import PASSOS, Motor
from mercado.backtest.ordens import Gatilhos
from mercado.backtest.painel import PainelPIT
from mercado.regras.calendario import Calendario, Feriados

D = Decimal
P = b.PREGOES
CFG = cfg_backtest_padrao()


def test_passos_na_ordem_da_techspec(monkeypatch: pytest.MonkeyPatch):
    assert PASSOS == (
        "painel",
        "eventos_corporativos",
        "execucao",
        "gatilhos",
        "proventos_e_cdi",
        "vencimentos",
        "prazos",
        "marcacao",
        "ir",
        "ordens",
    )
    assert [p.__name__ for p in Motor.PASSOS_ATE_FECHAMENTO] == [f"_passo_{nome}" for nome in PASSOS[:-1]]
    assert PASSOS[-1] == Motor._passo_ordens.__name__.removeprefix("_passo_")
    trilha: list[tuple[date, str]] = []

    def espiao(nome, original):  # type: ignore[no-untyped-def]
        def passo(motor, t, *args):  # type: ignore[no-untyped-def]
            trilha.append((t, nome))
            return original(motor, t, *args)

        return passo

    ate_fechamento = zip(PASSOS[:-1], Motor.PASSOS_ATE_FECHAMENTO, strict=True)
    monkeypatch.setattr(Motor, "PASSOS_ATE_FECHAMENTO", tuple(espiao(nome, p) for nome, p in ate_fechamento))
    monkeypatch.setattr(Motor, "_passo_ordens", espiao(PASSOS[-1], Motor._passo_ordens))
    Motor.novo(b.painel(fim=P[2]), CFG).rodar([])
    assert trilha == [(t, nome) for t in P[:3] for nome in PASSOS]


def test_fases_do_pregao_em_ordem():
    motor = Motor.novo(b.painel(), CFG)
    with pytest.raises(ValueError, match="só depois de processar_ate_fechamento"):
        motor.receber_ordens(P[0], [])
    motor.processar_ate_fechamento(P[0])
    with pytest.raises(ValueError, match="receba as Ordens"):
        motor.processar_ate_fechamento(P[1])
    motor.receber_ordens(P[0], [])
    with pytest.raises(ValueError, match="uma vez por pregão"):
        motor.receber_ordens(P[0], [])
    with pytest.raises(ValueError, match="já foi processado"):
        motor.processar_ate_fechamento(P[0])
    motor.processar_ate_fechamento(P[1])


def test_ordem_executa_no_pregao_seguinte():
    ordem = b.ordem("PETR4", P[3], stop=D("19.15"), conviccao=3)
    resultado = Motor.novo(b.painel(fim=P[6]), CFG).rodar([ordem])
    (execucao,) = resultado.execucoes
    assert execucao.data == P[4]
    assert execucao.abertura == b.abertura("PETR4", 4)
    assert [p.valor_posicoes > 0 for p in resultado.patrimonio] == [False] * 4 + [True] * 3
    tipos = [(e.data, e.tipo) for e in resultado.eventos]
    assert tipos == [(P[3], "ordem_recebida"), (P[3], "ordem_aceita"), (P[4], "execucao")]


def test_fechar_e_abrir_no_mesmo_pregao_giram_o_caixa():
    risco = {"teto_ativo": D(1), "teto_setor": D(1), "exigir_stop": False}
    cfg = CFG.model_copy(update={"risco": CFG.risco.model_copy(update=risco)})
    # A abertura vem antes do fechamento no arquivo: o motor recebe os fechamentos primeiro.
    ordens = [b.ordem("PETR4", P[0]), b.ordem("BOVA11", P[5]), b.ordem("PETR4", P[5], acao="fechar")]
    resultado = Motor.novo(b.painel(fim=P[8]), cfg).rodar(ordens)
    assert not resultado.recusadas
    execucoes = [(e.data, e.lado, e.ordem.ativo) for e in resultado.execucoes]
    assert execucoes == [(P[1], "compra", "PETR4"), (P[6], "venda", "PETR4"), (P[6], "compra", "BOVA11")]
    venda, compra = resultado.execucoes[1], resultado.execucoes[2]
    # Dimensionada com o valor da PETR4 no fechamento de D; no leilão o caixa da venda paga o que couber.
    caixa_no_leilao = resultado.patrimonio[5].caixa + venda.financeiro - venda.custo
    pelo_caixa = maximo_pelo_caixa(caixa_no_leilao, compra.preco, P[6], cfg)
    assert compra.quantidade == min(compra.quantidade_pedida, pelo_caixa) > 0
    assert resultado.patrimonio[6].caixa >= 0 and set(resultado.conta.posicoes) == {"BOVA11"}


def test_ordens_fora_da_rodada_sao_recusadas():
    ordens = [b.ordem("PETR4", date(2011, 12, 30), stop=D("19")), b.ordem("PETR4", date(2012, 1, 7), stop=D("19"))]
    resultado = Motor.novo(b.painel(fim=P[5]), CFG).rodar(ordens)
    assert [r.motivo for r in resultado.recusadas] == [
        "data de decisão 2011-12-30 fora dos pregões da Rodada",
        "data de decisão 2012-01-07 fora dos pregões da Rodada",
    ]
    assert not resultado.execucoes
    # A trilha fica dentro da Rodada: as recusas são datadas no primeiro pregão.
    assert [(e.data, e.tipo) for e in resultado.eventos] == [(P[0], "ordem_recusada")] * 2
    assert resultado.ordens_recebidas == 2  # as recusadas fora da Rodada contam como recebidas


def test_registra_posicoes_e_o_ativo_de_referencia_no_fechamento():
    ordens = [b.ordem("PETR4", P[0], stop=D("19")), b.ordem("PETR4", P[3], acao="fechar")]
    resultado = Motor.novo(b.painel(fim=P[5]), CFG).rodar(ordens)
    assert resultado.ordens_recebidas == 2
    assert [d.bova11 for d in resultado.patrimonio] == [b.fechamento("BOVA11", i) for i in range(6)]
    assert [(p.data, p.ativo, p.quantidade) for p in resultado.posicoes] == [
        (P[i], "PETR4", resultado.execucoes[0].quantidade) for i in (1, 2, 3)
    ]
    for p in resultado.posicoes:
        i = P.index(p.data)
        ab, fe = b.abertura("PETR4", i), b.fechamento("PETR4", i)
        # A mínima e a máxima do pregão (o brinquedo as põe a R$ 0,20 da abertura e do fechamento).
        assert (p.minima, p.maxima, p.preco) == (min(ab, fe) - D("0.20"), max(ab, fe) + D("0.20"), fe)
        assert p.objeto is None and p.classe == "acao" and p.id_tese == ordens[0].id_tese


def test_receber_ordem_de_outra_data_e_recusada():
    motor = Motor.novo(b.painel(), CFG)
    motor.processar_ate_fechamento(P[0])
    motor.receber_ordens(P[0], [b.ordem("PETR4", P[1], stop=D("19"))])
    assert motor.recusadas[0].motivo == f"data de decisão {P[1]} recebida no pregão {P[0]}"


def test_ordem_do_ultimo_pregao_fica_sem_execucao():
    resultado = Motor.novo(b.painel(fim=P[5]), CFG).rodar([b.ordem("PETR4", P[5], stop=D("19"))])
    (nao,) = resultado.nao_executadas
    assert (nao.data, nao.motivo) == (P[5], "a Rodada terminou antes do pregão de execução")


def test_ajustar_muda_os_gatilhos_da_posicao():
    ordens = [
        b.ordem("PETR4", P[0], stop=D("19")),
        b.ordem("PETR4", P[3], acao="ajustar", stop=D("19.50"), alvo=D("25"), prazo_pregoes=10),
    ]
    resultado = Motor.novo(b.painel(fim=P[5]), CFG).rodar(ordens)
    posicao = resultado.conta.posicoes["PETR4"]
    assert posicao.gatilhos == Gatilhos(D("19.50"), D("25"), 10)
    assert "ajuste_gatilhos" in [e.tipo for e in resultado.eventos]


def test_ajuste_que_afrouxa_o_stop_alem_do_risco_e_recusado_e_mantem_os_gatilhos():
    ordens = [
        # Stop abaixo da mínima dos pregões 1 a 5 (19,85 no pregão 1): o gatilho não dispara antes dos ajustes.
        b.ordem("PETR4", P[0], stop=D("19.60"), alvo=D("25"), conviccao=1),
        b.ordem("PETR4", P[3], acao="ajustar", stop=D("0.01"), conviccao=1),
        b.ordem("PETR4", P[4], acao="ajustar", prazo_pregoes=7),
    ]
    resultado = Motor.novo(b.painel(fim=P[5]), CFG).rodar(ordens)
    (recusada,) = resultado.recusadas
    assert recusada.ordem == ordens[1] and recusada.motivo.startswith("stop afrouxado de 19.60 para 0.01")
    posicao = resultado.conta.posicoes["PETR4"]
    assert posicao.gatilhos == Gatilhos(D("19.60"), D("25"), 7)


def test_conta_recebida_define_o_capital_inicial():
    resultado = Motor.novo(b.painel(fim=P[2]), CFG, Conta.nova(D("50000"))).rodar([])
    assert resultado.capital_inicial == D("50000")
    assert resultado.retorno == resultado.patrimonio_final / D("50000") - 1 > 0
    com_posicao = Conta.nova(D("40000"))
    com_posicao.posicoes["PETR4"] = Posicao("PETR4", 100, D("20"), "acao", "t", P[0], 5, Gatilhos(stop=D("19")))
    with pytest.raises(ValueError, match="informe capital_inicial"):
        Motor.novo(b.painel(fim=P[2]), CFG, com_posicao)
    informado = Motor.novo(b.painel(fim=P[2]), CFG, com_posicao, capital_inicial=D("42000")).rodar([])
    assert informado.capital_inicial == D("42000")


def test_resultado_no_meio_da_rodada_e_uma_foto_que_nao_muda():
    motor = Motor.novo(b.painel(fim=P[6]), CFG)
    motor.processar_ate_fechamento(P[3])
    motor.receber_ordens(P[3], [b.ordem("PETR4", P[3], stop=D("19.15"), conviccao=3)])
    foto = motor.resultado()
    caixa, posicoes = foto.conta.caixa, dict(foto.conta.posicoes)
    motor.processar_ate_fechamento(P[4])  # executa a compra
    assert "PETR4" in motor.conta.posicoes and motor.conta.caixa < caixa
    assert (foto.conta.caixa, foto.conta.posicoes) == (caixa, posicoes) and not posicoes
    assert foto.conta is not motor.conta


def test_cdi_rende_sobre_o_caixa_do_fechamento_anterior():
    resultado = Motor.novo(b.painel(fim=P[3]), CFG).rodar([])
    dias = resultado.patrimonio
    assert dias[0].rendimento_cdi == 0 and dias[0].cdi is None
    assert dias[1].cdi == D("0.039270")
    assert dias[1].rendimento_cdi == D("100000") * D("0.039270") / 100
    assert dias[2].caixa == dias[1].caixa * (1 + D("0.039270") / 100)


def test_cdi_ausente_usa_o_ultimo_liberado():
    tabelas = b.quadros()
    tabelas["macro"] = tabelas["macro"].filter(pl.col("data_ref") != P[1])
    resultado = Motor.novo(b.painel(tabelas, fim=P[3]), CFG).rodar([])
    ausentes = [e for e in resultado.eventos if e.tipo == "cdi_ausente"]
    assert [(e.data, e.detalhe) for e in ausentes] == [(P[2], f"sem CDI de {P[1]}; usado o de {P[0]}")]
    assert resultado.patrimonio[2].cdi == D("0.039270")


def test_patrimonio_registra_ibov():
    resultado = Motor.novo(b.painel(fim=P[2]), CFG).rodar([])
    assert [p.ibov for p in resultado.patrimonio] == [D("57000.00"), D("57050.00"), D("57100.00")]


def test_resultado_registra_contrato_e_config():
    resultado = Motor.novo(b.painel(fim=P[2]), CFG).rodar([])
    assert resultado.contrato_ordem == 1 and resultado.cfg is CFG
    assert resultado.capital_inicial == D("100000")
    assert resultado.acessos_painel > 0


# --- gatilhos, prazos, proventos, eventos e deslistagem (Tarefa 3.0) ------------------------------------------------


def _tipos(resultado, tipo: str, ativo: str):  # type: ignore[no-untyped-def]
    return [P.index(e.data) for e in resultado.eventos if e.tipo == tipo and e.ativo == ativo]


def test_compra_no_data_ex_nao_tem_direito_ao_provento():
    """Decidida na data-com (pregão 14), a compra executa no data-ex (15): não tinha a posição no fechamento da
    data-com."""
    resultado = Motor.novo(b.painel(fim=P[30]), CFG).rodar([b.ordem("BBDC4", P[14], stop=D("25"))])
    assert resultado.execucoes[0].data == P[15]
    assert not resultado.creditos and not resultado.conta.direitos
    assert not _tipos(resultado, "provento_direito", "BBDC4")


def test_quem_vende_no_data_ex_recebe_o_provento_da_data_com():
    ordens = [b.ordem("BBDC4", P[13], stop=D("25")), b.ordem("BBDC4", P[14], acao="fechar")]
    resultado = Motor.novo(b.painel(fim=P[30]), CFG).rodar(ordens)
    compra, venda = resultado.execucoes
    assert (compra.data, venda.data) == (P[14], P[15])
    assert [(P.index(c.data), c.tipo, c.quantidade) for c in resultado.creditos] == [
        (15, "jcp", compra.quantidade),
        (25, "dividendo", compra.quantidade),  # pago sem a posição: o direito era da data-com
    ]


def test_provento_tardio_sem_posicao_na_data_com_e_registrado_sem_direito():
    """Comprada no data-ex do dividendo tardio (pregão 43); o evento só é liberado no 45: sem direito."""
    resultado = Motor.novo(b.painel(fim=P[55]), CFG).rodar([b.ordem("BBDC4", P[42], stop=D("12"))])
    assert _tipos(resultado, "provento_sem_direito", "BBDC4") == [45]
    assert not resultado.creditos


def test_conta_recebida_tem_direito_pela_posicao_inicial_e_eventos_antigos_nao_se_repetem():
    conta = Conta.nova(D("1000"))
    conta.posicoes["BBDC4"] = Posicao("BBDC4", 100, D("30"), "acao", "t", P[3], 5, Gatilhos(stop=D("20")))
    no_data_ex = Motor.novo(b.painel(inicio=P[15], fim=P[20]), CFG, copy.deepcopy(conta), capital_inicial=D("4000"))
    assert [(c.tipo, c.quantidade) for c in no_data_ex.rodar([]).creditos] == [("jcp", 100)]
    depois = Motor.novo(b.painel(inicio=P[16], fim=P[30]), CFG, copy.deepcopy(conta), capital_inicial=D("4000"))
    assert not depois.rodar([]).creditos


def test_stop_no_pregao_seguinte_a_entrada_nao_e_day_trade():
    resultado = Motor.novo(b.painel(fim=P[22]), CFG).rodar([b.ordem("VALE3", P[2], stop=D("39"))])
    compra, venda = resultado.execucoes
    assert (P.index(venda.data), venda.motivo_saida, venda.day_trade, venda.tipo_custo) == (20, "stop", False, "vista")
    assert venda.preco == D("39.00")  # 39,00 × 0,995 = 38,805, limitado à mínima do pregão (39,00)
    assert _tipos(resultado, "gatilho", "VALE3") == [20]
    assert "VALE3" not in resultado.conta.posicoes


def test_prazo_de_um_pregao_sai_na_abertura_seguinte():
    resultado = Motor.novo(b.painel(fim=P[6]), CFG).rodar([b.ordem("PETR4", P[2], stop=D("19"), prazo_pregoes=1)])
    compra, venda = resultado.execucoes
    assert (P.index(compra.data), P.index(venda.data), venda.motivo_saida) == (3, 4, "prazo")
    assert _tipos(resultado, "prazo_vencido", "PETR4") == [3]


def test_deslistagem_depois_do_limite_configurado():
    cfg = CFG.model_copy(update={"eventos": CFG.eventos.model_copy(update={"deslistagem_pregoes_sem_negocio": 3})})
    resultado = Motor.novo(b.painel(fim=P[35]), cfg).rodar([b.ordem("OGXP3", P[3], stop=D("4"))])
    compra, liquidacao = resultado.execucoes
    # Último negócio no 25; 26, 27 e 28 sem negócio: liquidada no passo 2 do 29.
    assert (P.index(liquidacao.data), liquidacao.preco, liquidacao.motivo_saida) == (29, D("4.50"), "deslistagem")
    assert liquidacao.quantidade == compra.quantidade
    assert resultado.patrimonio[29].valor_posicoes == 0


def test_ativo_sem_negocio_nao_dispara_gatilho():
    """VALE3 não negocia no pregão 10: o stop acima de todos os preços só dispara quando ela volta (gap no 11)."""
    conta = Conta.nova(D("1000"))
    conta.posicoes["VALE3"] = Posicao("VALE3", 100, D("40"), "acao", "t", P[2], 5, Gatilhos(stop=D("45")))
    resultado = Motor.novo(b.painel(inicio=P[10], fim=P[12]), CFG, conta, capital_inicial=D("5000")).rodar([])
    (venda,) = resultado.execucoes
    assert (P.index(venda.data), venda.tipo_custo) == (11, "leilao")
    assert "gap" in resultado.eventos[0].detalhe


def test_compra_decidida_na_data_com_do_desdobramento_e_cancelada_no_data_ex():
    """Decidida no pregão 39 (data-com do 1:2) com quantidade e stop na escala de antes: no data-ex (40) a oferta é
    cancelada, em vez de comprar o dobro do preço por ação e sair num stop espúrio como day trade."""
    resultado = Motor.novo(b.painel(fim=P[45]), CFG).rodar([b.ordem("BBDC4", P[39], stop=D("30.00"))])
    assert not resultado.execucoes and not resultado.conta.posicoes
    (nao,) = resultado.nao_executadas
    assert P.index(nao.data) == 40
    assert nao.motivo.startswith("evento corporativo no pregão de execução: desdobramento com data-ex")
    assert _tipos(resultado, "nao_executada", "BBDC4") == [40]
    assert not _tipos(resultado, "gatilho", "BBDC4")


def test_compra_decidida_no_data_ex_do_desdobramento_executa():
    resultado = Motor.novo(b.painel(fim=P[45]), CFG).rodar([b.ordem("BBDC4", P[40], stop=D("15.00"))])
    (compra,) = resultado.execucoes
    assert P.index(compra.data) == 41 and not resultado.nao_executadas


def test_fracao_do_evento_tardio_sem_negocio_na_data_com_usa_o_ultimo_fechamento_ate_ela():
    """Bonificação de 50% em VALE3 com data-com no pregão 10 (sem negócio), liberada no 12 (tardia, data-ex no 11), no
    1º pregão de uma Conta recebida: a fração sai do fechamento do pregão 9 (o último até a data-com) ÷ 1,5."""
    tabelas = b.quadros()
    bonificacao = b.EventoBrinquedo("bonificacao", aprovacao=11, data_com=10, fator=D("1.5"))
    tabelas["proventos"] = pl.concat(
        [tabelas["proventos"], b._quadro("proventos", [b._linha_provento("VALE3", bonificacao)])]
    )
    conta = Conta.nova(D("1000"))
    conta.posicoes["VALE3"] = Posicao("VALE3", 101, D("40"), "acao", "t", P[2], 5, Gatilhos(stop=D("20")))
    motor = Motor.novo(b.painel(tabelas, inicio=P[12], fim=P[14]), CFG, conta, capital_inicial=D("5000"))
    (ajuste,) = motor.rodar([]).ajustes_corporativos
    frac = ajuste.fracionamento
    assert (P.index(ajuste.data), frac.quantidade_antes, frac.quantidade_depois) == (12, 101, 151)
    assert frac.fracao == D("0.5")
    assert frac.valor_fracao == (D("0.5") * (b.fechamento("VALE3", 9) / D("1.5"))).quantize(D("0.01"))
    detalhe = next(e.detalhe for e in motor.eventos if e.tipo == "evento_corporativo")
    assert "stop 20 → 13.33, alvo — → —" in detalhe and f"liberado em {P[12]}" in detalhe


def test_prazo_de_posicao_aberta_antes_do_historico_carregado_falha():
    """A contagem de pregões sairia menor (o prazo venceria tarde): falha explícita, em vez de esconder."""
    conta = Conta.nova(D("1000"))
    conta.posicoes["PETR4"] = Posicao(
        "PETR4", 100, D("20"), "acao", "t", date(2011, 11, 1), 5, Gatilhos(prazo_pregoes=5)
    )
    with pytest.raises(RuntimeError, match="antes do primeiro pregão carregado"):
        Motor.novo(b.painel(fim=P[3]), CFG, conta, capital_inicial=D("3000")).rodar([])


def test_trilha_sem_a_escala_crua_da_base():
    resultado = Motor.novo(b.painel(fim=P[22]), CFG).rodar([b.ordem("VALE3", P[2], stop=D("39.00"))])
    (gatilho,) = [e.detalhe for e in resultado.eventos if e.tipo == "gatilho"]
    assert gatilho == "stop atingido no pregão a 39"


def test_saida_agendada_de_posicao_que_saiu_nao_vende_a_reentrada():
    """VALE3 com prazo vencido no 19: no 20 a saída vende 500 (teto de participação) e o stop vende os outros 300 no
    mesmo pregão. A saída agendada fica sem posição; a recompra decidida no 20 (entra no 21) não pode ser vendida por
    ela no 22."""
    conta = Conta.nova(D("50000"))
    conta.posicoes["VALE3"] = Posicao(
        "VALE3", 800, D("40"), "acao", "t", P[13], 5, Gatilhos(stop=D("39.02"), prazo_pregoes=7)
    )
    motor = Motor.novo(b.painel(inicio=P[19], fim=P[24]), CFG, conta, capital_inicial=D("82000"))
    resultado = motor.rodar([b.ordem("VALE3", P[20], stop=D("38.00"))])
    vendas = [(P.index(x.data), x.quantidade, x.motivo_saida) for x in resultado.execucoes if x.lado == "venda"]
    assert vendas == [(20, 500, "prazo"), (20, 300, "stop")]
    (recompra,) = [x for x in resultado.execucoes if x.lado == "compra"]
    assert P.index(recompra.data) == 21
    assert resultado.conta.posicoes["VALE3"].quantidade == recompra.quantidade


def test_razao_tardia_nao_ajusta_a_posicao_reaberta_entre_o_data_ex_e_a_liberacao():
    """Desdobramento 1:2 de PETR4 com data-com no pregão 10 (data-ex no 11), liberado só no 20. A posição da data-com
    é vendida no 13 e outra é aberta no 15 (já na escala de depois do evento): na liberação, nada é ajustado."""
    tabelas = b.quadros()
    desdobramento = b.EventoBrinquedo("desdobramento", aprovacao=19, data_com=10, fator=D("2"))
    tabelas["proventos"] = pl.concat(
        [tabelas["proventos"], b._quadro("proventos", [b._linha_provento("PETR4", desdobramento)])]
    )
    conta = Conta.nova(D("50000"))
    conta.posicoes["PETR4"] = Posicao("PETR4", 200, D("20"), "acao", "t", P[2], 5, Gatilhos(stop=D("18")))
    ordens = [b.ordem("PETR4", P[12], acao="fechar"), b.ordem("PETR4", P[14], stop=D("20.00"))]
    motor = Motor.novo(b.painel(tabelas, inicio=P[5], fim=P[22]), CFG, conta, capital_inicial=D("54000"))
    resultado = motor.rodar(ordens)
    lados = [(P.index(x.data), x.lado) for x in resultado.execucoes]
    assert lados == [(13, "venda"), (15, "compra")]
    recompra = resultado.execucoes[1]
    posicao = resultado.conta.posicoes["PETR4"]
    assert (posicao.quantidade, posicao.gatilhos.stop, posicao.aberta_em) == (recompra.quantidade, D("20.00"), P[15])
    assert not resultado.ajustes_corporativos
    (sem_efeito,) = [e for e in resultado.eventos if e.tipo == "evento_sem_efeito"]
    assert P.index(sem_efeito.data) == 20
    assert "posição aberta depois da data-com" in sem_efeito.detalhe and f"liberado em {P[20]}" in sem_efeito.detalhe


def test_deslistagem_com_ultimo_negocio_antes_do_historico_carregado_falha():
    """OGXP3 negocia só até o pregão 25; com o calendário carregado a partir do 27, a contagem dos pregões sem negócio
    sairia menor: falha explícita."""
    tabelas = b.quadros()
    tabelas["pregoes"] = tabelas["pregoes"].filter(pl.col("data") >= P[27])
    conta = Conta.nova(D("1000"))
    conta.posicoes["OGXP3"] = Posicao("OGXP3", 100, D("5"), "acao", "t", P[3], 5, Gatilhos(stop=D("3")))
    motor = Motor.novo(b.painel(tabelas, inicio=P[27], fim=P[35]), CFG, conta, capital_inicial=D("1500"))
    with pytest.raises(RuntimeError, match="deslistagem de OGXP3: .* antes do primeiro pregão carregado"):
        motor.rodar([])


def test_saida_agendada_no_ultimo_pregao_fica_na_trilha():
    """Prazo de 1 pregão vencido no 3, último pregão da Rodada: a saída agendada para o 4 não some da trilha."""
    resultado = Motor.novo(b.painel(fim=P[3]), CFG).rodar([b.ordem("PETR4", P[2], stop=D("19"), prazo_pregoes=1)])
    assert [x.lado for x in resultado.execucoes] == ["compra"]
    (adiada,) = [e for e in resultado.eventos if e.tipo == "saida_adiada"]
    assert (adiada.data, adiada.ativo) == (P[3], "PETR4")
    assert adiada.detalhe == "saída por prazo: a Rodada terminou antes do leilão de execução"
    assert [e.tipo for e in resultado.eventos][-2:] == ["saida_agendada", "saida_adiada"]


# --- IR (passo 9) -----------------------------------------------------------------------------------------------------


def test_sem_ultimo_pregao_do_mes_nao_ha_apuracao_nem_darf():
    """O critério de "último pregão do mês" é injetável (o Paper trading troca o do painel e avança pregão a pregão,
    sem `rodar` e portanto sem fim de Rodada): mesmo passando por 31/01 (21) no calendário do painel, nada é apurado
    nem pago."""
    motor = Motor.novo(b.painel(), CFG, ultimo_pregao_do_mes=lambda t: False)
    for t in P[:25]:
        motor.processar_ate_fechamento(t)
        motor.receber_ordens(t, [b.ordem("PETR4", P[2], stop=D("19"), prazo_pregoes=2)] if t == P[2] else [])
    resultado = motor.resultado()
    assert [x.lado for x in resultado.execucoes] == ["compra", "venda"]
    assert resultado.apuracoes_ir == () and resultado.pagamentos_ir == ()


def test_ultimo_pregao_do_mes_pelo_calendario_do_painel():
    """Apuração no último pregão de cada mês (31/01 e 29/02) e no último pregão da Rodada (apura o mês dela)."""
    resultado = Motor.novo(b.painel(), CFG).rodar([])
    assert [a.data_apuracao for a in resultado.apuracoes_ir] == [P[21], P[40], P[59]]
    assert not [e for e in resultado.eventos if e.tipo.startswith("ir_")]  # meses parados não poluem a trilha


def test_fim_da_rodada_antes_do_fim_do_painel_fecha_o_mes_dela():
    """`rodar(fim=...)` num painel mais longo: o último pregão pedido apura o mês parcial (só a apuração: o DARF
    vence no mês seguinte), mesmo com pregões do mesmo mês depois dele no calendário do painel."""
    ordens = [b.ordem("PETR4", P[2], stop=D("19"), prazo_pregoes=2)]
    resultado = Motor.novo(b.painel(), CFG).rodar(ordens, fim=P[30])
    assert [a.data_apuracao for a in resultado.apuracoes_ir] == [P[21], P[30]]


def test_darf_do_ultimo_mes_da_rodada_fica_a_pagar_na_conta():
    """Rodada do IR do brinquedo terminando no último pregão de fevereiro (40): fevereiro é apurado no 40 e o IRRF
    retido sai do caixa, mas o DARF de fevereiro vence em março (RF-24), fora da Rodada: fica em `conta.ir_pendente`,
    sem pagamento (nem evento de pagamento) de DARF."""
    resultado = Motor.novo(b.painel(), CFG).rodar(b.ordens_ir(), fim=P[40])
    fev = resultado.apuracoes_ir[-1]
    assert (fev.data_apuracao, fev.darf > 0) == (P[40], True)
    assert resultado.conta.ir_pendente == [DebitoIR(fev.mes, "darf", fev.darf, fev.vencimento_darf)]
    assert resultado.conta.ir_a_pagar == fev.darf
    assert [(p.tipo, p.mes_apuracao) for p in resultado.pagamentos_ir] == [
        ("irrf", P[0].replace(day=1)),
        ("irrf", fev.mes),
    ]
    assert not [e for e in resultado.eventos if e.tipo == "ir_pagamento" and e.detalhe.startswith("DARF")]


def test_fim_da_rodada_no_meio_do_mes_apura_sem_antecipar_o_darf_que_vence_no_fim_do_mes():
    """Rodada do IR do brinquedo terminando em 07/03 (45), no mês em que vence o DARF de fevereiro (R$ 72,88, no
    último pregão de março, 59): março é apurado no 45, mas o fim da Rodada não é vencimento; o DARF de fevereiro fica
    em `conta.ir_pendente`, sem pagamento de DARF (RF-24)."""
    resultado = Motor.novo(b.painel(), CFG).rodar(b.ordens_ir(), fim=P[45])
    fev, mar = resultado.apuracoes_ir[-2:]
    assert (fev.data_apuracao, fev.darf) == (P[40], e.IR_FEV_DARF)
    assert (mar.mes, mar.data_apuracao) == (P[45].replace(day=1), P[45])
    assert resultado.conta.ir_pendente == [DebitoIR(fev.mes, "darf", e.IR_FEV_DARF, fev.vencimento_darf)]
    assert [(p.tipo, p.mes_apuracao) for p in resultado.pagamentos_ir] == [
        ("irrf", P[0].replace(day=1)),
        ("irrf", fev.mes),
    ]
    assert not [x for x in resultado.eventos if x.tipo == "ir_pagamento" and x.detalhe.startswith("DARF")]


def test_painel_truncado_no_meio_do_mes_nao_antecipa_o_darf():
    """Painel que termina em 07/03 (45), no meio do mês: o fim do painel não é fim de mês. O calendário da B3 sabe que
    o pregão seguinte (08/03, 46) é de março, então o DARF de fevereiro (R$ 72,88, que vence no último pregão de março)
    fica em `conta.ir_pendente`, sem pagamento de DARF, como na Rodada `fim=P[45]` sobre o painel inteiro."""
    resultado = Motor.novo(b.painel(fim=P[45]), CFG).rodar(b.ordens_ir())
    fev, mar = resultado.apuracoes_ir[-2:]
    assert (fev.data_apuracao, fev.darf, mar.data_apuracao) == (P[40], e.IR_FEV_DARF, P[45])
    assert resultado.conta.ir_pendente == [DebitoIR(fev.mes, "darf", e.IR_FEV_DARF, fev.vencimento_darf)]
    assert [(p.tipo, p.data) for p in resultado.pagamentos_ir] == [("irrf", P[21]), ("irrf", P[40])]
    assert not [x for x in resultado.eventos if x.tipo == "ir_pagamento" and x.detalhe.startswith("DARF")]


def test_ultimo_pregao_do_painel_vence_quando_o_calendario_diz_que_o_mes_acabou():
    """O mesmo painel truncado no 45, mas com um calendário em que 08 a 30/03 não têm pregão: aí o 45 é o último
    pregão de março (pelo calendário, não pelo fim do painel) e o DARF de fevereiro é pago nele."""
    sem_resto_de_marco = frozenset(d for d in (date(2012, 3, x) for x in range(8, 31)) if d.weekday() < 5)
    calendario = Calendario(P[:46], Feriados({2012: sem_resto_de_marco}))
    resultado = Motor.novo(b.painel(fim=P[45], calendario=calendario), CFG).rodar(b.ordens_ir())
    assert [(p.tipo, p.data) for p in resultado.pagamentos_ir][2] == ("darf", P[45])
    assert resultado.conta.ir_pendente == []


def test_ultimo_pregao_sem_calendario_que_projete_nao_vence_nada(caplog: pytest.LogCaptureFixture):
    """Painel sem calendário (padrão: os próprios pregões mais `config/feriados.yaml`, que não tem 2012): no último
    pregão o calendário não sabe o seguinte; nada vence (o DARF de fevereiro fica pendente) e o motor avisa no log."""
    tabelas = b.quadros()
    painel = b.painel(fim=P[59])
    sem_calendario = PainelPIT(
        inicio=P[0],
        fim=P[59],
        pregoes=list(P),
        precos=tabelas["precos"],
        macro=tabelas["macro"],
        universo=tabelas["universo"],
        empresas=tabelas["empresas"],
        indices=tabelas["indices"],
        proventos=tabelas["proventos"],
    )
    with caplog.at_level(logging.WARNING, logger="mercado.backtest.motor"):
        resultado = Motor.novo(sem_calendario, CFG).rodar(b.ordens_ir())
    com_calendario = Motor.novo(painel, CFG).rodar(b.ordens_ir())
    assert [p.tipo for p in com_calendario.pagamentos_ir][2:] == ["darf", "irrf"]
    assert [p.data for p in resultado.pagamentos_ir] == [P[21], P[40]]
    assert [d.tipo for d in resultado.conta.ir_pendente] == ["darf", "irrf"]
    assert f"{P[59]}: não dá para saber se é o último pregão do mês" in caplog.text


def test_fim_da_rodada_no_meio_do_mes_deixa_o_irrf_retido_do_mes_a_pagar():
    """Fim em 50 (março, depois do day trade de PETR4 no 46): março é apurado no 50 com o IRRF de day trade de
    R$ 1,16 retido, mas o débito dele (que vence no último pregão de março) fica em `conta.ir_pendente` com o DARF
    de fevereiro: nada vence no fim da Rodada."""
    resultado = Motor.novo(b.painel(), CFG).rodar(b.ordens_ir(), fim=P[50])
    fev, mar = resultado.apuracoes_ir[-2:]
    assert (mar.data_apuracao, mar.irrf) == (P[50], e.IR_MAR_IRRF_DT)
    assert resultado.conta.ir_pendente == [
        DebitoIR(fev.mes, "darf", e.IR_FEV_DARF, fev.vencimento_darf),
        DebitoIR(mar.mes, "irrf", e.IR_MAR_IRRF_DT, mar.mes),
    ]
    assert resultado.conta.ir_a_pagar == e.IR_FEV_DARF + e.IR_MAR_IRRF_DT
    assert [p.data for p in resultado.pagamentos_ir] == [P[21], P[40]]


def test_motor_roda_uma_rodada_so():
    """O fim da Rodada apura o mês dele: um segundo `rodar` no mesmo Motor apuraria o mês
    de novo (e contaria o limite da isenção duas vezes); é recusado, como `rodar` depois de pregões processados."""
    motor = Motor.novo(b.painel(), CFG)
    motor.rodar([], fim=P[5])
    with pytest.raises(ValueError, match="rodar só uma vez"):
        motor.rodar([], inicio=P[6], fim=P[10])
    a_mao = Motor.novo(b.painel(), CFG)
    a_mao.processar_ate_fechamento(P[0])
    a_mao.receber_ordens(P[0], [])
    with pytest.raises(ValueError, match="rodar só uma vez"):
        a_mao.rodar([], inicio=P[1], fim=P[5])


def test_darf_sem_caixa_paga_o_que_der_e_o_fechamento_e_o_cdi_seguinte_ja_saem_sem_o_debito():
    """DARF de dez/2011 (R$ 80,00) vencendo em jan/2012 com R$ 50,00 de caixa: no último pregão de janeiro (21) paga
    o que o caixa tem, o resto fica em atraso; o patrimônio registrado no 21 e o caixa que rende o CDI no 22 já estão
    sem o débito; o atrasado é pago inteiro quando o caixa cobre (aqui, nunca: só CDI)."""
    conta = Conta(caixa=D("50.00"), ir_pendente=[DebitoIR(date(2011, 12, 1), "darf", D("80.00"), date(2012, 1, 1))])
    resultado = Motor.novo(b.painel(fim=P[25]), CFG, conta).rodar([])
    (pagamento,) = resultado.pagamentos_ir
    caixa_antes = resultado.patrimonio[20].caixa * (1 + b.cdi(20) / 100)
    assert (P.index(pagamento.data), pagamento.pago, pagamento.restante) == (21, caixa_antes, D("80.00") - caixa_antes)
    assert resultado.patrimonio[21].caixa == 0 == resultado.patrimonio[21].patrimonio
    assert resultado.patrimonio[22].rendimento_cdi == 0
    (atraso,) = [e for e in resultado.eventos if e.tipo == "ir_em_atraso"]
    assert P.index(atraso.data) == 21 and "caixa insuficiente" in atraso.detalhe
    assert resultado.conta.ir_a_pagar == D("80.00") - caixa_antes


def test_darf_atrasado_e_pago_quando_o_caixa_cobre():
    conta = Conta(caixa=D("0"), ir_pendente=[DebitoIR(date(2011, 11, 1), "darf", D("80.00"), date(2011, 12, 1))])
    conta.posicoes["PETR4"] = Posicao("PETR4", 100, D("20"), "acao", "t", P[0], 5, Gatilhos(stop=D("18")))
    ordens = [b.ordem("PETR4", P[3], acao="fechar")]
    resultado = Motor.novo(b.painel(fim=P[8]), CFG, conta, capital_inicial=D("2000")).rodar(ordens)
    (pagamento,) = resultado.pagamentos_ir
    assert (P.index(pagamento.data), pagamento.pago, pagamento.em_atraso) == (4, D("80.00"), True)
    assert resultado.conta.ir_pendente == []


def test_fracao_de_evento_entra_no_ir_como_venda_de_acao():
    """Desdobramento sintético de PETR4 na razão 1,5 (data-com 10): 201 → 301,5; a fração de 0,5 é vendida a
    fechamento da data-com ÷ 1,5 e entra na apuração de janeiro como venda à vista de ação (isenta: ≤ R$ 20 mil)."""
    tabelas = b.quadros()
    evento = b.EventoBrinquedo("desdobramento", aprovacao=5, data_com=10, fator=D("1.5"))
    tabelas["proventos"] = pl.concat(
        [tabelas["proventos"], b._quadro("proventos", [b._linha_provento("PETR4", evento)])]
    )
    conta = Conta.nova(D("1000"))
    conta.posicoes["PETR4"] = Posicao("PETR4", 201, D("20"), "acao", "t", P[2], 5, Gatilhos(stop=D("18")))
    resultado = Motor.novo(b.painel(tabelas, inicio=P[5], fim=P[21]), CFG, conta, capital_inicial=D("5000")).rodar([])
    (ajuste,) = resultado.ajustes_corporativos
    frac = ajuste.fracionamento
    assert (frac.quantidade_depois, frac.fracao, frac.valor_fracao) == (301, D("0.5"), D("6.83"))  # 0,5 × 20,50 / 1,5
    (jan,) = resultado.apuracoes_ir
    assert (jan.vendas_isencao, jan.isento, jan.ganho_isento) == (D("6.83"), True, ao_centavo(frac.resultado_fracao))
