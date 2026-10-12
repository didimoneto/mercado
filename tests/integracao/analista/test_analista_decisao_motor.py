"""Decisão → Ordens → motor no mercado de brinquedo (PRD 3): as Decisões válidas em D, convertidas por
`analista.conversao`, são aceitas pelo `receber_ordens` do motor (nenhuma recusa) e as posições que abrem e fecham
são as que a Decisão pediu. O contexto de D vem da própria visão do motor (`contexto_do_pregao`) e a Conta da
`ContaView` no fechamento de D, como a Rodada vai montar (ADR 0011)."""

from __future__ import annotations

from datetime import date
from decimal import Decimal

import pytest
from fixtures import mercado_brinquedo as b

from mercado.analista.conversao import para_ordens
from mercado.analista.decisao import DecisaoInvalida
from mercado.analista.regras import ContextoDecisao, Validacao, contexto_do_pregao, validar
from mercado.analista.render import decisao_md
from mercado.backtest.config import cfg_backtest_padrao
from mercado.backtest.motor import Motor
from mercado.snapshot.conta import ContaView, conta_view

CFG = cfg_backtest_padrao()
P = b.PREGOES


def _contexto(motor: Motor, t: date, teses: dict[str, str]) -> ContextoDecisao:
    conta = conta_view(motor.conta, t, motor.estado().precos_fechamento, CFG, pregoes=P[: P.index(t) + 1], teses=teses)
    return contexto_do_pregao(motor.painel.em(t), conta, CFG)


def _nova(instrumento: str, ativo: str, series: list[str], stop: float, alvo: float, referencia: str = "objeto"):
    return {
        "instrumento": instrumento, "ativo": ativo, "series": series, "stop": stop, "alvo": alvo,
        "referencia_gatilho": referencia, "conviccao": 3, "prazo_pregoes": 30, "tese": f"tese {instrumento}",
        "invalidacao": f"invalidação {instrumento}",
    }  # fmt: skip


DECISAO_ABERTURA = {
    "versao": 1,
    "cenario": "PETR4 em alta lenta.",
    "revisao": [],
    "novas": [
        _nova("acao", "PETR4", [], 19.0, 22.0),
        _nova("call", "PETR4", ["PETRC21"], 19.5, 21.5),
        _nova("trava_alta", "PETR4", ["PETRC21", "PETRC22"], 0.2, 0.8, "premio"),
    ],
}
"""Em P[1] (PETR4 a 20.05). PETRC21 só negocia nos pregões pares: as aberturas executam em P[2]."""


def _decisao_revisao(ids: dict[str, str]) -> dict[str, object]:
    """Em P[9] (PETR4 a 20.45, BOVA11 a 60.90); a execução é em P[10]."""
    return {
        "versao": 1,
        "cenario": "Revisão depois de duas semanas.",
        "revisao": [
            {"id_posicao": ids["acao"], "acao": "ajustar", "novo_stop": 19.6, "justificativa": "subir o stop"},
            {"id_posicao": ids["call"], "acao": "fechar", "justificativa": "realizar a call"},
            {"id_posicao": ids["trava_alta"], "acao": "manter", "justificativa": "trava no caminho"},
        ],
        "novas": [
            _nova("acao", "BOVA11", [], 59.0, 64.0),
            _nova("venda_coberta", "PETR4", ["PETRC22"], 19.0, 22.0),
            _nova("put", "PETR4", ["PETRO20"], 0.4, 1.2, "premio"),
        ],
        "notas_vault": ["opcoes/travas"],
    }


@pytest.fixture(scope="module")
def rodada() -> dict[str, object]:
    motor = Motor.novo(b.painel(), CFG)
    teses: dict[str, str] = {}
    registro: dict[str, object] = {}
    for t in P[:13]:
        motor.processar_ate_fechamento(t)
        ordens = []
        if t == P[1]:
            ctx = _contexto(motor, t, teses)
            v = validar(DECISAO_ABERTURA, ctx)
            assert v.valida, v.mensagem()
            ordens = para_ordens(v)
            teses |= {o.id_tese: o.tese for o in ordens}
            registro["abertura"] = ordens
        if t == P[9]:
            ctx = _contexto(motor, t, teses)
            ids = {p.instrumento: p.id_posicao for p in ctx.conta.posicoes}
            v = validar(_decisao_revisao(ids), ctx)
            assert v.valida, v.mensagem()
            ordens = para_ordens(v)
            registro |= {"revisao": ordens, "ids": ids, "md": decisao_md(v.decisao, t, ctx.conta)}
            registro["invalida"] = _decisao_invalida(ctx, ids)
        if t == P[11]:
            registro["fechar_coberta"] = _fechar_acoes_cobertas(_contexto(motor, t, teses))
        motor.receber_ordens(t, ordens)
    registro["motor"] = motor
    return registro


def _decisao_invalida(ctx: ContextoDecisao, ids: dict[str, str]) -> DecisaoInvalida:
    """A mesma revisão com a call esquecida e um stop do lado errado: nada é convertido."""
    bruta = _decisao_revisao(ids)
    bruta["revisao"] = bruta["revisao"][:1] + bruta["revisao"][2:]
    bruta["novas"] = [_nova("acao", "VALE3", [], 40.0, 42.0)]
    with pytest.raises(DecisaoInvalida) as erro:
        para_ordens(validar(bruta, ctx))
    return erro.value


def _fechar_acoes_cobertas(ctx: ContextoDecisao) -> Validacao:
    """Em P[11], com a venda coberta de PETR4 já executada: fechar as ações de PETR4 (que a cobrem) é inválido."""
    revisoes = [
        {"id_posicao": p.id_posicao, "acao": "fechar" if (p.instrumento, p.ativo) == ("acao", "PETR4") else "manter",
         "justificativa": "revisão"}
        for p in ctx.conta.posicoes
    ]  # fmt: skip
    return validar({"versao": 1, "cenario": "Realizar PETR4.", "revisao": revisoes, "novas": []}, ctx)


def test_ordens_da_decisao_aceitas_pelo_motor(rodada):
    motor: Motor = rodada["motor"]
    assert motor.recusadas == []
    assert [o.acao for o in rodada["abertura"]] == ["abrir"] * 3
    assert [o.acao for o in rodada["revisao"]] == ["ajustar", "fechar", "abrir", "abrir", "abrir"]


def test_posicoes_seguem_as_decisoes(rodada):
    motor: Motor = rodada["motor"]
    ids: dict[str, str] = rodada["ids"]
    conta = motor.conta
    abertura, revisao = P[1].isoformat(), P[9].isoformat()
    assert ids == {"acao": f"{abertura}-1-PETR4", "call": f"{abertura}-2-PETR4", "trava_alta": f"{abertura}-3-PETR4"}
    assert set(conta.estruturas) == {f"{abertura}-3-PETR4", f"{revisao}-2-PETR4", f"{revisao}-3-PETR4"}
    assert conta.estruturas[f"{revisao}-2-PETR4"].instrumento == "venda_coberta"
    assert conta.estruturas[f"{revisao}-3-PETR4"].instrumento == "put"
    assert set(conta.posicoes) == {"PETR4", "BOVA11"}
    assert conta.posicoes["PETR4"].gatilhos.stop == Decimal("19.6")
    assert conta.posicoes["PETR4"].id_tese == ids["acao"]
    fechou = [x for x in motor.execucoes if x.id_tese == ids["call"]]
    assert [x.data for x in fechou] == [P[2], P[10]]


def test_decisao_invalida_nao_chega_ao_motor(rodada):
    erros = [str(e) for e in rodada["invalida"].erros]
    assert erros == [
        f"revisao: posição aberta '{rodada['ids']['call']}' (call PETR4) sem revisão: toda posição aberta precisa "
        "de manter, ajustar ou fechar",
        "novas[0]: stop 40.0 não fica abaixo do preço de referência 39.64 (referência = o fechamento do "
        "objeto/ativo em 2012-01-13: 39.64; acao ganha com a alta da referência)",
    ]


def test_markdown_da_revisao(rodada):
    md: str = rodada["md"]
    assert f"### {P[1].isoformat()}-2-PETR4: call PETR4 (+PETRC21)\n\n- **Decisão:** Fechar" in md
    assert "### 2. venda_coberta PETR4 (PETRC22)" in md


def test_contexto_do_pregao_exige_a_conta_do_mesmo_d():
    painel = b.painel()
    conta = ContaView.vazia(P[1], CFG)
    with pytest.raises(ValueError, match="visão do pregão 2012-01-02 com a Conta de 2012-01-03"):
        contexto_do_pregao(painel.em(P[0]), conta, CFG)


def test_fechar_acoes_que_cobrem_a_venda_coberta_e_invalido(rodada):
    v: Validacao = rodada["fechar_coberta"]
    ids = rodada["ids"]
    venda = f"{P[9].isoformat()}-2-PETR4"
    acoes = rodada["motor"].conta.posicoes["PETR4"].quantidade
    cobertas = rodada["motor"].conta.estruturas[venda].quantidade
    assert not v.valida
    assert [str(e) for e in v.erros] == [
        f"revisao[0]: fechar PETR4: {cobertas} das {acoes} ações cobrem a venda coberta {venda}; recompre a venda "
        "coberta antes (fechá-la nesta Decisão só executa no pregão seguinte) ou mantenha as ações"
    ]
    assert ids["acao"] < venda  # `revisao[0]`: as posições da Conta vêm ordenadas pelo id, e a ação abriu antes
