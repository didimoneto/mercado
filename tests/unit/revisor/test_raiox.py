"""Estatísticas do raio-X do Treino (`mercado.revisor.raiox`) em trades sintéticos de resultado conhecido."""

from __future__ import annotations

from dataclasses import replace
from datetime import date
from decimal import Decimal

import pytest
from fixtures.trades_sinteticos import ligado, trade

from mercado.analista.decisao import OperacaoNova, RevisaoPosicao
from mercado.backtest.trades import Trade
from mercado.revisor import raiox as rx
from mercado.revisor.raiox import TradeAnotado
from mercado.revisor.regimes import ContextoD, Regime
from mercado.revisor.treino import Entrada, Revisao
from mercado.rodada.referencias import LadoReferencia, Referencias

D = Decimal
D1, D2, D3 = date(2012, 1, 5), date(2012, 1, 19), date(2012, 2, 2)


def regime(tendencia: str = "alta", vol: str = "baixa", selic: str = "queda") -> Regime:
    return Regime(
        tendencia_ibov=tendencia, volatilidade_ibov=vol, ciclo_selic=selic, ibov=None, media_ibov=None,  # type: ignore[arg-type]
        volatilidade=None, selic_meta=None, mudanca_selic=None,
    )  # fmt: skip


def operacao(prazo: int = 10, invalidacao: str = "x") -> OperacaoNova:
    return OperacaoNova(
        instrumento="acao", ativo="X", stop=19.0, alvo=21.0, referencia_gatilho="objeto", conviccao=3,
        prazo_pregoes=prazo, tese="t", invalidacao=invalidacao,
    )  # fmt: skip


def anotado(
    t: Trade,
    *,
    d: date | None = D1,
    operacao: OperacaoNova | None = operacao(),  # noqa: B008 (imutável)
    operacoes_na_decisao: int = 1,
    revisoes: tuple[Revisao, ...] = (),
    setor: str | None = "S",
    regime: Regime | None = regime(),  # noqa: B008 (imutável)
) -> TradeAnotado:
    """O trade ligado à Decisão de `d` (`operacao=None`: sem `Entrada`) e anotado com o setor e o regime."""
    entrada = None if operacao is None or d is None else Entrada(d, operacao, operacoes_na_decisao)
    return TradeAnotado(ligado(t, d, entrada, revisoes), setor, regime)


def test_prazo_e_invalidacao_vem_da_operacao_nova():
    com = anotado(A).ligado
    assert (com.operacao, com.prazo, com.invalidacao, com.operacoes_na_decisao) == (operacao(), 10, "x", 1)
    sem = anotado(A, operacao=None).ligado
    assert (sem.operacao, sem.prazo, sem.invalidacao, sem.operacoes_na_decisao) == (None, None, None, None)


def test_anotar_pelo_contexto_da_data_de_entrada():
    x = ligado(A, D1)
    contexto = ContextoD(d=D1, regime=regime("baixa"), setores={"PETR4": "Petróleo"})
    assert TradeAnotado.de(x, contexto) == TradeAnotado(x, "Petróleo", regime("baixa"))
    assert TradeAnotado.de(x, None) == TradeAnotado(x, None, None)
    assert (TradeAnotado.de(x, None).trade, TradeAnotado.de(x, None).ligado.d) == (A, D1)


# Quatro fechados (dois ganhos, duas perdas) e um aberto.
A = trade("2012-01-05-1-PETR4", "100", 0.05, conviccao=4, mfe=0.08, mae=-0.01, alvo_antes_do_stop=True, pregoes=4)
B = trade("2012-01-05-2-VALE3", "-50", -0.025, conviccao=2, mfe=0.01, mae=-0.03, alvo_antes_do_stop=False,
          motivo_saida="stop", pregoes=2)  # fmt: skip
C = trade("2012-01-19-1-BBDC4", "30", 0.01, conviccao=4, mfe=0.02, mae=-0.02, motivo_saida="prazo", pregoes=10)
E = trade("2012-01-19-2-OGXP3", "-20", -0.01, conviccao=5, mfe=0.0, mae=-0.04, motivo_saida="fechamento", pregoes=6)
ABERTO = trade("2012-02-02-1-BOVA11", "999", 0.5, aberto=True, data_saida=None, motivo_saida=None, conviccao=1)


def test_grupo_soma_e_media_dos_fechados():
    g = rx.grupo("x", [A, B, C, E])
    assert (g.trades, g.acertos, g.taxa_acerto) == (4, 2, 0.5)
    assert g.retorno_medio == pytest.approx((0.05 - 0.025 + 0.01 - 0.01) / 4)
    assert g.pnl_liquido == D("60")
    vazio = rx.grupo("v", [])
    assert (vazio.trades, vazio.taxa_acerto, vazio.retorno_medio, vazio.pnl_liquido) == (0, None, None, D(0))


def test_resultado_zero_nao_e_acerto_e_retorno_ausente_fica_fora_da_media():
    zero = trade("2012-01-05-1-X", "0", None)
    g = rx.grupo("z", [zero, A])
    assert (g.acertos, g.retorno_medio) == (1, 0.05)


def test_agrupar_ignora_abertos_e_respeita_a_ordem():
    anotados = [anotado(A, setor="Petróleo"), anotado(B, setor=None), anotado(C, setor="Bancos"), anotado(ABERTO)]
    grupos = rx.agrupar(anotados, lambda a: a.setor or "sem setor", ordem=["sem setor"])
    assert [(g.chave, g.trades) for g in grupos] == [("sem setor", 1), ("Bancos", 1), ("Petróleo", 1)]


def test_calibracao_da_conviccao():
    cal = rx.calibracao([anotado(x) for x in (A, B, C, E, ABERTO)])
    por = {g.chave: g for g in cal.por_nivel}
    assert list(por) == ["2", "4", "5"]  # o nível 1 só tem o aberto
    assert (por["2"].taxa_acerto, por["4"].taxa_acerto, por["5"].taxa_acerto) == (0.0, 1.0, 0.0)
    assert por["4"].retorno_medio == pytest.approx(0.03)
    assert (cal.acerto_cresce, cal.retorno_cresce) == (False, False)
    crescente = rx.calibracao([anotado(B), anotado(A)])
    assert (crescente.acerto_cresce, crescente.retorno_cresce) == (True, True)
    assert rx.calibracao([anotado(A)]).acerto_cresce is None


def test_faixas_de_prazo():
    faixas = (5, 20, 60)
    assert [rx.faixa_de_prazo(p, faixas) for p in (1, 5, 6, 20, 21, 60, 61, 500, None)] == [
        "≤ 5", "≤ 5", "6–20", "6–20", "21–60", "21–60", "> 60", "> 60", "sem prazo",
    ]  # fmt: skip
    assert rx.rotulos_de_prazo(faixas) == ["≤ 5", "6–20", "21–60", "> 60"]


def test_excursoes_alvo_antes_do_stop_e_tempo():
    fechados = [A, B, C, E]
    ex = rx.excursoes(fechados)
    assert ex.mfe_medio == pytest.approx((0.08 + 0.01 + 0.02 + 0.0) / 4)
    assert ex.mae_medio == pytest.approx((-0.01 - 0.03 - 0.02 - 0.04) / 4)
    assert ex.mfe_medio_ganhos == pytest.approx(0.05) and ex.mae_medio_perdas == pytest.approx(-0.035)
    assert ex.devolvido_medio_ganhos == pytest.approx(((0.08 - 0.05) + (0.02 - 0.01)) / 2)
    aas = rx.alvo_antes_do_stop(fechados)
    assert (aas.alvo, aas.stop, aas.taxa) == (1, 1, 0.5)
    assert rx.alvo_antes_do_stop([C]).taxa is None
    tp = rx.tempo_em_posicao(fechados)
    assert (tp.medio, tp.medio_ganhos, tp.medio_perdas) == (5.5, 7.0, 4.0)


def test_overtrading_por_mes_e_por_tamanho_da_decisao():
    anotados = [
        anotado(A, d=D1, operacoes_na_decisao=2), anotado(B, d=D1, operacoes_na_decisao=2),
        anotado(C, d=D2, operacoes_na_decisao=1), anotado(E, d=D3, operacoes_na_decisao=1),
        anotado(ABERTO, d=D3, operacoes_na_decisao=1),
    ]  # fmt: skip
    ov = rx.overtrading(anotados)
    assert [(g.chave, g.trades, g.pnl_liquido) for g in ov.por_mes] == [
        ("2012-01", 3, D("80")),
        ("2012-02", 1, D("-20")),
    ]
    assert [(g.chave, g.trades) for g in ov.por_operacoes_na_decisao] == [("1", 2), ("2", 2)]
    assert ov.decisoes_com_entrada == 3
    assert ov.trades_por_decisao == pytest.approx(5 / 3)  # conta também o aberto (a Decisão operou)


def _rev(d: date, acao: str, novo_stop: float | None = None) -> Revisao:
    return Revisao(d, RevisaoPosicao(id_posicao="x", acao=acao, novo_stop=novo_stop, justificativa="j"))  # type: ignore[arg-type]


def test_stop_afrouxado_numa_tese_comprada():
    # stop 19 < alvo 21: baixar o stop afrouxa; subir aperta (e vira o novo vigente)
    revisoes = [_rev(D2, "manter"), _rev(D2, "ajustar", 19.5), _rev(D3, "ajustar", 19.2), _rev(D3, "ajustar", 18.0)]
    afrouxados = rx.afrouxamentos(A, revisoes)
    assert afrouxados is not None and afrouxados.stop_original == D("19")
    assert [(x.stop_antes, x.stop_novo) for x in afrouxados.afrouxamentos] == [
        (D("19.5"), D("19.2")),
        (D("19.2"), D("18.0")),
    ]
    assert rx.afrouxamentos(A, [_rev(D2, "ajustar", 19.5), _rev(D2, "fechar")]) is None


def test_stop_afrouxado_numa_tese_vendida_e_sem_stop():
    vendida = replace(A, stop=D("25"), alvo=D("20"))  # stop acima do alvo: subir o stop afrouxa
    afrouxados = rx.afrouxamentos(vendida, [_rev(D2, "ajustar", 26.0)])
    assert afrouxados is not None
    assert [(x.stop_antes, x.stop_novo) for x in afrouxados.afrouxamentos] == [(D("25"), D("26.0"))]
    assert rx.afrouxamentos(replace(A, stop=None), [_rev(D2, "ajustar", 1.0)]) is None


def test_sentido_pela_ordem_de_abertura():
    assert (rx.sentido(A), rx.sentido(replace(A, stop=D("21"), alvo=D("18")))) == (1, -1)
    assert rx.sentido(replace(A, alvo=A.stop)) is None and rx.sentido(replace(A, stop=None)) is None


def test_stop_rompido_pela_excursao_adversa():
    # comprada a 20 com stop original 19: o limite é 19/20 − 1 = −5%
    assert rx.stop_rompido(replace(A, mae=-0.06), D("19")) is True
    assert rx.stop_rompido(replace(A, mae=-0.05), D("19")) is True  # tocou o stop
    assert rx.stop_rompido(replace(A, mae=-0.04), D("19")) is False
    # vendida a 20 com stop 21 (alvo 18): o limite é −(21/20 − 1) = −5%
    vendida = replace(A, stop=D("21"), alvo=D("18"))
    assert rx.stop_rompido(replace(vendida, mae=-0.06), D("21")) is True
    assert rx.stop_rompido(replace(vendida, mae=-0.01), D("21")) is False
    # sem como medir: estrutura de opções, sem MAE, sem preço de entrada
    assert rx.stop_rompido(replace(A, instrumento="call", mae=-0.9), D("19")) is None
    assert rx.stop_rompido(replace(A, mae=None), D("19")) is None
    assert rx.stop_rompido(replace(A, preco_entrada=None, mae=-0.9), D("19")) is None
    assert rx.stop_rompido(replace(A, alvo=A.stop, mae=-0.9), D("19")) is None  # sem sentido (alvo = stop)


def test_stops_afrouxados_separa_invalidacao_ocorrida_de_preventivo():
    afrouxou = (_rev(D2, "ajustar", 18.0),)
    lista = rx.stops_afrouxados(
        [
            anotado(replace(A, mae=-0.06), revisoes=afrouxou),  # passou do stop original 19 depois de afrouxar
            anotado(B, revisoes=(_rev(D2, "manter"),)),  # não afrouxou
            anotado(replace(C, mae=-0.01), revisoes=afrouxou),  # afrouxou sem chegar a 19
            anotado(replace(E, instrumento="call"), revisoes=afrouxou),  # estrutura: não medido
        ]
    )
    assert [(x.id_tese, x.stop_original, x.pnl_liquido, x.invalidacao, x.stop_rompido) for x in lista] == [
        (A.id_tese, D("19"), D("100"), "x", True),
        (C.id_tese, D("19"), D("30"), "x", False),
        (E.id_tese, D("19"), D("-20"), "x", None),
    ]


def _lado(estrategia: str, sharpe: float | None, semente: int | None = None) -> LadoReferencia:
    return LadoReferencia(
        estrategia=estrategia, semente=semente, rodada=f"r-{estrategia}-{semente}", metrica_alvo=sharpe,
        violacao_drawdown=False, drawdown_maximo=0.0, retorno_total=0.0, hit_rate=None, trades_fechados=0,
    )  # fmt: skip


def test_comparacao_com_as_referencias():
    refs = Referencias(
        split="treino", inicio=D1, fim=D3, carga_id="c", incluir_teste=False, sementes_aleatoria=2,
        rodadas=[_lado("cdi", None), _lado("bh_bova11", 2.0), _lado("aleatoria", 0.5, 0), _lado("aleatoria", 1.5, 1)],
        erros={"momentum": "SemPregoes: x"},
    )  # fmt: skip
    cmp = rx.comparar_referencias(1.2, refs)
    assert [(x.nome, x.metrica_alvo) for x in cmp.estrategias] == [
        ("bh_bova11", 2.0), ("cdi", None), ("aleatoria (média de 2 sementes)", 1.0),
    ]  # fmt: skip
    assert cmp.acima_de == ["cdi", "aleatoria (média de 2 sementes)"]
    assert cmp.erros == {"momentum": "SemPregoes: x"}
    sem = rx.comparar_referencias(None, None)
    assert (sem.estrategias, sem.metrica_alvo_rodada) == ([], None)


def test_grupos_por_regime():
    anotados = [anotado(A, regime=regime("baixa", "alta", "alta")), anotado(B), anotado(C, regime=None)]
    grupos = rx.agrupar(anotados, rx.chave_de_regime(lambda r: r.tendencia_ibov), ["alta", "baixa", "indefinida"])
    assert [(g.chave, g.trades) for g in grupos] == [("alta", 1), ("baixa", 1), ("sem regime", 1)]
    selic = rx.agrupar(anotados, rx.chave_de_regime(lambda r: r.ciclo_selic), ["alta", "estavel", "queda"])
    assert [(g.chave, g.trades) for g in selic] == [("alta", 1), ("queda", 1), ("sem regime", 1)]
