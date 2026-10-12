"""A Decisão (`analista.decisao`): o schema versionado (camada 1) e as regras de D (camada 2), um teste por regra,
cada violação com mensagem específica para a nova tentativa do analista."""

from __future__ import annotations

import json
from dataclasses import fields, replace
from datetime import date
from decimal import Decimal

import pytest
from fixtures import decisoes_analista as x

from mercado.analista.decisao import (
    ARQUIVO_SCHEMA_DECISAO,
    MAXIMO_NOVAS,
    Decisao,
    DecisaoInvalida,
    em_reais,
    ler_decisao,
)
from mercado.analista.regras import ContextoDecisao, RegrasDivergentes, regras, validar
from mercado.backtest.config import cfg_backtest_padrao
from mercado.backtest.conta import Conta
from mercado.snapshot.conta import _numeros_das_regras, conta_view
from mercado.vault.esquema_json import schema_de

# --- camada 1: schema ----------------------------------------------------------------------------------------------


def test_schema_versionado_e_gerado_do_modelo():
    """`schemas/decisao.v1.json` é o gerado de `Decisao` (regenere com `uv run python -m mercado.analista.decisao`)."""
    schema = json.loads(ARQUIVO_SCHEMA_DECISAO.read_text(encoding="utf-8"))
    assert schema == schema_de(Decisao)
    assert schema["additionalProperties"] is False
    assert set(schema["required"]) == {"versao", "cenario", "revisao", "novas"}
    novas = schema["properties"]["novas"]
    assert novas["maxItems"] == MAXIMO_NOVAS == 3
    item = novas["items"]
    assert item["additionalProperties"] is False
    assert item["properties"]["conviccao"] == {"maximum": 5, "minimum": 1, "type": "integer"}
    assert item["properties"]["prazo_pregoes"]["minimum"] == 1
    assert set(item["required"]) >= {
        "instrumento",
        "ativo",
        "stop",
        "alvo",
        "referencia_gatilho",
        "tese",
        "invalidacao",
    }
    assert schema["properties"]["revisao"]["items"]["properties"]["acao"]["enum"] == ["manter", "ajustar", "fechar"]
    assert "$defs" not in json.dumps(schema) and "$ref" not in json.dumps(schema)


def test_decisao_valida_le_de_texto_e_de_dicionario():
    bruta = x.bruta()
    assert ler_decisao(json.dumps(bruta)) == ler_decisao(bruta) == Decisao.model_validate(bruta)


def test_nenhuma_operacao_nova_e_decisao_valida():
    v = validar(x.bruta(novas=[]), x.contexto())
    assert v.valida and v.decisao is not None and v.decisao.novas == ()


def _erros_de_schema(bruta: object) -> list[str]:
    with pytest.raises(DecisaoInvalida) as erro:
        ler_decisao(bruta)
    return [str(e) for e in erro.value.erros]


def test_schema_mais_de_tres_novas():
    assert _erros_de_schema(x.bruta(novas=[x.nova()] * 4)) == [
        "novas: no máximo 3 operações novas por Decisão (vieram 4)"
    ]


@pytest.mark.parametrize(("conviccao", "mensagem"), [(0, "maior ou igual a 1"), (6, "menor ou igual a 5")])
def test_schema_conviccao_de_1_a_5(conviccao: int, mensagem: str):
    assert _erros_de_schema(x.bruta(novas=[x.nova(conviccao=conviccao)])) == [
        f"novas[0].conviccao: precisa ser {mensagem}"
    ]


@pytest.mark.parametrize("prazo", [0, -3])
def test_schema_prazo_maior_que_zero(prazo: int):
    assert _erros_de_schema(x.bruta(novas=[x.nova(prazo_pregoes=prazo)])) == [
        "novas[0].prazo_pregoes: precisa ser maior ou igual a 1"
    ]


def test_schema_campos_obrigatorios_extras_e_valores_fora_da_lista():
    bruta = x.bruta(novas=[x.nova(instrumento="futuro", tese="")], extra=1)
    del bruta["cenario"]
    erros = _erros_de_schema(bruta)
    assert "cenario: campo obrigatório ausente" in erros
    assert "extra: campo que não existe na Decisão v1" in erros
    assert any(e.startswith("novas[0].instrumento: valor 'futuro' inválido; use 'acao'") for e in erros)
    assert "novas[0].tese: texto vazio" in erros


def test_schema_stop_nao_positivo_e_json_quebrado():
    assert _erros_de_schema(x.bruta(novas=[x.nova(stop=0)])) == ["novas[0].stop: precisa ser maior que 0"]
    (erro,) = _erros_de_schema('{"versao": 1,')
    assert erro.startswith("decisao: JSON inválido: EOF while parsing")


def test_validar_devolve_os_erros_de_schema_sem_decisao():
    v = validar(x.bruta(versao=2), x.contexto())
    assert not v.valida and v.decisao is None
    assert v.mensagem() == "- versao: valor 2 inválido; use 1"


# --- camada 2: regras de D -----------------------------------------------------------------------------------------


def _erros(ctx: ContextoDecisao | None = None, **campos: object) -> list[str]:
    return [str(e) for e in regras(x.decisao(**campos), ctx or x.contexto())]


def _com_posicoes() -> ContextoDecisao:
    return x.contexto(x.conta_com_posicoes())


def test_decisao_valida_sobre_carteira_revisada_inteira():
    ctx = _com_posicoes()
    assert _erros(ctx, revisoes=x.revisoes_manter(ctx.conta)) == []


def test_posicao_aberta_sem_revisao():
    ctx = _com_posicoes()
    revisoes = [r for r in x.revisoes_manter(ctx.conta) if r["id_posicao"] != "t-call"]
    assert _erros(ctx, revisoes=revisoes) == [
        "revisao: posição aberta 't-call' (call PETR4) sem revisão: toda posição aberta precisa de manter, ajustar "
        "ou fechar"
    ]


def test_posicao_revisada_duas_vezes():
    ctx = _com_posicoes()
    revisoes = [*x.revisoes_manter(ctx.conta), x.revisao("t-petr", "fechar")]
    assert _erros(ctx, revisoes=revisoes) == [
        "revisao: posição 't-petr' revisada 2 vezes: exatamente uma revisão por posição"
    ]


def test_revisao_de_posicao_que_nao_existe():
    assert _erros(revisoes=[x.revisao("t-fantasma")]) == [
        "revisao[0]: 't-fantasma' não é posição aberta em D (abertas: nenhuma)"
    ]


def test_novo_stop_so_em_ajustar():
    ctx = _com_posicoes()
    revisoes = [x.revisao("t-call"), x.revisao("t-petr", "fechar", novo_stop=19.5), x.revisao("t-tc")]
    assert _erros(ctx, revisoes=revisoes) == [
        "revisao[1]: novo_stop/novo_alvo só valem com acao 'ajustar' (veio 'fechar')"
    ]


def test_ajustar_sem_nada_novo():
    ctx = _com_posicoes()
    revisoes = [x.revisao("t-call"), x.revisao("t-petr", "ajustar"), x.revisao("t-tc")]
    assert _erros(ctx, revisoes=revisoes) == [
        "revisao[1]: ajustar sem novo_stop nem novo_alvo: para não mudar nada, use 'manter'"
    ]


def test_ajuste_de_acao_com_stop_acima_do_fechamento():
    ctx = _com_posicoes()
    revisoes = [x.revisao("t-call"), x.revisao("t-petr", "ajustar", novo_stop=21.5), x.revisao("t-tc")]
    assert _erros(ctx, revisoes=revisoes) == [
        "revisao[1]: stop 21.5 não fica abaixo do preço de referência 21.00 (referência = o fechamento do "
        "objeto/ativo em 2012-03-07: 21.00; a posição acao ganha com a alta da referência)"
    ]


def test_ajuste_so_do_alvo_confere_com_o_stop_atual():
    ctx = _com_posicoes()
    ok = [x.revisao("t-call"), x.revisao("t-petr", "ajustar", novo_alvo=25), x.revisao("t-tc")]
    assert _erros(ctx, revisoes=ok) == []
    errado = [x.revisao("t-call"), x.revisao("t-petr", "ajustar", novo_alvo=20.5), x.revisao("t-tc")]
    assert _erros(ctx, revisoes=errado)[0].startswith("revisao[1]: alvo 20.5 não fica acima do preço de referência")


def test_ajuste_de_trava_de_credito_pelo_premio_tem_stop_acima_do_custo_de_recompra():
    ctx = _com_posicoes()
    ok = [x.revisao("t-call"), x.revisao("t-petr"), x.revisao("t-tc", "ajustar", novo_stop=2.2)]
    assert _erros(ctx, revisoes=ok) == []
    errado = [x.revisao("t-call"), x.revisao("t-petr"), x.revisao("t-tc", "ajustar", novo_stop=1.5)]
    assert _erros(ctx, revisoes=errado) == [
        "revisao[2]: stop 1.5 não fica acima do preço de referência 1.60 (referência = o prêmio de referência em "
        "2012-03-07: 1.60; a posição trava_alta ganha com a queda da referência)"
    ]


def test_ajuste_de_call_pelo_objeto():
    ctx = _com_posicoes()
    errado = [x.revisao("t-call", "ajustar", novo_stop=21.2), x.revisao("t-petr"), x.revisao("t-tc")]
    assert _erros(ctx, revisoes=errado)[0].startswith("revisao[0]: stop 21.2 não fica abaixo do preço de referência 21")


def test_preco_com_mais_de_duas_casas():
    assert _erros(novas=[x.nova(stop=38.123)]) == [
        "novas[0].stop: 38.123 tem mais de 2 casas decimais (o tick é R$ 0,01)"
    ]
    assert em_reais(19.5) == Decimal("19.5") and em_reais(1e-2) == Decimal("0.01")


def test_acao_fora_do_universo():
    assert _erros(novas=[x.nova(ativo="OGXP3")]) == ["novas[0].ativo: OGXP3 fora do Universo em 2012-03-07"]


def test_instrumento_nao_permitido_pelas_regras_de_risco():
    cfg = cfg_backtest_padrao()
    cfg = cfg.model_copy(update={"risco": cfg.risco.model_copy(update={"instrumentos_permitidos": ["acao", "call"]})})
    ctx = x.contexto(x.conta_vazia(cfg), cfg)
    assert _erros(ctx, novas=[x.nova(instrumento="put", ativo="PETR4", series=["PETRO20"], stop=22, alvo=19)]) == [
        "novas[0].instrumento: put não é permitido (permitidos: acao, call)"
    ]


@pytest.mark.parametrize(
    "regra",
    [
        {"instrumentos_permitidos": ["acao", "call"]},
        {"fator_conviccao": tuple(Decimal(f) for f in ("0.2", "0.4", "0.6", "0.8", "0.9"))},
        {"exigir_stop": False},
        {"teto_setor": Decimal("0.99")},
        {"teto_ativo": Decimal("0.99")},
        {"risco_por_operacao": Decimal("0.05")},
        {"premio_opcao_max": Decimal("0.05")},
        {"teto_premio_opcoes": Decimal("0.5")},
        {"exposicao_bruta_max": Decimal("0.5")},
    ],
)
def test_contexto_recusa_conta_montada_com_outras_regras(regra):
    """Toda Regra de risco que a `RiscoView` carrega (direto ou nos tetos calculados) é conferida contra o `cfg`."""
    padrao = cfg_backtest_padrao()
    outra = padrao.model_copy(update={"risco": padrao.risco.model_copy(update=regra)})
    assert outra.risco != padrao.risco
    for conta in (x.conta_com_posicoes(outra), x.conta_vazia(outra)):
        assert not conta.risco.das_regras(padrao) and conta.risco.das_regras(outra)
        with pytest.raises(RegrasDivergentes, match="outras Regras de risco"):
            x.contexto(conta, padrao)
    x.contexto(x.conta_com_posicoes(outra), outra)


def test_das_regras_confere_cada_campo_que_vem_das_regras():
    """`RiscoView.das_regras` e `conta_view` saem da mesma fonte (`_numeros_das_regras`): adulterar qualquer um dos
    campos derivados das Regras no quadro montado faz a conferência falhar."""
    cfg = cfg_backtest_padrao()
    conta = x.conta_com_posicoes(cfg)
    assert conta.risco.das_regras(cfg)
    numeros = _numeros_das_regras(
        conta.risco.patrimonio, conta.risco.exposicao_bruta, conta.risco.premios_investidos, cfg
    )
    assert set(numeros) <= {f.name for f in fields(conta.risco)}
    for campo, valor in numeros.items():
        if isinstance(valor, bool):
            outro: object = not valor
        elif isinstance(valor, tuple):
            outro = valor[:-1]
        else:
            outro = valor + Decimal("0.01")
        assert not replace(conta.risco, **{campo: outro}).das_regras(cfg), campo


def test_acoes_cobertas_vem_do_motor_e_nao_da_view(monkeypatch):
    """A `ContaView` grava `Conta.acoes_cobertas` do motor na montagem: se o motor mudar quem trava ações, a validação
    acompanha (não há uma segunda implementação na view)."""
    conta, precos = x.conta_motor(venda_coberta=True)
    view = conta_view(conta, x.D, precos, cfg_backtest_padrao(), pregoes=x.PREGOES)
    assert (view.acoes_cobertas("PETR4"), view.acoes_livres("PETR4")) == (400, 600)
    assert (view.acoes_cobertas("VALE3"), view.acoes_livres("VALE3")) == (0, 0)
    monkeypatch.setattr(Conta, "acoes_cobertas", lambda self, ativo: 1000 if ativo == "PETR4" else 0)
    travada = conta_view(conta, x.D, precos, cfg_backtest_padrao(), pregoes=x.PREGOES)
    assert (travada.acoes_cobertas("PETR4"), travada.acoes_livres("PETR4")) == (1000, 0)
    assert [p.acoes_cobertas for p in travada.posicoes if p.instrumento != "acao"] == [0, 0, 0]


def test_stop_do_lado_errado_numa_compra_de_acao():
    assert _erros(novas=[x.nova(stop=41, alvo=45)]) == [
        "novas[0]: stop 41.0 não fica abaixo do preço de referência 40.00 (referência = o fechamento do objeto/ativo "
        "em 2012-03-07: 40.00; acao ganha com a alta da referência)"
    ]


def test_alvo_do_lado_errado_numa_put_pelo_objeto():
    erros = _erros(novas=[x.nova(instrumento="put", ativo="PETR4", series=["PETRO20"], stop=22, alvo=21.5)])
    assert erros == [
        "novas[0]: alvo 21.5 não fica abaixo do preço de referência 21.00 (referência = o fechamento do objeto/ativo "
        "em 2012-03-07: 21.00; put ganha com a queda da referência)"
    ]


def test_venda_coberta_pelo_premio_ganha_com_a_queda_do_premio():
    ctx = _com_posicoes()
    revisoes = x.revisoes_manter(ctx.conta)
    certo = x.nova(instrumento="venda_coberta", ativo="PETR4", series=["PETRC22"], stop=0.8, alvo=0.1,
                   referencia_gatilho="premio")  # fmt: skip
    assert _erros(ctx, revisoes=revisoes, novas=[certo]) == []
    errado = {**certo, "stop": 0.3, "alvo": 0.6}
    assert _erros(ctx, revisoes=revisoes, novas=[errado]) == [
        "novas[0]: stop 0.3 não fica acima do preço de referência 0.40 (referência = o prêmio de referência em "
        "2012-03-07: 0.40; venda_coberta ganha com a queda da referência)"
    ]


def test_gatilho_pelo_premio_numa_acao():
    assert _erros(novas=[x.nova(referencia_gatilho="premio")]) == [
        "novas[0].referencia_gatilho: gatilho pelo prêmio só vale para opções"
    ]


def test_acao_com_series():
    assert _erros(novas=[x.nova(series=["PETRC21"])]) == ["novas[0].series: operação em ação não leva séries de opção"]


def test_opcao_sobre_objeto_fora_do_universo_de_opcoes():
    assert _erros(novas=[x.nova(instrumento="call", series=["VALEC40"])]) == [
        "novas[0].ativo: VALE3 não é objeto de opções do Universo em 2012-03-07"
    ]


@pytest.mark.parametrize(
    ("instrumento", "series", "mensagem"),
    [
        ("call", [], "call exige 1 série(s) de opção, vieram 0"),
        ("trava_alta", ["PETRC21"], "trava_alta exige 2 série(s) de opção, vieram 1"),
        ("trava_alta", ["PETRC21", "PETRC21"], "séries repetidas"),
        ("call", ["PETRO20"], "call precisa de uma call, PETRO20 é put"),
        ("trava_alta", ["PETRC21", "PETRO23"], "trava_alta com séries de tipos diferentes (call e put)"),
        ("call", ["PETRX99"], "série PETRX99 sem negócio até 2012-03-07 (ou já vencida)"),
        ("call", ["VALEC40"], "série VALEC40 é opção de VALE3, não de PETR4"),
        ("call", ["PETRA21"], "série PETRA21 vence em 2012-03-07: sem pregão para executar"),
    ],
)
def test_series_coerentes_com_o_instrumento(instrumento: str, series: list[str], mensagem: str):
    op = x.nova(instrumento=instrumento, ativo="PETR4", series=series, stop=19, alvo=23)
    assert _erros(novas=[op]) == [f"novas[0].series: {mensagem}"]


def test_trava_com_vencimentos_diferentes():
    outra = replace(x.SERIES["PETRC22"], ticker="PETRD22", vencimento=date(2012, 4, 16))
    ctx = ContextoDecisao.de_tabelas(
        x.conta_vazia(), universo=x.UNIVERSO, objetos_opcoes=x.OBJETOS, precos=x.PRECOS,
        series=(*x.SERIES.values(), outra), premios={**x.PREMIOS, "PETRD22": Decimal("0.70")},
        cfg=cfg_backtest_padrao(),
    )  # fmt: skip
    op = x.nova(instrumento="trava_alta", ativo="PETR4", series=["PETRC21", "PETRD22"], stop=19, alvo=23)
    assert _erros(ctx, novas=[op]) == [
        "novas[0].series: trava_alta com vencimentos diferentes (2012-03-19 e 2012-04-16)"
    ]


def test_serie_sem_premio_de_referencia():
    ctx = ContextoDecisao.de_tabelas(
        x.conta_vazia(), universo=x.UNIVERSO, objetos_opcoes=x.OBJETOS, precos=x.PRECOS,
        series=tuple(x.SERIES.values()), premios={**x.PREMIOS, "PETRC21": Decimal(0)}, cfg=cfg_backtest_padrao(),
    )  # fmt: skip
    op = x.nova(instrumento="call", ativo="PETR4", series=["PETRC21"], stop=19, alvo=23)
    assert _erros(ctx, novas=[op]) == ["novas[0].series: série PETRC21 sem prêmio de referência em D"]


def test_uma_posicao_por_ativo_em_acoes():
    ctx = _com_posicoes()
    revisoes = x.revisoes_manter(ctx.conta)
    assert _erros(ctx, revisoes=revisoes, novas=[x.nova(ativo="PETR4", stop=20, alvo=23)]) == [
        "novas[0].ativo: já há posição em PETR4 (t-petr): uma posição por ativo; ajuste a existente (fechar e reabrir "
        "no mesmo dia não vale)"
    ]
    assert _erros(novas=[x.nova(), x.nova(stop=39)]) == [
        "novas[0].ativo: 2 operações novas abrem VALE3: uma posição por ativo",
        "novas[1].ativo: 2 operações novas abrem VALE3: uma posição por ativo",
    ]


def test_venda_coberta_exige_acoes_na_carteira_que_ficam():
    op = x.nova(instrumento="venda_coberta", ativo="PETR4", series=["PETRC22"], stop=19, alvo=23)
    mensagem = (
        "novas[0].instrumento: venda coberta exige ações de PETR4 na carteira (que não estejam sendo fechadas nesta "
        "Decisão)"
    )
    assert _erros(novas=[op]) == [mensagem]
    ctx = _com_posicoes()
    fechando = [x.revisao("t-call"), x.revisao("t-petr", "fechar"), x.revisao("t-tc")]
    assert _erros(ctx, revisoes=fechando, novas=[op]) == [mensagem]
    assert _erros(ctx, revisoes=x.revisoes_manter(ctx.conta), novas=[op]) == []
    # Fechar uma estrutura sobre o mesmo objeto não fecha as ações: a venda coberta continua coberta.
    fechando_a_call = [x.revisao("t-call", "fechar"), x.revisao("t-petr"), x.revisao("t-tc")]
    assert _erros(ctx, revisoes=fechando_a_call, novas=[op]) == []


def test_varias_violacoes_sao_todas_reportadas():
    ctx = _com_posicoes()
    erros = _erros(ctx, revisoes=[x.revisao("t-call")], novas=[x.nova(ativo="OGXP3"), x.nova(stop=41)])
    assert len(erros) == 4
    assert erros[-2:] == [
        "novas[0].ativo: OGXP3 fora do Universo em 2012-03-07",
        "novas[1]: stop 41.0 não fica abaixo do preço de referência 40.00 (referência = o fechamento do objeto/ativo "
        "em 2012-03-07: 40.00; acao ganha com a alta da referência)",
    ]


def test_ajuste_de_estrutura_sem_a_serie_resolvida_em_d_e_erro_explicito():
    """A referência do `ajustar` de uma estrutura vem das séries vivas em D (como no motor); se uma não resolve, não
    há referência para conferir os gatilhos: erro explícito, sem adivinhar o sentido da trava."""
    ctx = ContextoDecisao.de_tabelas(
        x.conta_com_posicoes(), universo=x.UNIVERSO, precos=x.PRECOS, cfg=cfg_backtest_padrao()
    )
    revisoes = [x.revisao("t-call"), x.revisao("t-petr"), x.revisao("t-tc", "ajustar", novo_stop=2.2)]
    assert _erros(ctx, revisoes=revisoes) == [
        "revisao[2]: série PETRO20 da posição sem negócio até 2012-03-07 (ou já vencida): não há como conferir o ajuste"
    ]
    sem_premio = ContextoDecisao.de_tabelas(
        x.conta_com_posicoes(), universo=x.UNIVERSO, precos=x.PRECOS, series=tuple(x.SERIES.values()),
        premios={t: v for t, v in x.PREMIOS.items() if t != "PETRO23"}, cfg=cfg_backtest_padrao(),
    )  # fmt: skip
    assert _erros(sem_premio, revisoes=revisoes) == [
        "revisao[2]: série PETRO23 da posição sem prêmio de referência em 2012-03-07: não há como conferir o ajuste"
    ]
    # Pelo objeto, o prêmio não entra: a call ajusta só com a série resolvida e o preço do objeto.
    pela_call = [x.revisao("t-call", "ajustar", novo_stop=20.0), x.revisao("t-petr"), x.revisao("t-tc")]
    assert _erros(sem_premio, revisoes=pela_call) == []


def _com_venda_coberta() -> ContextoDecisao:
    return x.contexto(x.conta_com_posicoes(venda_coberta=True))


def test_fechar_acoes_que_cobrem_venda_coberta():
    """O motor só vende as ações livres (`risco.avaliar_ordem`): fechar a PETR4 com 400 das 1000 travadas pela venda
    coberta deixaria 400 em carteira; recomprar a venda coberta na mesma Decisão não libera nada até D+1."""
    ctx = _com_venda_coberta()
    mensagem = (
        "revisao[1]: fechar PETR4: 400 das 1000 ações cobrem a venda coberta t-vc; recompre a venda coberta antes "
        "(fechá-la nesta Decisão só executa no pregão seguinte) ou mantenha as ações"
    )
    fechar = [x.revisao("t-call"), x.revisao("t-petr", "fechar"), x.revisao("t-tc"), x.revisao("t-vc")]
    assert _erros(ctx, revisoes=fechar, novas=[]) == [mensagem]
    as_duas = [x.revisao("t-call"), x.revisao("t-petr", "fechar"), x.revisao("t-tc"), x.revisao("t-vc", "fechar")]
    assert _erros(ctx, revisoes=as_duas, novas=[]) == [mensagem]
    so_a_venda = [x.revisao("t-call"), x.revisao("t-petr"), x.revisao("t-tc"), x.revisao("t-vc", "fechar")]
    assert _erros(ctx, revisoes=so_a_venda, novas=[]) == []


def test_venda_coberta_nova_exige_acoes_livres():
    op = x.nova(instrumento="venda_coberta", ativo="PETR4", series=["PETRC21"], stop=1.2, alvo=0.3,
                referencia_gatilho="premio")  # fmt: skip
    ctx = _com_venda_coberta()
    revisoes = x.revisoes_manter(ctx.conta)
    assert _erros(ctx, revisoes=revisoes, novas=[op]) == []  # 600 livres
    conta, precos = x.conta_motor(venda_coberta=True)
    conta.estruturas["t-vc"] = replace(conta.estruturas["t-vc"], quantidade=1000)
    toda = x.contexto(conta_view(conta, x.D, precos, cfg_backtest_padrao(), pregoes=x.PREGOES))
    assert _erros(toda, revisoes=revisoes, novas=[op]) == [
        "novas[0].instrumento: venda coberta sem ações livres de PETR4: as 1000 ações já cobrem a venda coberta t-vc"
    ]


def test_stop_de_acao_afrouxado_alem_do_risco_da_conviccao_da_abertura():
    """Como o motor (`risco._avaliar_ajuste`): abaixar o stop só se 1000 × (21.00 − stop) couber no risco da convicção
    da abertura (4). Padrão: 100990.00 × 1% × 0.8 = 807.92; com 5% por operação, 4039.60."""
    revisoes = [x.revisao("t-call"), x.revisao("t-petr", "ajustar", novo_stop=18.5), x.revisao("t-tc")]
    assert _erros(_com_posicoes(), revisoes=revisoes) == [
        "revisao[1]: stop afrouxado de 19.00 para 18.5: perda até o stop (2500.00) passa do risco da operação da "
        "convicção da abertura (4: 807.92); afrouxe menos ou feche a posição"
    ]
    padrao = cfg_backtest_padrao()
    folgado = padrao.model_copy(
        update={"risco": padrao.risco.model_copy(update={"risco_por_operacao": Decimal("0.05")})}
    )
    ctx = ContextoDecisao.de_tabelas(
        x.conta_com_posicoes(folgado), universo=x.UNIVERSO, objetos_opcoes=x.OBJETOS, precos=x.PRECOS,
        series=tuple(x.SERIES.values()), premios=x.PREMIOS, cfg=folgado,
    )  # fmt: skip
    assert _erros(ctx, revisoes=revisoes) == []
    demais = [x.revisao("t-call"), x.revisao("t-petr", "ajustar", novo_stop=16), x.revisao("t-tc")]
    assert _erros(ctx, revisoes=demais)[0].startswith("revisao[1]: stop afrouxado de 19.00 para 16.0: perda até o stop")
