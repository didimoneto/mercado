"""`Motor.avancar` (Paper trading, RF-38): idempotência no mesmo pregão, recusa de pregão fora de ordem, as duas fases
(ADR 0011) e a equivalência com `rodar` quando cada pregão roda num motor novo retomado do JSON do estado."""

from __future__ import annotations

from collections import defaultdict
from dataclasses import fields
from datetime import date

import pytest
from fixtures import mercado_brinquedo as b

from mercado.backtest.config import cfg_backtest_padrao
from mercado.backtest.estado import (
    EstadoMotor,
    OrdensDeVariosPregoes,
    OrdensDivergentes,
    PregaoForaDeOrdem,
    estado_de_json,
    estado_para_json,
    plano,
)
from mercado.backtest.motor import Motor, _Pregao
from mercado.backtest.ordens import Ordem
from mercado.backtest.resultado import ResultadoRodada

CFG = cfg_backtest_padrao()
P = b.PREGOES
QUADROS = b.quadros()


def _ordens() -> list[Ordem]:
    return sorted([*b.ordens_ir(), *b.ordens_opcoes(), *b.ordens_eventos()], key=lambda o: o.data_decisao)


def _por_data(ordens: list[Ordem]) -> dict[date, list[Ordem]]:
    por_data: dict[date, list[Ordem]] = defaultdict(list)
    for o in ordens:
        por_data[o.data_decisao].append(o)
    return por_data


def _historico(motor: Motor) -> tuple[int, ...]:
    return (len(motor.patrimonio), len(motor.execucoes), len(motor.eventos), len(motor.posicoes))


def test_avancar_duas_vezes_no_mesmo_pregao_nao_muda_nada():
    motor = Motor.novo(b.painel(), CFG)
    ordem = b.ordem("PETR4", P[0], stop=b._d("19.00"))
    motor.avancar(P[0], [ordem])
    estado, historico = estado_para_json(motor.estado()), _historico(motor)
    conta = motor.avancar(P[0], [ordem])
    assert conta is motor.conta
    assert estado_para_json(motor.estado()) == estado and _historico(motor) == historico
    motor.avancar(P[1], [])
    motor.avancar(P[1], [])
    assert motor.execucoes[-1].data == P[1] and len(motor.execucoes) == 1


def test_avancar_de_novo_com_outras_ordens_e_recusado():
    motor = Motor.novo(b.painel(), CFG)
    motor.avancar(P[0], [b.ordem("PETR4", P[0], stop=b._d("19.00"))])
    with pytest.raises(OrdensDivergentes, match="já recebeu outras Ordens"):
        motor.avancar(P[0], [])
    with pytest.raises(OrdensDivergentes):
        motor.avancar(P[0], [b.ordem("PETR4", P[0], stop=b._d("18.00"))])


def test_avancar_recusa_pregao_anterior_ou_pulado():
    motor = Motor.novo(b.painel(), CFG)
    motor.avancar(P[0], [])
    motor.avancar(P[1], [])
    with pytest.raises(ValueError, match="já foi processado"):
        motor.avancar(P[0], [])
    with pytest.raises(PregaoForaDeOrdem, match=f"{P[3]} não é o pregão seguinte a {P[1]}"):
        motor.avancar(P[3], [])
    assert motor.estado().ultimo_fechamento == P[1]


def test_avancar_completa_o_pregao_parado_no_fechamento():
    """As duas fases (ADR 0011): o analista decide com a Conta do fechamento e `avancar` só recebe as Ordens."""
    motor = Motor.novo(b.painel(), CFG)
    conta = motor.processar_ate_fechamento(P[0])
    assert conta.caixa == b.CAPITAL
    ordem = b.ordem("PETR4", P[0], stop=b._d("19.00"))
    motor.avancar(P[0], [ordem])
    assert motor.estado().ultimo_recebimento == P[0] and len(motor.patrimonio) == 1
    motor.avancar(P[1], [])
    assert [x.data for x in motor.execucoes] == [P[1]]


def test_retomar_parado_no_fechamento_recebe_as_ordens():
    motor = Motor.novo(b.painel(), CFG)
    motor.avancar(P[0], [])
    motor.processar_ate_fechamento(P[1])
    retomado = Motor.retomar(b.painel(fim=P[1]), estado_de_json(estado_para_json(motor.estado())))
    retomado.receber_ordens(P[1], [b.ordem("PETR4", P[1], stop=b._d("19.00"))])
    motor.receber_ordens(P[1], [b.ordem("PETR4", P[1], stop=b._d("19.00"))])
    assert retomado.estado() == motor.estado()
    assert retomado.eventos == motor.eventos[-len(retomado.eventos) :]


def _rodar_pregao_a_pregao(ordens: list[Ordem]) -> tuple[list[Motor], Motor]:
    """Cada pregão num motor novo, retomado do JSON do estado anterior, com um painel aberto só até o pregão."""
    por_data = _por_data(ordens)
    motores: list[Motor] = []
    estado = Motor.novo(b.painel(QUADROS, fim=P[0]), CFG).estado()
    for t in P:
        motor = Motor.retomar(b.painel(QUADROS, fim=t), estado_de_json(estado_para_json(estado)))
        motor.avancar(t, por_data.get(t, []))
        motores.append(motor)
        estado = motor.estado()
    return motores, motor


@pytest.mark.parametrize(
    ("ordens", "tipos_esperados"),
    [
        pytest.param(
            _ordens(),
            {"execucao", "provento_credito", "evento_corporativo", "vencimento", "ir_pagamento", "marcacao_modelo"},
            id="ir-opcoes-eventos",
        ),
        pytest.param(b.ordens_eventos(), {"deslistagem", "saida_adiada", "prazo_vencido", "gatilho"}, id="eventos"),
    ],
)
def test_avancar_pregao_a_pregao_igual_a_rodar(ordens: list[Ordem], tipos_esperados: set[str]):
    rodada: ResultadoRodada = Motor.novo(b.painel(QUADROS), CFG).rodar(ordens)
    # Nada pendente no fim: o fechamento da Rodada (que o Paper trading não tem) não acrescenta nada aqui.
    assert not [e for e in rodada.eventos if "a Rodada terminou" in e.detalhe]
    motores, ultimo = _rodar_pregao_a_pregao(ordens)

    def juntar(campo: str) -> tuple[object, ...]:
        return tuple(x for m in motores for x in getattr(m, campo))

    assert juntar("patrimonio") == rodada.patrimonio
    assert juntar("execucoes") == rodada.execucoes
    assert juntar("eventos") == rodada.eventos
    assert juntar("posicoes") == rodada.posicoes
    assert juntar("nao_executadas") == rodada.nao_executadas
    assert juntar("recusadas") == rodada.recusadas
    assert juntar("creditos") == rodada.creditos
    assert juntar("ajustes_corporativos") == rodada.ajustes_corporativos
    assert juntar("apuracoes_ir") == rodada.apuracoes_ir
    assert juntar("pagamentos_ir") == rodada.pagamentos_ir
    assert tuple(f for m in motores for f in m.opcoes.fatos) == rodada.fatos_opcoes
    assert ultimo.conta == rodada.conta
    assert ultimo.ordens_recebidas == rodada.ordens_recebidas
    assert ultimo.opcoes.marcacoes_por_modelo == rodada.marcacoes_por_modelo
    # Os casos passam por execuções de ações e opções, eventos, proventos, IR pago, vencimento e deslistagem.
    assert tipos_esperados <= {e.tipo for e in rodada.eventos}


def test_retomado_continua_o_resultado_do_capital_inicial():
    motor = Motor.novo(b.painel(), CFG)
    motor.avancar(P[0], [b.ordem("PETR4", P[0], stop=b._d("19.00"))])
    motor.avancar(P[1], [])
    retomado = Motor.retomar(b.painel(fim=P[2]), motor.estado())
    retomado.avancar(P[2], [])
    resultado = retomado.resultado()
    assert resultado.capital_inicial == b.CAPITAL and resultado.inicio == resultado.fim == P[2]


def test_estado_e_a_entrada_canonica_do_motor():
    """`Motor.novo(painel, estado)` assume o estado (o mesmo objeto); `retomar` é isso sobre uma cópia; com as Regras, o
    motor parte de `EstadoMotor.inicial`."""
    assert Motor.novo(b.painel(), CFG).estado() == EstadoMotor.inicial(CFG)
    estado = EstadoMotor.inicial(CFG)
    motor = Motor(b.painel(), estado)
    motor.avancar(P[0], [b.ordem("PETR4", P[0], stop=b._d("19.00"))])
    assert estado.ultimo_fechamento == P[0] and estado == motor.estado()
    retomado = Motor.retomar(b.painel(), estado)
    retomado.avancar(P[1], [])
    assert estado.ultimo_fechamento == P[0] and retomado.estado().ultimo_fechamento == P[1]


# --- as fases num lugar só (`estado.plano`) ---------------------------------------------------------------------------


def _estado_em(fase: str) -> EstadoMotor:
    """Estado de um motor `nova`, parado no fechamento de P[1] (`no_fechamento`) ou com P[1] completo com uma Ordem."""
    motor = Motor.novo(b.painel(), CFG)
    if fase != "nova":
        motor.avancar(P[0], [])
        motor.processar_ate_fechamento(P[1])
        if fase == "completa":
            motor.receber_ordens(P[1], [ORDEM_P1])
    estado = motor.estado()
    assert estado.fase == fase
    return estado


ORDEM_P1 = b.ordem("PETR4", P[1], stop=b._d("19.00"))


@pytest.mark.parametrize(
    ("fase", "ordens", "pregao", "esperado"),
    [
        ("nova", None, None, (P[0], "fechamento")),
        ("nova", [], P[0], (P[0], "pregao")),
        ("nova", [b.ordem("PETR4", P[0])], None, (P[0], "pregao")),
        ("no_fechamento", None, None, (P[1], "nada")),
        ("no_fechamento", None, P[1], (P[1], "nada")),
        ("no_fechamento", [], None, (P[1], "ordens")),
        ("no_fechamento", [ORDEM_P1], None, (P[1], "ordens")),
        ("completa", None, None, (P[2], "fechamento")),
        ("completa", None, P[1], (P[1], "nada")),
        ("completa", [ORDEM_P1], None, (P[1], "nada")),
        ("completa", [], P[2], (P[2], "pregao")),
        ("completa", [b.ordem("PETR4", P[2])], None, (P[2], "pregao")),
    ],
)
def test_plano(fase: str, ordens: list[Ordem] | None, pregao: date | None, esperado: tuple[date, str]):
    seguinte = {"nova": P[0], "no_fechamento": P[2], "completa": P[2]}[fase]
    feito = plano(_estado_em(fase), ordens, pregao, seguinte=lambda: seguinte)
    assert (feito.pregao, feito.feito) == esperado


@pytest.mark.parametrize(
    ("fase", "ordens", "pregao", "erro", "mensagem"),
    [
        ("nova", [], None, PregaoForaDeOrdem, "informe o pregão"),
        ("nova", None, P[1], PregaoForaDeOrdem, f"é {P[0]}, não {P[1]}"),
        ("no_fechamento", None, P[2], PregaoForaDeOrdem, "receba as Ordens"),
        ("no_fechamento", [b.ordem("PETR4", P[2])], None, PregaoForaDeOrdem, "receba as Ordens"),
        ("no_fechamento", [], P[0], PregaoForaDeOrdem, "já foi processado"),
        ("completa", [], None, OrdensDivergentes, "outras Ordens"),
        ("completa", [ORDEM_P1, b.ordem("VALE3", P[2])], None, OrdensDeVariosPregoes, "2 Datas"),
        ("completa", None, P[3], PregaoForaDeOrdem, f"é {P[2]}, não {P[3]}"),
    ],
)
def test_plano_recusa(fase: str, ordens: list[Ordem] | None, pregao: date | None, erro: type, mensagem: str):
    seguinte = {"nova": P[0], "no_fechamento": P[2], "completa": P[2]}[fase]
    with pytest.raises(erro, match=mensagem):
        plano(_estado_em(fase), ordens, pregao, seguinte=lambda: seguinte)


def test_plano_le_o_seguinte_so_quando_precisa():
    def sem_calendario() -> date:
        raise AssertionError("o pregão seguinte não devia ser lido")

    assert plano(_estado_em("completa"), [ORDEM_P1], seguinte=sem_calendario).feito == "nada"
    assert plano(_estado_em("no_fechamento"), [], seguinte=sem_calendario).feito == "ordens"


def test_estado_do_motor_e_um_objeto_so():
    """O que passa de um pregão ao outro vive só no `EstadoMotor` (o motor e o orquestrador de opções o dividem): um
    atributo novo no motor ou no `_Pregao` precisa ser declarado aqui — o que o pregão seguinte lê vai para o
    `EstadoMotor` (e para o JSON), senão o Paper trading diverge da Rodada sem aviso."""
    motor = Motor.novo(b.painel(), CFG)
    motor.avancar(P[0], [b.ordem("PETR4", P[0], stop=b._d("19.00"))])
    motor.processar_ate_fechamento(P[1])
    assert motor.opcoes.estado is motor._estado and motor.conta is motor._estado.conta is motor.opcoes.conta
    historico = {
        "patrimonio",
        "execucoes",
        "nao_executadas",
        "recusadas",
        "eventos",
        "creditos",
        "ajustes_corporativos",
        "apuracoes_ir",
        "pagamentos_ir",
        "posicoes",
    }
    assert set(vars(motor)) == historico | {
        "painel",
        "ultimo_pregao_do_mes",
        "_estado",
        "opcoes",
        "_pregao",
        "_fim_da_rodada",
        "_visao",
    }
    assert {f.name for f in fields(_Pregao)} == {"execucoes_antes", "fracoes", "extremos", "cdi", "rendimento"}
    assert set(vars(motor.opcoes)) == {"estado", "fato", "execucao", "nao_executada", "contar_pregoes", "fatos"}
    retomado = Motor.retomar(b.painel(fim=P[1]), motor.estado())
    assert retomado.estado() == motor.estado() and retomado._estado is not motor._estado
