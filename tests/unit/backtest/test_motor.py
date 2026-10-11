"""Motor: ordem fixa dos 10 passos, as duas fases do pregão, fila de Ordens, CDI e registro de eventos."""

from __future__ import annotations

import copy
from datetime import date
from decimal import Decimal

import polars as pl
import pytest
from fixtures import mercado_brinquedo as b

from mercado.backtest.config import cfg_backtest_padrao
from mercado.backtest.conta import Conta, Posicao
from mercado.backtest.execucao import maximo_pelo_caixa
from mercado.backtest.motor import PASSOS, Motor
from mercado.backtest.ordens import Gatilhos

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
    Motor(b.painel(fim=P[2]), CFG).rodar([])
    assert trilha == [(t, nome) for t in P[:3] for nome in PASSOS]


def test_fases_do_pregao_em_ordem():
    motor = Motor(b.painel(), CFG)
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
    resultado = Motor(b.painel(fim=P[6]), CFG).rodar([ordem])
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
    resultado = Motor(b.painel(fim=P[8]), cfg).rodar(ordens)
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
    resultado = Motor(b.painel(fim=P[5]), CFG).rodar(ordens)
    assert [r.motivo for r in resultado.recusadas] == [
        "data de decisão 2011-12-30 fora dos pregões da Rodada",
        "data de decisão 2012-01-07 fora dos pregões da Rodada",
    ]
    assert not resultado.execucoes
    # A trilha fica dentro da Rodada: as recusas são datadas no primeiro pregão.
    assert [(e.data, e.tipo) for e in resultado.eventos] == [(P[0], "ordem_recusada")] * 2


def test_receber_ordem_de_outra_data_e_recusada():
    motor = Motor(b.painel(), CFG)
    motor.processar_ate_fechamento(P[0])
    motor.receber_ordens(P[0], [b.ordem("PETR4", P[1], stop=D("19"))])
    assert motor.recusadas[0].motivo == f"data de decisão {P[1]} recebida no pregão {P[0]}"


def test_ordem_do_ultimo_pregao_fica_sem_execucao():
    resultado = Motor(b.painel(fim=P[5]), CFG).rodar([b.ordem("PETR4", P[5], stop=D("19"))])
    (nao,) = resultado.nao_executadas
    assert (nao.data, nao.motivo) == (P[5], "a Rodada terminou antes do pregão de execução")


def test_ajustar_muda_os_gatilhos_da_posicao():
    ordens = [
        b.ordem("PETR4", P[0], stop=D("19")),
        b.ordem("PETR4", P[3], acao="ajustar", stop=D("19.50"), alvo=D("25"), prazo_pregoes=10),
    ]
    resultado = Motor(b.painel(fim=P[5]), CFG).rodar(ordens)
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
    resultado = Motor(b.painel(fim=P[5]), CFG).rodar(ordens)
    (recusada,) = resultado.recusadas
    assert recusada.ordem == ordens[1] and recusada.motivo.startswith("stop afrouxado de 19.60 para 0.01")
    posicao = resultado.conta.posicoes["PETR4"]
    assert posicao.gatilhos == Gatilhos(D("19.60"), D("25"), 7)


def test_conta_recebida_define_o_capital_inicial():
    resultado = Motor(b.painel(fim=P[2]), CFG, Conta.nova(D("50000"))).rodar([])
    assert resultado.capital_inicial == D("50000")
    assert resultado.retorno == resultado.patrimonio_final / D("50000") - 1 > 0
    com_posicao = Conta.nova(D("40000"))
    com_posicao.posicoes["PETR4"] = Posicao("PETR4", 100, D("20"), "acao", "t", P[0], 5, Gatilhos(stop=D("19")))
    with pytest.raises(ValueError, match="informe capital_inicial"):
        Motor(b.painel(fim=P[2]), CFG, com_posicao)
    informado = Motor(b.painel(fim=P[2]), CFG, com_posicao, capital_inicial=D("42000")).rodar([])
    assert informado.capital_inicial == D("42000")


def test_resultado_no_meio_da_rodada_e_uma_foto_que_nao_muda():
    motor = Motor(b.painel(fim=P[6]), CFG)
    motor.processar_ate_fechamento(P[3])
    motor.receber_ordens(P[3], [b.ordem("PETR4", P[3], stop=D("19.15"), conviccao=3)])
    foto = motor.resultado()
    caixa, posicoes = foto.conta.caixa, dict(foto.conta.posicoes)
    motor.processar_ate_fechamento(P[4])  # executa a compra
    assert "PETR4" in motor.conta.posicoes and motor.conta.caixa < caixa
    assert (foto.conta.caixa, foto.conta.posicoes) == (caixa, posicoes) and not posicoes
    assert foto.conta is not motor.conta


def test_cdi_rende_sobre_o_caixa_do_fechamento_anterior():
    resultado = Motor(b.painel(fim=P[3]), CFG).rodar([])
    dias = resultado.patrimonio
    assert dias[0].rendimento_cdi == 0 and dias[0].cdi is None
    assert dias[1].cdi == D("0.039270")
    assert dias[1].rendimento_cdi == D("100000") * D("0.039270") / 100
    assert dias[2].caixa == dias[1].caixa * (1 + D("0.039270") / 100)


def test_cdi_ausente_usa_o_ultimo_liberado():
    tabelas = b.quadros()
    tabelas["macro"] = tabelas["macro"].filter(pl.col("data_ref") != P[1])
    resultado = Motor(b.painel(tabelas, fim=P[3]), CFG).rodar([])
    ausentes = [e for e in resultado.eventos if e.tipo == "cdi_ausente"]
    assert [(e.data, e.detalhe) for e in ausentes] == [(P[2], f"sem CDI de {P[1]}; usado o de {P[0]}")]
    assert resultado.patrimonio[2].cdi == D("0.039270")


def test_patrimonio_registra_ibov():
    resultado = Motor(b.painel(fim=P[2]), CFG).rodar([])
    assert [p.ibov for p in resultado.patrimonio] == [D("57000.00"), D("57050.00"), D("57100.00")]


def test_resultado_registra_contrato_e_config():
    resultado = Motor(b.painel(fim=P[2]), CFG).rodar([])
    assert resultado.contrato_ordem == 1 and resultado.cfg is CFG
    assert resultado.capital_inicial == D("100000")
    assert resultado.acessos_painel > 0


# --- gatilhos, prazos, proventos, eventos e deslistagem (Tarefa 3.0) ------------------------------------------------


def _tipos(resultado, tipo: str, ativo: str):  # type: ignore[no-untyped-def]
    return [P.index(e.data) for e in resultado.eventos if e.tipo == tipo and e.ativo == ativo]


def test_compra_no_data_ex_nao_tem_direito_ao_provento():
    """Decidida na data-com (pregão 14), a compra executa no data-ex (15): não tinha a posição no fechamento da
    data-com."""
    resultado = Motor(b.painel(fim=P[30]), CFG).rodar([b.ordem("BBDC4", P[14], stop=D("25"))])
    assert resultado.execucoes[0].data == P[15]
    assert not resultado.creditos and not resultado.conta.direitos
    assert not _tipos(resultado, "provento_direito", "BBDC4")


def test_quem_vende_no_data_ex_recebe_o_provento_da_data_com():
    ordens = [b.ordem("BBDC4", P[13], stop=D("25")), b.ordem("BBDC4", P[14], acao="fechar")]
    resultado = Motor(b.painel(fim=P[30]), CFG).rodar(ordens)
    compra, venda = resultado.execucoes
    assert (compra.data, venda.data) == (P[14], P[15])
    assert [(P.index(c.data), c.tipo, c.quantidade) for c in resultado.creditos] == [
        (15, "jcp", compra.quantidade),
        (25, "dividendo", compra.quantidade),  # pago sem a posição: o direito era da data-com
    ]


def test_provento_tardio_sem_posicao_na_data_com_e_registrado_sem_direito():
    """Comprada no data-ex do dividendo tardio (pregão 43); o evento só é liberado no 45: sem direito."""
    resultado = Motor(b.painel(fim=P[55]), CFG).rodar([b.ordem("BBDC4", P[42], stop=D("12"))])
    assert _tipos(resultado, "provento_sem_direito", "BBDC4") == [45]
    assert not resultado.creditos


def test_conta_recebida_tem_direito_pela_posicao_inicial_e_eventos_antigos_nao_se_repetem():
    conta = Conta.nova(D("1000"))
    conta.posicoes["BBDC4"] = Posicao("BBDC4", 100, D("30"), "acao", "t", P[3], 5, Gatilhos(stop=D("20")))
    no_data_ex = Motor(b.painel(inicio=P[15], fim=P[20]), CFG, copy.deepcopy(conta), capital_inicial=D("4000"))
    assert [(c.tipo, c.quantidade) for c in no_data_ex.rodar([]).creditos] == [("jcp", 100)]
    depois = Motor(b.painel(inicio=P[16], fim=P[30]), CFG, copy.deepcopy(conta), capital_inicial=D("4000"))
    assert not depois.rodar([]).creditos


def test_stop_no_pregao_seguinte_a_entrada_nao_e_day_trade():
    resultado = Motor(b.painel(fim=P[22]), CFG).rodar([b.ordem("VALE3", P[2], stop=D("39"))])
    compra, venda = resultado.execucoes
    assert (P.index(venda.data), venda.motivo_saida, venda.day_trade, venda.tipo_custo) == (20, "stop", False, "vista")
    assert venda.preco == D("39.00")  # 39,00 × 0,995 = 38,805, limitado à mínima do pregão (39,00)
    assert _tipos(resultado, "gatilho", "VALE3") == [20]
    assert "VALE3" not in resultado.conta.posicoes


def test_prazo_de_um_pregao_sai_na_abertura_seguinte():
    resultado = Motor(b.painel(fim=P[6]), CFG).rodar([b.ordem("PETR4", P[2], stop=D("19"), prazo_pregoes=1)])
    compra, venda = resultado.execucoes
    assert (P.index(compra.data), P.index(venda.data), venda.motivo_saida) == (3, 4, "prazo")
    assert _tipos(resultado, "prazo_vencido", "PETR4") == [3]


def test_deslistagem_depois_do_limite_configurado():
    cfg = CFG.model_copy(update={"eventos": CFG.eventos.model_copy(update={"deslistagem_pregoes_sem_negocio": 3})})
    resultado = Motor(b.painel(fim=P[35]), cfg).rodar([b.ordem("OGXP3", P[3], stop=D("4"))])
    compra, liquidacao = resultado.execucoes
    # Último negócio no 25; 26, 27 e 28 sem negócio: liquidada no passo 2 do 29.
    assert (P.index(liquidacao.data), liquidacao.preco, liquidacao.motivo_saida) == (29, D("4.50"), "deslistagem")
    assert liquidacao.quantidade == compra.quantidade
    assert resultado.patrimonio[29].valor_posicoes == 0


def test_ativo_sem_negocio_nao_dispara_gatilho():
    """VALE3 não negocia no pregão 10: o stop acima de todos os preços só dispara quando ela volta (gap no 11)."""
    conta = Conta.nova(D("1000"))
    conta.posicoes["VALE3"] = Posicao("VALE3", 100, D("40"), "acao", "t", P[2], 5, Gatilhos(stop=D("45")))
    resultado = Motor(b.painel(inicio=P[10], fim=P[12]), CFG, conta, capital_inicial=D("5000")).rodar([])
    (venda,) = resultado.execucoes
    assert (P.index(venda.data), venda.tipo_custo) == (11, "leilao")
    assert "gap" in resultado.eventos[0].detalhe


def test_compra_decidida_na_data_com_do_desdobramento_e_cancelada_no_data_ex():
    """Decidida no pregão 39 (data-com do 1:2) com quantidade e stop na escala de antes: no data-ex (40) a oferta é
    cancelada, em vez de comprar o dobro do preço por ação e sair num stop espúrio como day trade."""
    resultado = Motor(b.painel(fim=P[45]), CFG).rodar([b.ordem("BBDC4", P[39], stop=D("30.00"))])
    assert not resultado.execucoes and not resultado.conta.posicoes
    (nao,) = resultado.nao_executadas
    assert P.index(nao.data) == 40
    assert nao.motivo.startswith("evento corporativo no pregão de execução: desdobramento com data-ex")
    assert _tipos(resultado, "nao_executada", "BBDC4") == [40]
    assert not _tipos(resultado, "gatilho", "BBDC4")


def test_compra_decidida_no_data_ex_do_desdobramento_executa():
    resultado = Motor(b.painel(fim=P[45]), CFG).rodar([b.ordem("BBDC4", P[40], stop=D("15.00"))])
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
    motor = Motor(b.painel(tabelas, inicio=P[12], fim=P[14]), CFG, conta, capital_inicial=D("5000"))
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
        Motor(b.painel(fim=P[3]), CFG, conta, capital_inicial=D("3000")).rodar([])


def test_trilha_sem_a_escala_crua_da_base():
    resultado = Motor(b.painel(fim=P[22]), CFG).rodar([b.ordem("VALE3", P[2], stop=D("39.00"))])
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
    motor = Motor(b.painel(inicio=P[19], fim=P[24]), CFG, conta, capital_inicial=D("82000"))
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
    motor = Motor(b.painel(tabelas, inicio=P[5], fim=P[22]), CFG, conta, capital_inicial=D("54000"))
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
    motor = Motor(b.painel(tabelas, inicio=P[27], fim=P[35]), CFG, conta, capital_inicial=D("1500"))
    with pytest.raises(RuntimeError, match="deslistagem de OGXP3: .* antes do primeiro pregão carregado"):
        motor.rodar([])


def test_saida_agendada_no_ultimo_pregao_fica_na_trilha():
    """Prazo de 1 pregão vencido no 3, último pregão da Rodada: a saída agendada para o 4 não some da trilha."""
    resultado = Motor(b.painel(fim=P[3]), CFG).rodar([b.ordem("PETR4", P[2], stop=D("19"), prazo_pregoes=1)])
    assert [x.lado for x in resultado.execucoes] == ["compra"]
    (adiada,) = [e for e in resultado.eventos if e.tipo == "saida_adiada"]
    assert (adiada.data, adiada.ativo) == (P[3], "PETR4")
    assert adiada.detalhe == "saída por prazo: a Rodada terminou antes do leilão de execução"
    assert [e.tipo for e in resultado.eventos][-2:] == ["saida_agendada", "saida_adiada"]
