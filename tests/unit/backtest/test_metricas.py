"""Métricas da Rodada em séries sintéticas com o valor calculado à mão (`backtest.metricas`)."""

from __future__ import annotations

import json
import math
from dataclasses import replace
from datetime import date, timedelta
from decimal import Decimal

import pytest
from pydantic import ValidationError

from mercado.backtest import metricas as m
from mercado.backtest.config import cfg_backtest_padrao
from mercado.backtest.conta import Conta, DebitoIR
from mercado.backtest.resultado import PatrimonioDia, PosicaoDia, ResultadoRodada
from mercado.backtest.trades import Trade

D0 = date(2012, 1, 2)


def _datas(n: int) -> list[date]:
    return [D0 + timedelta(days=i) for i in range(n)]


def test_retornos_diarios():
    assert m.retornos_diarios([Decimal(100), Decimal(110), Decimal(99)]) == pytest.approx([0.10, -0.10])
    assert m.retornos_diarios([Decimal(100)]) == []


def test_cdi_diario_em_fracao_sem_o_primeiro_pregao():
    assert m.cdi_diario([None, Decimal(1), None, Decimal("0.5")]) == [0.01, 0.0, 0.005]


def test_sharpe_sobre_o_cdi_a_mao():
    # excesso [0.01, 0.03]: média 0,02, desvio amostral √(2 × 0,01²) = 0,01√2 → 0,02 / 0,01√2 × √252 = √504
    assert m.sharpe([0.02, 0.04], [0.01, 0.01]) == pytest.approx(math.sqrt(504))


def test_sharpe_sem_desvio_ou_com_um_retorno_e_none():
    assert m.sharpe([0.001, 0.001, 0.001], [0.001, 0.001, 0.001]) is None  # só caixa: rende o CDI exato
    assert m.sharpe([0.01], [0.0]) is None
    with pytest.raises(ValueError, match="retornos"):
        m.sharpe([0.01, 0.02], [0.0])


def test_sortino_a_mao():
    # excesso [0,02, −0,01]: média 0,005; desvio negativo √(0,01² / 2) → 0,005 / (0,01/√2) × √252 = √126
    assert m.sortino([0.02, -0.01], [0.0, 0.0]) == pytest.approx(math.sqrt(126))
    assert m.sortino([0.02, 0.01], [0.0, 0.0]) is None  # sem excesso negativo


def test_volatilidade_a_mao():
    assert m.volatilidade([0.01, 0.03]) == pytest.approx(0.01 * math.sqrt(2) * math.sqrt(252))
    assert m.volatilidade([0.01]) is None


def test_anualizar():
    assert m.anualizar(0.21, 504) == pytest.approx(0.10)  # 1,21^(252/504) = 1,1
    assert m.anualizar(0.10, 252) == pytest.approx(0.10)
    assert m.anualizar(0.10, 0) is None
    assert m.anualizar(-1.0, 252) is None


def test_drawdown_maximo_pico_vale_e_duracao():
    valores = [Decimal(v) for v in (100, 120, 90, 95, 130, 117)]
    datas = _datas(6)
    dd = m.drawdown(valores, datas)
    assert dd.maximo == pytest.approx(0.25)  # 120 → 90
    assert (dd.pico, dd.vale) == (datas[1], datas[2])
    assert dd.duracao_pregoes == 2  # 90 e 95 abaixo de 120; depois só 117 abaixo de 130


def test_drawdown_nao_recuperado_conta_ate_o_fim_e_sem_queda_e_zero():
    dd = m.drawdown([Decimal(v) for v in (100, 99, 98, 97)], _datas(4))
    assert dd.duracao_pregoes == 3 and dd.maximo == pytest.approx(0.03)
    subida = m.drawdown([Decimal(v) for v in (100, 101, 102)], _datas(3))
    assert (subida.maximo, subida.pico, subida.vale, subida.duracao_pregoes) == (0.0, None, None, 0)


def test_drawdown_com_pico_nao_positivo_e_zero_e_sem_duracao():
    # Com pico <= 0 não há drawdown definido: cada pregão conta como novo pico.
    dd = m.drawdown([Decimal(v) for v in (0, -5, -10)], _datas(3))
    assert (dd.maximo, dd.pico, dd.vale, dd.duracao_pregoes) == (0.0, None, None, 0)


def test_retorno_do_benchmark_ignora_valores_ausentes():
    assert m.retorno_do_benchmark([None, Decimal(100), None, Decimal(110)]) == pytest.approx(0.10)
    assert m.retorno_do_benchmark([None, Decimal(100)]) is None


def test_serie_drawdown_e_a_base_do_drawdown():
    valores = [Decimal(v) for v in (100, 120, 90, 95, 130, 117)]
    serie = m.serie_drawdown(valores)
    assert serie == pytest.approx([0.0, 0.0, 0.25, 1 - 95 / 120, 0.0, 0.1])
    assert max(serie) == pytest.approx(m.drawdown(valores, _datas(6)).maximo)
    assert m.serie_drawdown([]) == []


def test_normalizar_benchmark_e_o_retorno_usam_a_mesma_regra():
    valores = [None, Decimal(0), Decimal(100), None, Decimal(110)]
    # Zero (ou negativo) não é cotação: conta como ausente, e a base é o primeiro valor conhecido.
    assert m.normalizar_benchmark(valores) == [None, None, 1.0, None, pytest.approx(1.1)]
    assert m.retorno_do_benchmark(valores) == pytest.approx(0.10)
    assert m.normalizar_benchmark([None, None]) == [None, None]


def test_serie_cdi_acumula_desde_o_segundo_pregao():
    assert m.serie_cdi([None, Decimal(1), Decimal(1)]) == pytest.approx([1.0, 1.01, 1.01**2])
    assert m.serie_cdi([]) == []


def test_serie_exposicao_por_classe_e_total():
    d = _datas(2)
    serie = m.serie_exposicao(
        d, [Decimal(100), Decimal(0)], [(d[0], "acao", Decimal(30)), (d[0], "opcao", Decimal(-10))]
    )
    assert serie.por_classe == {"acao": [pytest.approx(0.3), 0.0], "opcao": [pytest.approx(0.1), 0.0]}
    assert serie.total == [pytest.approx(0.4), 0.0]  # patrimônio ≤ 0: 0


def _trade(pnl: str, *, aberto: bool = False, retorno: float | None = None, motivo: str | None = "prazo") -> Trade:
    return Trade(
        id_tese="t",
        tese=None,
        instrumento="acao",
        ativo="PETR4",
        pernas="",
        conviccao=3,
        stop=None,
        alvo=None,
        referencia_gatilho="objeto",
        data_entrada=D0,
        quantidade=100,
        preco_entrada=Decimal(10),
        data_saida=None if aberto else D0,
        preco_saida=None,
        motivo_saida=None if aberto else motivo,
        aberto=aberto,
        day_trade=False,
        pregoes=1,
        valor_entrada=Decimal(1000),
        pnl_bruto=Decimal(pnl),
        custos=Decimal(0),
        proventos=Decimal(0),
        pnl_liquido=Decimal(pnl),
        retorno=retorno,
        mfe=0.1,
        mae=-0.1,
        alvo_antes_do_stop={"alvo": True, "stop": False}.get(motivo or "") if not aberto else None,
    )


def test_metricas_dos_trades_a_mao():
    trades = [
        _trade("100", retorno=0.10, motivo="alvo"),
        _trade("-50", retorno=-0.05, motivo="stop"),
        _trade("30", retorno=0.03, motivo="alvo"),
        _trade("-10", retorno=-0.01, motivo="prazo"),
        _trade("0", retorno=0.0, motivo="prazo"),  # a zero: não é acerto nem entra nas médias de ganho e perda
        _trade("999", aberto=True),  # aberto no fim: fora das estatísticas
    ]
    t = m.metricas_trades(trades)
    assert (t.fechados, t.abertos_no_fim) == (5, 1)
    assert t.hit_rate == 0.4  # 2 ganhos em 5 fechados
    assert t.payoff == pytest.approx(65 / 30)  # média dos ganhos 65 / |média das perdas| 30 (sem o trade a zero)
    assert t.expectativa == Decimal("14.00")  # (100 − 50 + 30 − 10 + 0) / 5
    assert t.expectativa_retorno == pytest.approx(0.014)
    assert (t.media_ganho, t.media_perda) == (Decimal("65.00"), Decimal("-30.00"))
    assert t.alvo_antes_do_stop == pytest.approx(2 / 3)  # 2 alvos, 1 stop; o prazo não conta
    assert t.motivos_saida == {"alvo": 2, "prazo": 2, "stop": 1}
    assert t.model_dump(mode="json")["media_perda"] == "-30.00"  # dinheiro ao centavo, em texto


def test_metricas_dos_trades_sem_trades_ou_sem_perdas():
    vazio = m.metricas_trades([])
    assert (vazio.hit_rate, vazio.payoff, vazio.expectativa) == (None, None, None)
    so_ganhos = m.metricas_trades([_trade("10", retorno=0.01), _trade("0", retorno=0.0)])
    assert so_ganhos.hit_rate == 0.5 and so_ganhos.payoff is None and so_ganhos.media_perda is None


def _resultado(
    patrimonios: list[str],
    *,
    cdi: list[str | None] | None = None,
    ibov: list[str | None] | None = None,
    posicoes: tuple[PosicaoDia, ...] = (),
    conta: Conta | None = None,
) -> ResultadoRodada:
    datas = _datas(len(patrimonios))
    cdi = cdi or [None] * len(patrimonios)
    ibov = ibov or [None] * len(patrimonios)
    dias = tuple(
        PatrimonioDia(
            data=d,
            caixa=Decimal(p),
            valor_posicoes=Decimal(0),
            patrimonio=Decimal(p),
            cdi=None if c is None else Decimal(c),
            rendimento_cdi=Decimal(0),
            ibov=None if i is None else Decimal(i),
        )
        for d, p, c, i in zip(datas, patrimonios, cdi, ibov, strict=True)
    )
    return ResultadoRodada(
        inicio=datas[0],
        fim=datas[-1],
        contrato_ordem=1,
        cfg=cfg_backtest_padrao(),
        capital_inicial=Decimal(patrimonios[0]),
        patrimonio=dias,
        execucoes=(),
        nao_executadas=(),
        recusadas=(),
        eventos=(),
        creditos=(),
        ajustes_corporativos=(),
        apuracoes_ir=(),
        pagamentos_ir=(),
        conta=conta or Conta.nova(Decimal(patrimonios[-1])),
        acessos_painel=0,
        posicoes=posicoes,
    )


def test_calcular_metricas_em_serie_sintetica():
    # 100 → 102 → 100,98 → 103,0 com CDI de 1% ao dia: excesso [0,01, −0,02, 0,0100...]
    r = _resultado(
        ["100", "102", "100.98", "102.9996"],
        cdi=[None, "1", "1", "1"],
        ibov=["1000", "1010", None, "1050"],
    )
    met = m.calcular_metricas(r, [], split="treino")
    retornos = [0.02, -0.01, 0.02]
    excesso = [x - 0.01 for x in retornos]
    esperado = sum(excesso) / 3 / math.sqrt(sum((e - sum(excesso) / 3) ** 2 for e in excesso) / 2) * math.sqrt(252)
    assert met.split == "treino" and met.pregoes == 4
    assert met.metrica_alvo.nome == "sharpe_cdi"
    assert met.metrica_alvo.valor == pytest.approx(esperado)
    assert met.carteira.retorno_total == pytest.approx(0.029996)
    assert met.carteira.retorno_anualizado == pytest.approx(1.029996 ** (252 / 3) - 1)
    assert met.metrica_alvo.drawdown_maximo == pytest.approx(0.01)
    assert met.metrica_alvo.violacao_drawdown is False
    assert met.benchmarks.cdi_acumulado == pytest.approx(1.01**3 - 1)
    assert met.benchmarks.vs_cdi == pytest.approx(0.029996 - (1.01**3 - 1))
    assert met.benchmarks.ibov == pytest.approx(0.05)
    assert met.benchmarks.vs_ibov == pytest.approx(0.029996 - 0.05)
    assert met.benchmarks.bova11 is None and met.benchmarks.vs_bova11 is None
    assert met.suspeita is None


def test_violacao_de_drawdown_acima_de_20_por_cento():
    met = m.calcular_metricas(_resultado(["100", "120", "95", "96"]), [], split="validacao")
    assert met.metrica_alvo.drawdown_maximo == pytest.approx(25 / 120)
    assert met.metrica_alvo.violacao_drawdown is True
    no_limite = m.calcular_metricas(_resultado(["100", "80"]), [], split="treino")
    assert no_limite.metrica_alvo.violacao_drawdown is False  # 20% exatos não violam (> 20%)


def test_ir_a_pagar_no_fim_e_o_retorno_liquido_de_ir():
    conta = Conta.nova(Decimal("110"))
    conta.ir_pendente.append(DebitoIR(date(2012, 1, 1), "darf", Decimal("1.50"), date(2012, 2, 1)))
    met = m.calcular_metricas(_resultado(["100", "110"], conta=conta), [], split="treino")
    assert met.carteira.patrimonio_final == Decimal("110.00")
    assert met.carteira.retorno_total == pytest.approx(0.10)
    assert met.custos_ir.ir_a_pagar_no_fim == Decimal("1.50")
    assert met.custos_ir.patrimonio_final_liquido_ir == Decimal("108.50")
    assert met.custos_ir.retorno_total_liquido_ir == pytest.approx(0.085)


def test_exposicao_media_e_turnover():
    d = _datas(2)
    pos = (
        PosicaoDia(d[1], "PETR4", "t", "acao", None, 10, Decimal(1), Decimal(5), Decimal(5), Decimal(5)),
        PosicaoDia(
            d[1], "PETRC22@2012-03-19", "v", "opcao", "PETR4", -10, Decimal(1), Decimal(1), Decimal(1), Decimal(1)
        ),
    )
    r = _resultado(["100", "100"], posicoes=pos)
    # dia 0 sem posição (0); dia 1: (|50| + |−10|) / 100 = 0,6 → média 0,3
    assert m.exposicao_media(r.patrimonio, r.posicoes) == pytest.approx(0.3)
    met = m.calcular_metricas(r, [], split="treino")
    assert met.carteira.exposicao_media == pytest.approx(0.3)
    assert met.carteira.turnover == 0.0


def test_taxas_de_ordens_contam_as_invalidas_na_leitura():
    r = replace(_resultado(["100", "100"]), ordens_recebidas=3)
    met = m.calcular_metricas(r, [], split="treino", ordens_invalidas=1)
    assert met.ordens.recebidas == 4 and met.ordens.recusadas == 1
    assert met.ordens.taxa_recusadas == 0.25 and met.ordens.taxa_nao_executadas == 0.0
    sem_ordens = m.calcular_metricas(_resultado(["100", "100"]), [], split="treino")
    assert sem_ordens.ordens.taxa_recusadas is None


def test_metricas_json_e_o_contrato_ida_e_volta():
    """`metricas.json` (dump JSON) volta ao mesmo `Metricas`; dinheiro ao centavo em texto, sem chaves repetidas."""
    conta = Conta.nova(Decimal("110"))
    conta.ir_pendente.append(DebitoIR(date(2012, 1, 1), "darf", Decimal("1.505"), date(2012, 2, 1)))
    met = m.calcular_metricas(_resultado(["100", "120", "110.123"], conta=conta), [_trade("10")], split="treino")
    dados = met.model_dump(mode="json")
    assert dados["carteira"]["patrimonio_final"] == "110.12" and dados["custos_ir"]["ir_a_pagar_no_fim"] == "1.50"
    assert dados["inicio"] == D0.isoformat() and dados["carteira"]["drawdown_pico"] == _datas(2)[1].isoformat()
    assert not {"sharpe_cdi", "drawdown_maximo", "violacao_drawdown"} & set(dados["carteira"])
    assert m.Metricas.model_validate_json(json.dumps(dados)) == met
    with pytest.raises(ValidationError):
        m.Metricas.model_validate({**dados, "extra": 1})


def test_split_do_contrato_e_um_dos_nomes_de_split():
    """`metricas.json` é lido por outros PRDs: o Split só pode ser um dos `NOMES_SPLIT`."""
    from mercado.backtest.splits import NOMES_SPLIT

    met = m.calcular_metricas(_resultado(["100", "100"]), [], split="validacao")
    dados = met.model_dump(mode="json")
    assert dados["split"] in NOMES_SPLIT
    with pytest.raises(ValidationError):
        m.Metricas.model_validate({**dados, "split": "paper"})
