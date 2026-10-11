"""Motor: ordem fixa dos 10 passos, as duas fases do pregão, fila de Ordens, CDI e registro de eventos."""

from __future__ import annotations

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
        b.ordem("PETR4", P[0], stop=D("19.90"), alvo=D("25"), conviccao=1),
        b.ordem("PETR4", P[3], acao="ajustar", stop=D("0.01"), conviccao=1),
        b.ordem("PETR4", P[4], acao="ajustar", prazo_pregoes=7),
    ]
    resultado = Motor(b.painel(fim=P[5]), CFG).rodar(ordens)
    (recusada,) = resultado.recusadas
    assert recusada.ordem == ordens[1] and recusada.motivo.startswith("stop afrouxado de 19.90 para 0.01")
    posicao = resultado.conta.posicoes["PETR4"]
    assert posicao.gatilhos == Gatilhos(D("19.90"), D("25"), 7)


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
