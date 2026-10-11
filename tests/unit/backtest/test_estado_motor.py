"""Estado do motor entre pregões (`backtest.estado`): ida e volta pelo JSON em todo pregão do brinquedo, com todos os
tipos de estado (fila, saídas, estruturas, direitos, IR), e recusa de JSON que não é estado."""

from __future__ import annotations

import dataclasses
import json
from decimal import Decimal

import pytest
from fixtures import mercado_brinquedo as b

from mercado.backtest.config import cfg_backtest_padrao
from mercado.backtest.estado import (
    VERSAO_ESTADO,
    EstadoInvalido,
    EstadoMotor,
    estado_de_json,
    estado_para_json,
)
from mercado.backtest.motor import Motor
from mercado.backtest.ordens import Ordem
from mercado.backtest.risco import Abertura, AberturaEstrutura, Fechamento, FechamentoEstrutura

CFG = cfg_backtest_padrao()
P = b.PREGOES


def _ordens() -> list[Ordem]:
    return [
        *b.ordens_ir(),
        *b.ordens_opcoes(),
        *b.ordens_eventos(),
        b.ordem("PETR4", P[30], acao="fechar", id_tese="acoes-vc"),  # fechamento de ação na fila
        b.ordem("PETR4", P[20], instrumento="call", acao="fechar", series=("PETRC21",), id_tese="call"),
    ]


def _estados() -> list[EstadoMotor]:
    """O estado no fechamento (antes das Ordens) e no fim de cada pregão do brinquedo com todas as Ordens."""
    motor = Motor.novo(b.painel(), CFG)
    por_data: dict = {}
    for o in _ordens():
        por_data.setdefault(o.data_decisao, []).append(o)
    estados = []
    for t in P:
        motor.processar_ate_fechamento(t)
        estados.append(motor.estado())
        motor.receber_ordens(t, por_data.get(t, []))
        estados.append(motor.estado())
    return estados


@pytest.fixture(scope="module")
def estados() -> list[EstadoMotor]:
    return _estados()


def test_ida_e_volta_em_todo_pregao(estados: list[EstadoMotor]):
    for estado in estados:
        texto = estado_para_json(estado)
        de_volta = estado_de_json(texto)
        assert de_volta == estado
        assert estado_para_json(de_volta) == texto  # mesmos bytes


def test_estados_cobrem_todos_os_tipos(estados: list[EstadoMotor]):
    """A ida e volta acima passa por cada parte do estado com conteúdo (não só vazia)."""
    tipos_na_fila = {type(a) for e in estados for a in e.fila}
    assert tipos_na_fila == {Abertura, Fechamento, AberturaEstrutura, FechamentoEstrutura}
    assert any(e.saidas for e in estados)
    assert any(e.encerramentos_opcoes for e in estados)
    assert any(e.conta.estruturas for e in estados)
    assert any(e.conta.direitos for e in estados)
    assert any(e.conta.ir_pendente for e in estados)
    assert any(v > 0 for e in estados for v in e.conta.prejuizos.values())
    assert any(e.pregoes_ir_do_mes and any(p.operacoes for p in e.pregoes_ir_do_mes) for e in estados)
    assert any(e.ultimo_fechamento != e.ultimo_recebimento for e in estados)  # parado no fechamento
    assert estados[-1].marcacoes_por_modelo > 0 and estados[-1].ordens_recebidas == len(_ordens())


def test_decimal_volta_exato_com_expoente(estados: list[EstadoMotor]):
    estado = dataclasses.replace(estados[-1], caixa_fechamento_anterior=Decimal("1.2300E-12"))
    de_volta = estado_de_json(estado_para_json(estado))
    assert str(de_volta.caixa_fechamento_anterior) == "1.2300E-12"


def test_caixa_com_cdi_sem_arredondar_volta_exato(estados: list[EstadoMotor]):
    caixa = estados[-1].conta.caixa
    assert caixa.as_tuple().exponent < -2  # o CDI entra sem arredondar
    assert estado_de_json(estado_para_json(estados[-1])).conta.caixa.as_tuple() == caixa.as_tuple()


def _json(estado: EstadoMotor) -> dict:
    dados: dict = json.loads(estado_para_json(estado))
    return dados


@pytest.mark.parametrize(
    ("estragar", "mensagem"),
    [
        (lambda d: d.update(versao=VERSAO_ESTADO + 1), "versão"),
        (lambda d: d["estado"].pop("fila"), "fila\n  Field required"),
        (lambda d: d["estado"].update(extra=1), "extra\n  Unexpected keyword argument"),
        (lambda d: d["estado"]["conta"]["posicoes"]["PETR4"].update(x=1), "PETR4.x\n  Unexpected keyword"),
        (lambda d: d["estado"].update(ordens_recebidas="3"), "valid integer"),
        (lambda d: d["estado"].update(capital_inicial=100000.5), "casas decimais"),
        (lambda d: d["estado"].update(capital_inicial="cem"), "valid decimal"),
        (lambda d: d["estado"].update(ultimo_fechamento="27/03/2012"), "valid date"),
        (lambda d: d["estado"]["conta"]["posicoes"]["PETR4"].update(quantidade=0), "PETR4 com quantidade 0"),
        (lambda d: d["estado"]["fila"][0].update(tipo="recusada"), "does not match any of the expected tags"),
        (lambda d: d["estado"]["fila"][0].pop("tipo"), "Unable to extract tag"),
        (lambda d: d["estado"]["cfg"].update(versao=""), "cfg.versao"),
    ],
)
def test_estado_invalido_e_recusado(estados: list[EstadoMotor], estragar, mensagem):  # type: ignore[no-untyped-def]
    com_tudo = next(e for e in estados if e.fila and "PETR4" in e.conta.posicoes)
    dados = _json(com_tudo)
    estragar(dados)
    with pytest.raises(EstadoInvalido, match=mensagem):
        estado_de_json(json.dumps(dados))


def test_estado_inicial_e_o_de_um_motor_novo():
    assert EstadoMotor.inicial(CFG) == Motor.novo(b.painel(), CFG).estado()


def test_texto_que_nao_e_estado():
    with pytest.raises(EstadoInvalido, match="não é JSON"):
        estado_de_json("{")
    with pytest.raises(EstadoInvalido, match="exatamente"):
        estado_de_json("[]")
