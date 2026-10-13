"""Decisão → Ordens v1 (`analista.conversao`): uma conversão por tipo de item, Tese e `id_tese` propagados, o gancho
do modo anonimizado e, por propriedade, que toda Decisão válida vira Ordens aceitas pelo contrato v1
(`schemas/ordem.v1.json` e a leitura de JSONL do motor) e pelo validador do motor (`risco.avaliar_ordem` sobre a
Conta real por trás da fixture, com uma venda coberta travando parte das ações)."""

from __future__ import annotations

import json
from dataclasses import dataclass
from decimal import Decimal
from typing import Any, cast

import pytest
from fixtures import decisoes_analista as x
from hypothesis import HealthCheck, given, settings
from hypothesis import strategies as st

from mercado.analista.conversao import IdTeseNova, id_tese_nova, ler_id_tese_nova, para_ordens
from mercado.analista.decisao import Decisao, DecisaoInvalida
from mercado.analista.regras import ContextoDecisao, Validacao, validar
from mercado.backtest.config import cfg_backtest_padrao
from mercado.backtest.ordens import ARQUIVO_SCHEMA_ORDEM, INSTRUMENTOS, Ordem, ler_ordens_de_texto, linha_jsonl
from mercado.backtest.painel import VisaoPregao
from mercado.backtest.risco import Comprometido, Fechamento, FechamentoEstrutura, Recusada, avaliar_ordem

D = x.D


def _ordens(ctx: ContextoDecisao | None = None, **campos: Any) -> list[Ordem]:
    ctx = ctx or x.contexto()
    return para_ordens(validar(x.decisao(**campos), ctx))


def _com_posicoes(*, venda_coberta: bool = False) -> ContextoDecisao:
    return x.contexto(x.conta_com_posicoes(venda_coberta=venda_coberta))


def test_manter_nao_gera_ordem():
    ctx = _com_posicoes()
    assert _ordens(ctx, revisoes=x.revisoes_manter(ctx.conta), novas=[]) == []


def test_nova_acao_vira_abrir_com_a_tese():
    (ordem,) = _ordens()
    assert ordem == Ordem(
        versao=1,
        data_decisao=D,
        id_tese="2012-03-07-1-VALE3",
        tese="minério em alta",
        acao="abrir",
        instrumento="acao",
        ativo="VALE3",
        series=(),
        stop=Decimal("38.0"),
        alvo=Decimal("45.5"),
        referencia_gatilho="objeto",
        conviccao=3,
        prazo_pregoes=20,
    )
    assert id_tese_nova(D, 1, "VALE3") == ordem.id_tese


@given(
    d=st.dates(),
    indice=st.integers(min_value=1, max_value=99),
    ativo=st.text(alphabet="ABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789-", min_size=1, max_size=12),
)
def test_id_tese_nova_ida_e_volta(d, indice: int, ativo: str):
    """O revisor liga trade → Decisão lendo o id (`revisor.treino`): `ler_id_tese_nova` desfaz `id_tese_nova`."""
    assert ler_id_tese_nova(id_tese_nova(d, indice, ativo)) == IdTeseNova(d, indice, ativo)


@pytest.mark.parametrize("id_tese", ["T-07", "2012-02-30-1-VALE3", "2012-03-07-VALE3", "2012-03-07-1-", "12-03-07-1-X"])
def test_id_fora_do_formato_nao_e_lido(id_tese: str):
    assert ler_id_tese_nova(id_tese) is None


def test_nova_estrutura_vira_abrir_com_as_series():
    op = x.nova(instrumento="trava_alta", ativo="PETR4", series=["PETRC21", "PETRC22"], stop=0.2, alvo=0.9,
                referencia_gatilho="premio", conviccao=2, prazo_pregoes=8)  # fmt: skip
    (ordem,) = _ordens(novas=[x.nova(), op])[1:]
    assert (ordem.acao, ordem.instrumento, ordem.ativo, ordem.series) == ("abrir", "trava_alta", "PETR4",
                                                                          ("PETRC21", "PETRC22"))  # fmt: skip
    assert (ordem.stop, ordem.alvo, ordem.referencia_gatilho) == (Decimal("0.2"), Decimal("0.9"), "premio")
    assert ordem.id_tese == "2012-03-07-2-PETR4" and (ordem.conviccao, ordem.prazo_pregoes) == (2, 8)


def test_ajustar_acao_vira_ajustar_com_id_e_conviccao_da_posicao():
    ctx = _com_posicoes()
    revisoes = [x.revisao("t-call"), x.revisao("t-petr", "ajustar", novo_stop=20.1), x.revisao("t-tc")]
    (ordem,) = _ordens(ctx, revisoes=revisoes, novas=[])
    assert ordem == Ordem(
        versao=1,
        data_decisao=D,
        id_tese="t-petr",
        tese="revisão de t-petr",
        acao="ajustar",
        instrumento="acao",
        ativo="PETR4",
        stop=Decimal("20.1"),
        alvo=None,
        referencia_gatilho="objeto",
        conviccao=4,
        prazo_pregoes=None,
    )


def test_ajustar_estrutura_pelo_premio_mantem_a_referencia_da_posicao():
    ctx = _com_posicoes()
    revisoes = [x.revisao("t-call"), x.revisao("t-petr"), x.revisao("t-tc", "ajustar", novo_stop=2.2, novo_alvo=0.4)]
    (ordem,) = _ordens(ctx, revisoes=revisoes, novas=[])
    assert (ordem.id_tese, ordem.acao, ordem.instrumento, ordem.ativo) == ("t-tc", "ajustar", "trava_alta", "PETR4")
    assert (ordem.stop, ordem.alvo, ordem.referencia_gatilho, ordem.conviccao) == (
        Decimal("2.2"),
        Decimal("0.4"),
        "premio",
        2,
    )


def test_fechar_vira_fechar_sem_gatilhos():
    ctx = _com_posicoes()
    revisoes = [x.revisao("t-call", "fechar"), x.revisao("t-petr"), x.revisao("t-tc")]
    (ordem,) = _ordens(ctx, revisoes=revisoes, novas=[])
    assert (ordem.id_tese, ordem.acao, ordem.instrumento, ordem.ativo, ordem.series) == (
        "t-call",
        "fechar",
        "call",
        "PETR4",
        (),
    )
    assert (ordem.stop, ordem.alvo, ordem.prazo_pregoes, ordem.tese) == (None, None, None, "revisão de t-call")


def test_revisoes_antes_das_novas():
    ctx = _com_posicoes()
    revisoes = [x.revisao("t-call", "fechar"), x.revisao("t-petr", "fechar"), x.revisao("t-tc")]
    ordens = _ordens(ctx, revisoes=revisoes, novas=[x.nova()])
    assert [(o.acao, o.id_tese) for o in ordens] == [
        ("fechar", "t-call"),
        ("fechar", "t-petr"),
        ("abrir", "2012-03-07-1-VALE3"),
    ]


def test_decisao_invalida_nao_converte_nada():
    ctx = _com_posicoes()
    with pytest.raises(DecisaoInvalida) as erro:
        _ordens(ctx, revisoes=[x.revisao("t-call", "fechar")], novas=[x.nova()])
    assert [e.local for e in erro.value.erros] == ["revisao", "revisao"]
    assert "sem revisão" in str(erro.value)


@dataclass
class _Anon:
    """Desanonimizador falso: código `A01` → VALE3 e preços base 100 → reais (VALE3 a 40.00 = 100)."""

    chamadas: int = 0

    def desfazer(self, decisao: Decisao) -> Decisao:
        self.chamadas += 1
        novas = tuple(
            op.model_copy(update={"ativo": "VALE3", "stop": round(op.stop * 0.4, 2), "alvo": round(op.alvo * 0.4, 2)})
            for op in decisao.novas
        )
        return decisao.model_copy(update={"novas": novas})

    def anonimizar_erros(self, texto: str) -> str:
        return texto

    def anonimizar_texto(self, texto: str) -> str:
        return texto


def test_gancho_do_modo_anonimizado_desfaz_antes_das_regras():
    anon = _Anon()
    dec = x.decisao(novas=[x.nova(ativo="A01", stop=95, alvo=110)])
    sem_gancho = validar(dec, x.contexto())
    assert [str(e) for e in sem_gancho.erros] == ["novas[0].ativo: A01 fora do Universo em 2012-03-07"]
    with pytest.raises(DecisaoInvalida, match="A01 fora do Universo"):
        para_ordens(sem_gancho)
    v = validar(dec, x.contexto(), anon)
    assert v.valida and anon.chamadas == 1
    assert v.decisao is not None and v.decisao.novas[0].ativo == "VALE3"  # a Decisão real, já desanonimizada
    (ordem,) = para_ordens(v)
    assert anon.chamadas == 1  # a conversão não roda o gancho nem as regras de novo
    assert (ordem.ativo, ordem.stop, ordem.alvo, ordem.id_tese) == ("VALE3", Decimal("38.0"), Decimal("44.0"),
                                                                    "2012-03-07-1-VALE3")  # fmt: skip


def test_para_ordens_converte_no_contexto_da_validacao():
    """A `Validacao` guarda o contexto de D em que foi feita; `para_ordens` não aceita outro (outra Conta ou outro D
    dariam `KeyError` nas posições ou Ordens com a data errada)."""
    ctx = _com_posicoes()
    revisoes = [x.revisao("t-call"), x.revisao("t-petr", "fechar"), x.revisao("t-tc")]
    v = validar(x.decisao(revisoes=revisoes), ctx)
    assert v.valida and v.ctx is ctx
    ordens = para_ordens(v)
    assert {o.data_decisao for o in ordens} == {ctx.d}
    assert [(o.acao, o.id_tese) for o in ordens] == [("fechar", "t-petr"), ("abrir", "2012-03-07-1-VALE3")]


def test_para_ordens_recusa_validacao_fora_do_schema():
    v = validar(x.bruta(versao=2), x.contexto())
    assert v.decisao is None
    with pytest.raises(DecisaoInvalida, match="versao"):
        para_ordens(v)


def test_para_ordens_recusa_validacao_com_erros_mesmo_com_decisao():
    ctx = x.contexto()
    v = Validacao(x.decisao(), validar(x.decisao(novas=[x.nova(ativo="OGXP3")]), ctx).erros, ctx)
    with pytest.raises(DecisaoInvalida, match="OGXP3 fora do Universo"):
        para_ordens(v)


# --- toda Decisão válida vira Ordens do contrato v1 ----------------------------------------------------------------

_SCHEMA_ORDEM = json.loads(ARQUIVO_SCHEMA_ORDEM.read_text(encoding="utf-8"))


def _confere_schema_ordem(linha: str) -> None:
    """Conferência estrutural contra `schemas/ordem.v1.json` (sem dependência de validador de JSON Schema): só
    campos do schema, todos os obrigatórios, enums, `const` e números positivos."""
    dados = json.loads(linha)
    propriedades = _SCHEMA_ORDEM["properties"]
    assert set(dados) <= set(propriedades) and set(_SCHEMA_ORDEM["required"]) <= set(dados)
    for campo, valor in dados.items():
        regra = propriedades[campo]
        if "enum" in regra:
            assert valor in regra["enum"], campo
        if "const" in regra:
            assert valor == regra["const"], campo
    for campo in ("stop", "alvo"):
        assert dados[campo] is None or dados[campo] > 0


_PRECOS_LIVRES = st.decimals(min_value=Decimal("0.01"), max_value=Decimal("80"), places=2).map(float)
_SERIES_POR_INSTRUMENTO = {
    "call": [["PETRC21"], ["PETRC22"]],
    "put": [["PETRO20"], ["PETRO23"]],
    "venda_coberta": [["PETRC22"]],
    "put_coberta": [["PETRO20"], ["PETRO23"]],
    "trava_alta": [["PETRC21", "PETRC22"], ["PETRO20", "PETRO23"]],
    "trava_baixa": [["PETRO23", "PETRO20"], ["PETRC22", "PETRC21"]],
}


def _referencia(instrumento: str, ativo: str, series: list[str], referencia: str) -> float:
    """A referência aproximada dos gatilhos em D (só para a estratégia mirar perto dela; quem decide é o validador)."""
    if referencia == "objeto" or not series:
        return float(x.PRECOS.get(ativo, Decimal(20)))
    premios = [float(x.PREMIOS.get(t, Decimal("0.5"))) for t in series]
    return abs(premios[0] - premios[1]) if len(premios) == 2 else premios[0]


@st.composite
def _operacao(draw: st.DrawFn) -> dict[str, Any]:
    """Uma operação quase sempre bem formada (séries coerentes, stop e alvo dos dois lados da referência) e, com
    probabilidade pequena por campo, um ruído (ativo, séries, preços ou referência quaisquer)."""
    ruido = lambda: draw(st.integers(0, 9)) == 0  # noqa: E731
    instrumento = draw(st.sampled_from(INSTRUMENTOS))
    if instrumento == "acao":
        ativo = draw(st.sampled_from(["VALE3", "BOVA11"]))
        series: list[str] = []
        referencia = "objeto"
    else:
        ativo = "PETR4"
        series = draw(st.sampled_from(_SERIES_POR_INSTRUMENTO[instrumento]))
        referencia = draw(st.sampled_from(["objeto", "premio"]))
    if ruido():
        ativo = draw(st.sampled_from(["VALE3", "PETR4", "OGXP3"]))
    if ruido():
        series = draw(st.lists(st.sampled_from(list(x.SERIES)), max_size=2))
    if ruido():
        referencia = draw(st.sampled_from(["objeto", "premio"]))
    ref = _referencia(instrumento, ativo, series, referencia)
    abaixo = round(ref * draw(st.sampled_from([0.5, 0.8, 0.95])), 2)
    acima = round(ref * draw(st.sampled_from([1.05, 1.2, 1.6])) + 0.01, 2)
    stop, alvo = (abaixo, acima) if draw(st.booleans()) else (acima, abaixo)
    if ruido():
        stop, alvo = draw(_PRECOS_LIVRES), draw(_PRECOS_LIVRES)
    return x.nova(
        instrumento=instrumento,
        ativo=ativo,
        series=series,
        stop=max(stop, 0.01),
        alvo=max(alvo, 0.01),
        referencia_gatilho=referencia,
        conviccao=draw(st.integers(1, 5)),
        prazo_pregoes=draw(st.integers(1, 60)),
    )


_AJUSTES = {
    "t-call": ([19.5, 20.5], [22.0, 24.0]),
    "t-petr": ([19.5, 20.5], [22.0, 24.0]),
    "t-tc": ([2.2, 3.0], [0.5, 1.0]),
    "t-vc": ([0.6, 0.9], [0.1, 0.2]),
}
"""Novos stops e alvos do lado certo de cada posição (ações e call pelo objeto a 21; trava de crédito pelo prêmio a
1.60 e venda coberta pelo prêmio a 0.40, que ganham com a queda); trocados de lado de vez em quando."""


@st.composite
def _revisoes(draw: st.DrawFn, *, venda_coberta: bool = False) -> list[dict[str, Any]]:
    saida = []
    for id_posicao, (stops, alvos) in _AJUSTES.items():
        if id_posicao == "t-vc" and not venda_coberta:
            continue
        acao = draw(st.sampled_from(["manter", "ajustar", "fechar"]))
        campos: dict[str, Any] = {}
        if acao == "ajustar":
            if draw(st.integers(0, 9)) == 0:
                stops, alvos = alvos, stops
            campos = {"novo_stop": draw(st.none() | st.sampled_from(stops)),
                      "novo_alvo": draw(st.none() | st.sampled_from(alvos))}  # fmt: skip
        saida.append(x.revisao(id_posicao, acao, **campos))
    return saida


@settings(max_examples=300, deadline=None, suppress_health_check=[HealthCheck.too_slow])
@given(revisoes=_revisoes(), novas=st.lists(_operacao(), max_size=3))
def test_propriedade_decisao_valida_vira_ordens_aceitas_pelo_contrato(revisoes, novas):
    ctx = _com_posicoes()
    v = validar(x.bruta(revisoes=revisoes, novas=novas), ctx)
    if not v.valida:
        assert v.erros
        with pytest.raises(DecisaoInvalida):
            para_ordens(v)
        return
    ordens = para_ordens(v)
    assert len(ordens) == sum(r["acao"] != "manter" for r in revisoes) + len(novas)
    texto = "".join(linha_jsonl(o) + "\n" for o in ordens)
    leitura = ler_ordens_de_texto(texto)
    assert leitura.ordens == tuple(ordens) and not leitura.invalidas
    for linha in texto.splitlines():
        _confere_schema_ordem(linha)


def test_a_propriedade_encontra_decisoes_validas_com_cada_tipo_de_item():
    """Controle da propriedade: existem Decisões válidas com ajuste, fechamento, ação e estrutura na mesma amostra
    de valores que a estratégia gera (senão a propriedade só exercitaria o ramo inválido)."""
    ctx = _com_posicoes()
    revisoes = [x.revisao("t-call", "fechar"), x.revisao("t-petr", "ajustar", novo_stop=19.5), x.revisao("t-tc")]
    novas = [x.nova(), x.nova(instrumento="put", ativo="PETR4", series=["PETRO20"], stop=0.5, alvo=1.5,
                              referencia_gatilho="premio")]  # fmt: skip
    v = validar(x.bruta(revisoes=revisoes, novas=novas), ctx)
    assert v.valida, v.mensagem()
    assert [o.acao for o in para_ordens(v)] == ["fechar", "ajustar", "abrir", "abrir"]


# --- toda Decisão válida vira Ordens que o motor aceita -------------------------------------------------------------

_CFG = cfg_backtest_padrao()
_DIMENSIONAMENTO = ("abaixo do lote mínimo", "abaixo do lote de opções")
"""Recusas do motor que são de dimensionamento (tetos, caixa, lote), não de regra: ficam com o motor (RF-16)."""


def _no_motor(ordens: list[Ordem]) -> list[Any]:
    """As Ordens no `risco.avaliar_ordem` do motor, em sequência no passo 10 de D, sobre a Conta real da fixture."""
    conta, precos = x.conta_motor(venda_coberta=True)
    visao = cast(VisaoPregao, x.VisaoFixa())
    comprometido = Comprometido()
    return [avaliar_ordem(o, visao, conta, _CFG, precos=precos, comprometido=comprometido) for o in ordens]


def _confere_no_motor(ordens: list[Ordem]) -> None:
    conta, _ = x.conta_motor(venda_coberta=True)
    for avaliacao in _no_motor(ordens):
        if isinstance(avaliacao, Recusada):
            assert avaliacao.motivo.startswith(_DIMENSIONAMENTO), (avaliacao.ordem, avaliacao.motivo)
        elif isinstance(avaliacao, Fechamento):
            assert avaliacao.quantidade == conta.posicoes[avaliacao.ordem.ativo].quantidade
        elif isinstance(avaliacao, FechamentoEstrutura):
            assert avaliacao.quantidade == conta.estruturas[avaliacao.ordem.id_tese].quantidade


@settings(max_examples=300, deadline=None, suppress_health_check=[HealthCheck.too_slow])
@given(revisoes=_revisoes(venda_coberta=True), novas=st.lists(_operacao(), max_size=3))
def test_propriedade_decisao_valida_vira_ordens_aceitas_pelo_motor(revisoes, novas):
    ctx = _com_posicoes(venda_coberta=True)
    v = validar(x.bruta(revisoes=revisoes, novas=novas), ctx)
    if not v.valida:
        assert v.erros
        return
    _confere_no_motor(para_ordens(v))


def test_a_propriedade_do_motor_encontra_decisoes_validas_com_cada_tipo_de_item():
    """Controle: com a venda coberta na carteira, há Decisões válidas com ajuste, fechamento de estrutura e de
    venda coberta, ação, opção comprada e venda coberta nova, e o motor aceita todas as Ordens delas."""
    ctx = _com_posicoes(venda_coberta=True)
    revisoes = [x.revisao("t-call", "fechar"), x.revisao("t-petr", "ajustar", novo_stop=19.5),
                x.revisao("t-tc", "ajustar", novo_stop=2.2), x.revisao("t-vc", "fechar")]  # fmt: skip
    novas = [x.nova(), x.nova(instrumento="put", ativo="PETR4", series=["PETRO20"], stop=0.5, alvo=1.5,
                              referencia_gatilho="premio"),
             x.nova(instrumento="venda_coberta", ativo="PETR4", series=["PETRC21"], stop=1.2, alvo=0.3,
                    referencia_gatilho="premio")]  # fmt: skip
    v = validar(x.bruta(revisoes=revisoes, novas=novas), ctx)
    assert v.valida, v.mensagem()
    avaliacoes = _no_motor(para_ordens(v))
    assert [type(a).__name__ for a in avaliacoes] == [
        "FechamentoEstrutura", "Ajuste", "AjusteEstrutura", "FechamentoEstrutura", "Abertura", "AberturaEstrutura",
        "AberturaEstrutura",
    ]  # fmt: skip


def test_o_motor_so_venderia_as_acoes_livres_que_a_validacao_barra():
    """O caso que a validação barra: no motor, fechar a PETR4 com 400 das 1000 cobertas vende só as 600 livres."""
    ctx = _com_posicoes(venda_coberta=True)
    revisoes = [x.revisao("t-call"), x.revisao("t-petr", "fechar"), x.revisao("t-tc"), x.revisao("t-vc")]
    v = validar(x.bruta(revisoes=revisoes, novas=[]), ctx)
    assert not v.valida and "400 das 1000 ações cobrem a venda coberta t-vc" in v.mensagem()
    (fechamento,) = _no_motor([Ordem.model_validate(_ordem_fechar_petr())])
    assert isinstance(fechamento, Fechamento) and fechamento.quantidade == 600


def _ordem_fechar_petr() -> dict[str, Any]:
    return {"versao": 1, "data_decisao": D, "id_tese": "t-petr", "tese": "fechar", "acao": "fechar",
            "instrumento": "acao", "ativo": "PETR4", "stop": None, "alvo": None, "referencia_gatilho": "objeto",
            "conviccao": 4, "prazo_pregoes": None}  # fmt: skip
