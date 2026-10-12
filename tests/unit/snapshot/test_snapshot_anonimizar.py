"""Anonimizador (`snapshot.anonimizar`): códigos estáveis pela semente, formatos que nunca parecem ticker, faixas de
porte, datas relativas, a tradução de D (Dados, Conta, texto livre) sobre a base sintética e a ida e volta das
Decisões (`analista.conversao.Desanonimizacao`): anonimizar → o analista decide na escala base 100 → desfazer → os
ativos, séries, Teses e preços reais, ao centavo."""

from __future__ import annotations

import re
from datetime import date
from decimal import Decimal

import pytest
from fixtures import base_sintetica as s
from fixtures import mercado_brinquedo as b

from mercado.analista.conversao import ERROS_OMITIDOS, Desanonimizacao
from mercado.analista.decisao import Decisao, DecisaoInvalida, OperacaoNova, RevisaoPosicao
from mercado.backtest.config import cfg_backtest_padrao
from mercado.backtest.conta import Conta
from mercado.backtest.estruturas import Estrutura, Perna
from mercado.backtest.ordens import Gatilhos
from mercado.backtest.painel import SerieOpcao
from mercado.config import Config
from mercado.pit.base_em import BaseEm
from mercado.snapshot import anonimizar as an
from mercado.snapshot.conta import ContaView, conta_view
from mercado.snapshot.leitura import ler
from mercado.snapshot.vazamento import TICKER_FORMATO, escanear_texto

D = s.D_CADEIA
DEC = Decimal
CALL = SerieOpcao("PETRC22", date(2012, 3, 19), "PETR4", "call", "americana", DEC("22"))
TESE_ACAO = "2012-01-03-1-PETR4"
TESE_CALL = "2012-02-27-2-PETR4"
SEMENTE = 20121


# --- códigos ---------------------------------------------------------------------------------------------------


def test_codigos_sao_funcao_pura_da_semente_e_da_lista() -> None:
    tickers = ("PETR4", "VALE3", "BBDC4", "BOVA11", "OGXP3")
    a = an.Anonimizador(7, tickers)
    b_ = an.Anonimizador(7, tuple(reversed(tickers)) + ("PETR4",))  # outra ordem e repetido: os mesmos códigos
    assert [a.codigo_ativo(t) for t in tickers] == [b_.codigo_ativo(t) for t in tickers]
    assert sorted(a.codigo_ativo(t) for t in tickers) == ["A01", "A02", "A03", "A04", "A05"]
    outra = an.Anonimizador(8, tickers)
    assert [outra.codigo_ativo(t) for t in tickers] != [a.codigo_ativo(t) for t in tickers]
    assert a.codigo_serie("PETR4", "PETRC22") == b_.codigo_serie("PETR4", "PETRC22")
    assert a.codigo_tese(TESE_ACAO) == b_.codigo_tese(TESE_ACAO) != outra.codigo_tese(TESE_ACAO)


def test_formato_dos_codigos_nunca_tem_forma_de_ticker() -> None:
    a = an.Anonimizador(3, tuple(f"T{i:03d}3" for i in range(150)))
    ativo, objeto = a.codigo_ativo("T0423"), a.codigo_objeto("T0423")
    assert re.fullmatch(r"A\d{3}", ativo) and objeto == "O" + ativo[1:]  # 150 tickers: 3 dígitos
    serie, tese = a.codigo_serie("T0423", "PETRC22"), a.codigo_tese(TESE_ACAO)
    assert re.fullmatch(rf"{objeto}-[0-9a-f]{{8}}", serie) and re.fullmatch(r"T-[0-9a-f]{8}", tese)
    for codigo in (ativo, objeto, serie, tese):
        assert not TICKER_FORMATO.search(codigo)
    assert an.Anonimizador(3, ("PETR4",)).codigo_ativo("PETR4") == "A01"  # pelo menos 2 dígitos


def test_ticker_fora_da_lista_da_rodada() -> None:
    with pytest.raises(an.AtivoSemCodigo, match="ITUB4"):
        an.Anonimizador(1, ("PETR4",)).codigo_ativo("ITUB4")


@pytest.mark.parametrize(
    ("valor", "faixa"),
    [
        (None, None),
        (DEC("299999999.99"), "micro"),
        (DEC("300000000"), "pequena"),
        (DEC("1999999999"), "pequena"),
        (DEC("2000000000"), "média"),
        (DEC("10000000000"), "grande"),
        (5e11, "grande"),
    ],
)
def test_faixas_de_porte(valor: object, faixa: str | None) -> None:
    assert an.porte(valor) == faixa


def test_datas_relativas_em_pregoes() -> None:
    pregoes = (date(2012, 2, 27), date(2012, 2, 28), date(2012, 2, 29), date(2012, 3, 1))
    assert an.data_relativa(date(2012, 3, 1), D, pregoes) == "P0"
    assert an.data_relativa(date(2012, 2, 29), D, pregoes) == "P-1"
    assert an.data_relativa(date(2012, 2, 27), D, pregoes) == "P-3"
    assert an.data_relativa(date(2012, 2, 26), D, pregoes) == "P-4"  # domingo antes: o pregão seguinte está a 3
    assert an.data_relativa(date(2012, 3, 2), D, pregoes) == "P+1"
    assert an.data_relativa(date(2012, 3, 5), D, pregoes) == "P+2"  # sexta e segunda (sem feriados depois de D)
    assert an.data_relativa(date(2012, 3, 3), D, pregoes) == "P+1"  # sábado: ao menos 1
    assert an.dias_uteis_depois(D, date(2012, 3, 19)) == 12


# --- a tradução de D na base sintética ---------------------------------------------------------------------------


@pytest.fixture(scope="module")
def base(tmp_path_factory: pytest.TempPathFactory) -> Config:
    return s.gravar(tmp_path_factory.mktemp("anon"), s.com_cadeia_ampla(s.quadros()))


def _conta() -> ContaView:
    conta = Conta.nova(DEC("100000"))
    conta.comprar(
        "PETR4", 200, DEC("20.00"), DEC("1.38"), classe="acao", id_tese=TESE_ACAO, aberta_em=s.PREGOES[0],
        conviccao=2, gatilhos=Gatilhos(stop=DEC("15.00"), alvo=DEC("30.00")),
    )  # fmt: skip
    conta.estruturas[TESE_CALL] = Estrutura(
        id_tese=TESE_CALL, instrumento="call", objeto="PETR4", pernas=(Perna(CALL, 1, DEC("0.50")),), quantidade=100,
        aberta_em=b.PREGOES[38], conviccao=3, gatilhos=Gatilhos(stop=DEC("0.30"), referencia_gatilho="premio"),
    )  # fmt: skip
    precos = {"PETR4": b.fechamento("PETR4", b.PREGOES.index(D)), CALL.chave: DEC("0.73")}
    teses = {TESE_ACAO: "PETR4 sobe com o petróleo desde 2011-12-01 (4T11 forte)", TESE_CALL: "call de PETRC22"}
    return conta_view(conta, D, precos, cfg_backtest_padrao(), pregoes=s.PREGOES, teses=teses)


@pytest.fixture(scope="module")
def traducao(base: Config) -> tuple[an.MapaAnonimo, object, object, ContaView]:
    conta = _conta()
    with BaseEm(D, cfg=base) as bd:
        anon = an.Anonimizador.da_base(bd, SEMENTE, s.PREGOES[0])
        dados = ler(bd, D, conta)
        mapa = anon.mapa(bd, dados, conta)
    return mapa, dados, mapa.dados(dados), conta


def test_lista_da_rodada_e_codigos_do_mapa(traducao) -> None:
    mapa, dados, _, _ = traducao
    anon = an.Anonimizador(SEMENTE, ("BBDC4", "BOVA11", "OGXP3", "PETR4", "VALE3"))
    assert mapa.ativos == {t: anon.codigo_ativo(t) for t in dados.selecao.ativos}
    assert mapa.objetos == {"PETR4": anon.codigo_objeto("PETR4")}
    assert mapa.series["PETRC22"] == anon.codigo_serie("PETR4", "PETRC22")
    assert mapa.teses == {TESE_ACAO: anon.codigo_tese(TESE_ACAO), TESE_CALL: anon.codigo_tese(TESE_CALL)}
    assert mapa.posicoes == {TESE_ACAO: "PETR4", TESE_CALL: "PETR4"}
    assert mapa.referencias["PETR4"] == DEC("22.05")
    assert set(mapa.nomes) >= {"PETR", "VALE"} and "PETR4" in mapa.tickers_reais


def test_precos_base_100_e_opcoes_na_escala_do_objeto(traducao) -> None:
    mapa, dados, anonimos, _ = traducao
    petr = mapa.ativos["PETR4"]
    tec = anonimos.mercado.tecnicos.filter(ticker=petr).row(0, named=True)
    assert tec["fechamento"] == pytest.approx(100.0)
    real = dados.mercado.tecnicos.filter(ticker="PETR4").row(0, named=True)
    assert tec["mm200"] == pytest.approx(real["mm200"] * 100 / 22.05)
    assert tec["ret_12m"] == real["ret_12m"] and tec["rsi14"] == real["rsi14"]  # razões não mudam
    assert anonimos.mercado.tecnicos_ibov["fechamento"] == pytest.approx(100.0)
    assert set(anonimos.mercado.precos["ticker"]) == {mapa.ativos[t] for t in dados.selecao.ativos}
    assert anonimos.mercado.indicadores["valor_mercado"].null_count() == anonimos.mercado.indicadores.height
    opcoes = anonimos.opcoes[mapa.objetos["PETR4"]]
    assert opcoes.spot == pytest.approx(DEC(100))
    series = opcoes.vencimentos[0].series
    for r in series.iter_rows(named=True):
        assert r["strike"] == pytest.approx(r["moneyness"] * 100, abs=0.01)  # strike em % de moneyness
        assert re.fullmatch(r"O\d{2}-[0-9a-f]{8}", r["ticker"])
    assert set(anonimos.agenda.eventos["assunto"]) == {an.ASSUNTO_OMITIDO}


def test_conta_anonimizada(traducao) -> None:
    mapa, _, _, conta = traducao
    anonima = mapa.conta(conta)
    por_id = {p.id_posicao: p for p in anonima.posicoes}
    acao, call = por_id[mapa.teses[TESE_ACAO]], por_id[mapa.teses[TESE_CALL]]
    assert acao.ativo == mapa.ativos["PETR4"] and call.ativo == mapa.objetos["PETR4"]
    assert call.pernas == ("+" + mapa.series["PETRC22"],)
    assert acao.preco == pytest.approx(DEC(100)) and acao.stop == pytest.approx(DEC("15") * 100 / DEC("22.05"))
    assert call.stop == pytest.approx(DEC("0.30") * 100 / DEC("22.05"))  # prêmio em % do objeto
    assert acao.valor == next(p for p in conta.posicoes if p.id_posicao == TESE_ACAO).valor  # reais ficam
    assert acao.tese == f"{mapa.ativos['PETR4']} sobe com o petróleo desde [data] ([data] forte)"
    assert call.tese == f"call de {mapa.series['PETRC22']}"
    assert anonima.risco == conta.risco


def test_texto_livre_sem_nada_real(traducao) -> None:
    mapa, _, _, _ = traducao
    texto = mapa.texto(
        f"{TESE_ACAO}: PETR4, petr4 e VALE3 com a PETRC22; a PETR (empresa) e a ITUB4; em 15/07/2031, "
        "março de 2012, 2012-01 e no ano de 2011"
    )
    assert texto is not None
    assert mapa.teses[TESE_ACAO] in texto and mapa.series["PETRC22"] in texto
    assert texto.count(mapa.ativos["PETR4"]) == 2 and "[ativo]" in texto and "[empresa]" in texto
    assert escanear_texto(texto, D, datas=mapa.proibidos()) == []
    assert mapa.texto(None) is None


# --- ida e volta das Decisões ---------------------------------------------------------------------------------


def _fator(mapa: an.MapaAnonimo) -> float:
    return float(mapa.fator("PETR4") or 0)


def test_ida_e_volta_da_decisao(traducao) -> None:
    mapa, _, _, _ = traducao
    f = _fator(mapa)
    stop_real, alvo_real, premio_stop = 18.40, 27.35, 0.25
    dec = Decisao(
        versao=1,
        cenario="cenário",
        revisao=[
            RevisaoPosicao(id_posicao=mapa.teses[TESE_ACAO], acao="ajustar", novo_stop=round(stop_real * f, 2),
                           justificativa="sobe o stop"),
            RevisaoPosicao(id_posicao=mapa.teses[TESE_CALL], acao="manter", justificativa="ok"),
        ],
        novas=[
            OperacaoNova(instrumento="acao", ativo=mapa.ativos["PETR4"], stop=round(stop_real * f, 2),
                         alvo=round(alvo_real * f, 2), referencia_gatilho="objeto", conviccao=3, prazo_pregoes=20,
                         tese="t", invalidacao="i"),
            OperacaoNova(instrumento="call", ativo=mapa.objetos["PETR4"], series=[mapa.series["PETRD22"]],
                         stop=round(premio_stop * f, 2), alvo=round(1.10 * f, 2), referencia_gatilho="premio",
                         conviccao=2, prazo_pregoes=10, tese="t", invalidacao="i"),
        ],
    )  # fmt: skip
    real = Desanonimizacao(mapa).desfazer(dec)
    meio_centavo_anon = 0.005 / f  # o arredondamento a 2 casas na escala base 100, em reais
    ajuste, manter = real.revisao
    assert (ajuste.id_posicao, manter.id_posicao) == (TESE_ACAO, TESE_CALL)
    assert ajuste.novo_stop == pytest.approx(stop_real, abs=meio_centavo_anon + 0.005)
    acao, call = real.novas
    assert (acao.ativo, call.ativo, call.series) == ("PETR4", "PETR4", ("PETRD22",))
    assert acao.stop == pytest.approx(stop_real, abs=meio_centavo_anon + 0.005)
    assert acao.alvo == pytest.approx(alvo_real, abs=meio_centavo_anon + 0.005)
    assert call.stop == pytest.approx(premio_stop, abs=meio_centavo_anon + 0.005)
    for valor in (ajuste.novo_stop, acao.stop, acao.alvo, call.stop, call.alvo):
        assert valor == round(valor, 2)  # ao centavo: passa no `em_reais` das regras
    assert real.cenario == dec.cenario and real.notas_vault == dec.notas_vault


def test_preco_abaixo_de_um_centavo_no_real_e_erro_da_decisao(traducao) -> None:
    """Na escala base 100, 0.01 de um objeto de R$ 20 é R$ 0.002: ao centavo, zero. Isso é erro da Decisão (na
    escala base 100, sem o valor real), não uma Ordem com stop 0 que só a rede do contrato pegaria."""
    mapa, _, _, _ = traducao
    f = _fator(mapa)
    dec = Decisao(
        versao=1,
        cenario="c",
        revisao=[
            RevisaoPosicao(id_posicao=mapa.teses[TESE_ACAO], acao="ajustar", novo_stop=0.01, justificativa="j"),
            RevisaoPosicao(id_posicao=mapa.teses[TESE_CALL], acao="manter", justificativa="ok"),
        ],
        novas=[
            OperacaoNova(instrumento="call", ativo=mapa.objetos["PETR4"], series=[mapa.series["PETRD22"]],
                         stop=0.01, alvo=round(1.10 * f, 2), referencia_gatilho="premio", conviccao=2,
                         prazo_pregoes=10, tese="t", invalidacao="i"),
        ],
    )  # fmt: skip
    with pytest.raises(DecisaoInvalida) as erro:
        Desanonimizacao(mapa).desfazer(dec)
    assert [e.local for e in erro.value.erros] == ["revisao[0].novo_stop", "novas[0].stop"]
    assert all("escala base 100" in e.mensagem for e in erro.value.erros)
    assert str(mapa.referencias["PETR4"]) not in str(erro.value)


def test_codigo_desconhecido_ou_ticker_real_e_violacao(traducao) -> None:
    mapa, _, _, _ = traducao
    dec = Decisao(
        versao=1,
        cenario="c",
        revisao=[RevisaoPosicao(id_posicao=TESE_ACAO, acao="manter", justificativa="id real")],
        novas=[
            OperacaoNova(instrumento="acao", ativo="PETR4", stop=90, alvo=120, referencia_gatilho="objeto",
                         conviccao=3, prazo_pregoes=5, tese="t", invalidacao="i"),
            OperacaoNova(instrumento="call", ativo=mapa.objetos["PETR4"], series=["PETRC22"], stop=1, alvo=9,
                         referencia_gatilho="premio", conviccao=3, prazo_pregoes=5, tese="t", invalidacao="i"),
        ],
    )  # fmt: skip
    with pytest.raises(DecisaoInvalida) as erro:
        Desanonimizacao(mapa).desfazer(dec)
    assert [e.local for e in erro.value.erros] == ["revisao[0].id_posicao", "novas[0].ativo", "novas[1].series[0]"]
    assert "PETR4" not in str(erro.value) and "PETRC22" not in str(erro.value)  # a mensagem não ecoa o ticker real


def test_erros_da_nova_tentativa_sem_nada_real(traducao) -> None:
    mapa, _, _, _ = traducao
    d = Desanonimizacao(mapa)
    mensagem = (
        f"- novas[0]: stop 21.80 acima da referência (o fechamento do objeto/ativo em 2012-03-01: 22.05; PETR4); "
        f"posição {TESE_ACAO!r}, série PETRC22, 400 das 1000 ações"
    )
    limpa = d.anonimizar_erros(mensagem)
    assert "22.05" not in limpa and "21.80" not in limpa and "[valor]" in limpa
    assert mapa.ativos["PETR4"] in limpa and mapa.teses[TESE_ACAO] in limpa and "400 das 1000" in limpa
    assert escanear_texto(limpa, D, datas=mapa.proibidos()) == []
    assert (
        d.anonimizar_texto('{"ativo": "PETR4", "stop": 95.5}') == f'{{"ativo": "{mapa.ativos["PETR4"]}", "stop": 95.5}}'
    )


def test_erros_que_ainda_vazam_viram_o_aviso_generico(traducao, monkeypatch: pytest.MonkeyPatch) -> None:
    mapa, _, _, _ = traducao
    monkeypatch.setattr(an.MapaAnonimo, "texto", lambda self, valor: valor)  # limpeza quebrada
    d = Desanonimizacao(mapa)
    assert d.anonimizar_erros("- novas[0]: PETR4 fora do Universo") == ERROS_OMITIDOS
    assert "PETR4" not in d.anonimizar_texto('{"ativo": "PETR4"}')


def test_mapa_para_json_tem_os_reais(traducao) -> None:
    mapa, _, _, _ = traducao
    j = mapa.para_json()
    assert j["d"] == D.isoformat() and j["ativos"]["PETR4"] == mapa.ativos["PETR4"]
    assert j["referencias"]["PETR4"].startswith("22.05")
