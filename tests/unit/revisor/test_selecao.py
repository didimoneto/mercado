"""Seleção estatística de Versões (`mercado.revisor.selecao`; PRD revisor RF-16 a RF-21, ADR 0003 e 0013): critérios
de candidata e de Promoção, Sharpe deflacionado, bootstrap pareado e alerta do Teste."""

from __future__ import annotations

import math
from datetime import date, timedelta
from decimal import Decimal

import numpy as np
import polars as pl
import pytest
from fixtures.metricas_sinteticas import metricas
from scipy.stats import kurtosis, norm, skew

from mercado.backtest.metricas import cdi_diario, retornos_diarios, sharpe
from mercado.backtest.persistencia import SCHEMA_PATRIMONIO
from mercado.revisor import selecao as s
from mercado.revisor.config import CfgBootstrap, cfg_ciclo_padrao
from mercado.revisor.contador import ContagemTentativas

# --- critérios de candidata e de Promoção -----------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("vigente", "candidata", "aprovada"),
    [
        (0.0, 0.09, False),
        (0.0, 0.10, True),
        (0.5, 0.59, False),
        (0.5, 0.60, True),
        (1.10, 1.19, False),
        (1.10, 1.20, True),  # 1.20 − 1.10 = 0.0999…98 em float: a fronteira não pode depender do arredondamento
        (-0.30, -0.21, False),
        (-0.30, -0.20, True),
        (0.7, 1.5, True),
        (0.7, 0.3, False),
    ],
)
def test_candidata_na_fronteira_do_delta_sharpe(vigente: float, candidata: float, aprovada: bool):
    v = s.criterio_candidata(metricas(candidata), metricas(vigente))
    assert v.aprovado is aprovada
    assert v.criterio == "candidata"
    assert v.delta_sharpe == pytest.approx(candidata - vigente)
    assert (v.sharpe, v.sharpe_vigente) == (candidata, vigente)
    assert bool(v.motivos) is not aprovada


@pytest.mark.parametrize(("drawdown", "aprovada"), [(0.0, True), (0.199, True), (0.200, True), (0.201, False)])
def test_candidata_na_fronteira_do_drawdown(drawdown: float, aprovada: bool):
    v = s.criterio_candidata(metricas(1.0, drawdown), metricas(0.5, 0.05))
    assert v.aprovado is aprovada
    assert v.drawdown_maximo == drawdown


def test_drawdown_da_vigente_nao_entra_no_criterio():
    assert s.criterio_candidata(metricas(1.0, 0.1), metricas(0.5, 0.35)).aprovado


def test_candidata_reprovada_pelos_dois_motivos():
    v = s.criterio_candidata(metricas(0.55, 0.25), metricas(0.5))
    assert not v.aprovado
    assert len(v.motivos) == 2
    assert "ΔSharpe" in v.motivos[0] and "drawdown" in v.motivos[1]


def test_metrica_alvo_indefinida_vale_zero():
    """Sem desvio do excesso (a Rodada rendeu o CDI) o Sharpe é indefinido no `metricas.json`: vale 0 na comparação."""
    assert s.sharpe_comparavel(metricas(None)) == 0.0
    assert s.criterio_candidata(metricas(0.10), metricas(None)).aprovado
    assert not s.criterio_candidata(metricas(None), metricas(0.0)).aprovado
    assert s.criterio_candidata(metricas(None), metricas(-0.5)).aprovado


def test_metrica_alvo_indefinida_por_falta_de_pregoes_e_incomparavel():
    with pytest.raises(s.MetricasIncomparaveis, match="pregões"):
        s.sharpe_comparavel(metricas(None, pregoes=2))


@pytest.mark.parametrize("split", ["treino", "teste"])
def test_criterios_so_na_validacao(split: str):
    with pytest.raises(s.MetricasIncomparaveis, match="Validação"):
        s.criterio_candidata(metricas(1.0, split=split), metricas(0.5, split=split))
    with pytest.raises(s.MetricasIncomparaveis, match="Validação"):
        s.criterio_candidata(metricas(1.0), metricas(0.5, split=split))
    with pytest.raises(s.MetricasIncomparaveis, match="Validação"):
        s.criterio_promocao(metricas(1.0), metricas(1.0, split=split), metricas(0.5))


@pytest.mark.parametrize(
    "outro",
    [{"inicio": "2020-01-03"}, {"fim": "2022-12-28"}, {"pregoes": 744}],
)
def test_criterios_exigem_o_mesmo_periodo(outro: dict[str, object]):
    with pytest.raises(s.MetricasIncomparaveis, match="período"):
        s.criterio_candidata(metricas(1.0, **outro), metricas(0.5))  # type: ignore[arg-type]
    with pytest.raises(s.MetricasIncomparaveis, match="período"):
        s.criterio_promocao(metricas(1.0), metricas(1.0, **outro), metricas(0.5))  # type: ignore[arg-type]


@pytest.mark.parametrize(
    ("vigente", "nomeada", "drawdown", "aprovada"),
    [(1.10, 1.19, 0.1, False), (1.10, 1.20, 0.1, True), (0.5, 0.8, 0.200, True), (0.5, 0.8, 0.201, False)],
)
def test_promocao_na_fronteira(vigente: float, nomeada: float, drawdown: float, aprovada: bool):
    v = s.criterio_promocao(metricas(nomeada, drawdown), metricas(0.2), metricas(vigente))
    assert v.aprovado is aprovada
    assert v.criterio == "promocao"


def test_promocao_decide_pela_nomeada_e_o_anonimizado_so_informa():
    alta = s.criterio_promocao(metricas(1.5), metricas(0.1, 0.5), metricas(0.5))
    assert alta.aprovado  # nem a anonimizada pior, nem com drawdown violado, bloqueia a Promoção
    assert alta.sharpe_anonimizado == 0.1
    assert alta.contaminacao == pytest.approx(1.4)  # nomeada − anonimizada
    baixa = s.criterio_promocao(metricas(0.55), metricas(2.0), metricas(0.5))
    assert not baixa.aprovado  # nem a anonimizada melhor salva a nomeada
    assert baixa.contaminacao == pytest.approx(-1.45)


def test_candidata_nao_tem_contaminacao():
    v = s.criterio_candidata(metricas(1.0), metricas(0.5))
    assert v.sharpe_anonimizado is None and v.contaminacao is None


def test_criterio_usa_os_parametros_dados():
    cfg = cfg_ciclo_padrao().selecao.model_copy(update={"delta_sharpe_min": Decimal("0.30")})
    assert not s.criterio_candidata(metricas(0.75), metricas(0.5), cfg).aprovado
    assert s.criterio_candidata(metricas(0.80), metricas(0.5), cfg).aprovado


# --- Sharpe deflacionado ----------------------------------------------------------------------------------------------

# Bailey & López de Prado (2014), "The Deflated Sharpe Ratio: Correcting for Selection Bias, Backtest Overfitting and
# Non-Normality", J. Portfolio Management 40(5), seção "A numerical example": N = 100 tentativas, variância dos
# Sharpes anualizados entre elas = 1/2, o melhor com Sharpe anualizado 2,5 em T = 1250 observações diárias (250 por
# ano), assimetria −3 e curtose 10. O artigo dá SR0 ≈ 0,1132 (não anualizado) e DSR ≈ 0,9004.
_DIAS_ANO_ARTIGO = 250
_SR_ARTIGO = 2.5 / math.sqrt(_DIAS_ANO_ARTIGO)
_VAR_ARTIGO = 0.5 / _DIAS_ANO_ARTIGO


def test_sharpe_minimo_esperado_reproduz_o_artigo():
    assert s.sharpe_minimo_esperado(100, _VAR_ARTIGO) == pytest.approx(0.1132, abs=1e-4)


def test_sharpe_deflacionado_reproduz_o_artigo():
    dsr = s.sharpe_deflacionado(_SR_ARTIGO, 100, _VAR_ARTIGO, 1250, -3.0, 10.0)
    assert dsr == pytest.approx(0.9004, abs=1e-4)


def test_uma_tentativa_e_o_sharpe_probabilistico_contra_zero():
    sr, t, g3, g4 = 0.05, 500, 0.0, 3.0
    esperado = float(norm.cdf(sr * math.sqrt(t - 1) / math.sqrt(1 - g3 * sr + (g4 - 1) / 4 * sr**2)))
    assert s.sharpe_minimo_esperado(1, 0.01) == 0.0
    assert s.sharpe_deflacionado(sr, 1, 0.01, t, g3, g4) == pytest.approx(esperado)
    assert s.sharpe_deflacionado(sr, 5, 0.0, t, g3, g4) == pytest.approx(esperado)  # sem dispersão entre tentativas


def test_mais_tentativas_deflacionam_mais():
    valores = [s.sharpe_deflacionado(_SR_ARTIGO, n, _VAR_ARTIGO, 1250, -3.0, 10.0) for n in (2, 10, 100, 1000)]
    assert valores == sorted(valores, reverse=True)
    assert all(0.0 < v < 1.0 for v in valores)


@pytest.mark.parametrize(
    "args",
    [
        (0.1, 0, 0.01, 100, 0.0, 3.0),  # nenhuma tentativa
        (0.1, 5, -0.01, 100, 0.0, 3.0),  # variância negativa
        (0.1, 5, 0.01, 1, 0.0, 3.0),  # uma observação
        (0.5, 5, 0.01, 100, 5.0, 3.0),  # 1 − γ3·SR + (γ4 − 1)/4·SR² ≤ 0
    ],
)
def test_sharpe_deflacionado_recusa_entradas_invalidas(args: tuple[float, int, float, int, float, float]):
    with pytest.raises(ValueError):
        s.sharpe_deflacionado(*args)


def test_sharpe_deflacionado_da_rodada_desanualiza_as_tentativas():
    rng = np.random.default_rng(7)
    excesso = rng.normal(0.0008, 0.01, 750)
    sharpes = tuple(float(x) for x in np.linspace(-0.2, 1.4, 12))
    contagem = ContagemTentativas(carga_id="c1", sharpes=sharpes, limite=30)
    sr = float(np.mean(excesso) / np.std(excesso, ddof=1))
    var = float(np.var(sharpes, ddof=1))
    esperado = s.sharpe_deflacionado(
        sr, 12, var / 252, 750, float(skew(excesso)), float(kurtosis(excesso, fisher=False))
    )
    assert s.sharpe_deflacionado_da_rodada(excesso, contagem) == pytest.approx(esperado)


def test_sharpe_deflacionado_da_rodada_sem_variancia_e_sem_desvio():
    contagem = ContagemTentativas(carga_id="c1", sharpes=(0.3,), limite=30)
    assert 0.5 < s.sharpe_deflacionado_da_rodada(np.tile([0.0011, -0.0009], 50), contagem) < 1
    with pytest.raises(ValueError, match="desvio"):
        s.sharpe_deflacionado_da_rodada(np.zeros(100), contagem)


def test_sharpe_deflacionado_da_rodada_exige_a_rodada_no_contador():
    """Contagem vazia = o chamador esqueceu de registrar a Rodada: erro, não N = 1 silencioso."""
    vazia = ContagemTentativas(carga_id="c1", sharpes=(), limite=30)
    with pytest.raises(ValueError, match="registre a Rodada"):
        s.sharpe_deflacionado_da_rodada(np.tile([0.0011, -0.0009], 50), vazia)


# --- bootstrap pareado ------------------------------------------------------------------------------------------------


def _serie(semente: int, n: int = 500, media: float = 0.0004) -> np.ndarray:
    return np.random.default_rng(semente).normal(media, 0.01, n)


def _cfg(reamostragens: int, semente: int = 0) -> CfgBootstrap:
    return cfg_ciclo_padrao().bootstrap.model_copy(update={"reamostragens": reamostragens, "semente": semente})


def test_bootstrap_com_semente_e_reprodutivel():
    a, b = _serie(1), _serie(2)
    assert s.bootstrap_pareado(a, b, _cfg(500, 3)) == s.bootstrap_pareado(a, b, _cfg(500, 3))
    assert s.bootstrap_pareado(a, b, _cfg(500, 3)) != s.bootstrap_pareado(a, b, _cfg(500, 4))


def test_bootstrap_ponto_e_a_diferenca_dos_sharpes_da_metrica_alvo():
    a, b = _serie(1), _serie(2)
    zeros = [0.0] * len(a)
    ic = s.bootstrap_pareado(a, b, _cfg(500))
    assert ic.delta_sharpe == pytest.approx(sharpe(list(a), zeros) - sharpe(list(b), zeros))  # type: ignore[operator]
    assert ic.inferior <= ic.delta_sharpe <= ic.superior
    assert (ic.nivel, ic.reamostragens, ic.semente) == (0.9, 500, 0)


def test_bootstrap_de_series_iguais_e_zero():
    a = _serie(1)
    ic = s.bootstrap_pareado(a, a.copy(), _cfg(300))
    assert (ic.delta_sharpe, ic.inferior, ic.superior) == (0.0, 0.0, 0.0)


def test_bootstrap_sinal_do_ic_em_casos_claros():
    """Pareado: a candidata é a vigente mais 0,1% ao dia (mesmos dias) → todo o IC acima de zero; e o inverso."""
    vig = _serie(5)
    melhor = s.bootstrap_pareado(vig + 0.001, vig, _cfg(1000))
    assert melhor.inferior > 0
    pior = s.bootstrap_pareado(vig - 0.001, vig, _cfg(1000))
    assert pior.superior < 0


def test_bootstrap_nao_pareado_cobre_o_zero_com_ruido():
    ic = s.bootstrap_pareado(_serie(11, media=0.0003), _serie(12, media=0.0003), _cfg(1000))
    assert ic.inferior < 0 < ic.superior


def test_bootstrap_amostra_sem_desvio_vale_zero():
    """Uma reamostragem só com dias iguais tem Sharpe indefinido: vale 0, como a Métrica-alvo indefinida."""
    plana = np.full(50, 0.0)
    ic = s.bootstrap_pareado(np.full(50, 0.001), plana, _cfg(200))
    assert (ic.delta_sharpe, ic.inferior, ic.superior) == (0.0, 0.0, 0.0)


def test_bootstrap_usa_a_configuracao_padrao():
    cfg = cfg_ciclo_padrao().bootstrap
    ic = s.bootstrap_pareado(_serie(1, n=60), _serie(2, n=60))
    assert (ic.reamostragens, ic.semente, ic.nivel) == (cfg.reamostragens, cfg.semente, float(cfg.confianca))


@pytest.mark.parametrize(("a", "b"), [(np.zeros(10), np.zeros(11)), (np.zeros(1), np.zeros(1))])
def test_bootstrap_recusa_series_desalinhadas_ou_curtas(a: np.ndarray, b: np.ndarray):
    with pytest.raises(ValueError):
        s.bootstrap_pareado(a, b, _cfg(100))


# --- retornos em excesso do patrimônio gravado ------------------------------------------------------------------------


def _patrimonio(valores: list[str], cdi: list[str | None], inicio: date = date(2020, 1, 2)) -> pl.DataFrame:
    linhas = [
        {
            "data": inicio + timedelta(days=i),
            "caixa": Decimal(v),
            "valor_posicoes": Decimal(0),
            "patrimonio": Decimal(v),
            "retorno": None,
            "cdi": None if c is None else Decimal(c),
            "rendimento_cdi": Decimal(0),
            "ibov": None,
            "bova11": None,
        }
        for i, (v, c) in enumerate(zip(valores, cdi, strict=True))
    ]
    return pl.DataFrame(linhas, schema=SCHEMA_PATRIMONIO)


def test_excesso_diario_e_o_da_metrica_alvo():
    valores, cdi = ["100", "101", "100.5", "102"], [None, "0.05", None, "0.04"]
    excesso = s.excesso_diario(_patrimonio(valores, cdi))
    r = retornos_diarios([Decimal(v) for v in valores])
    c = cdi_diario([None if x is None else Decimal(x) for x in cdi])
    assert excesso.tolist() == pytest.approx([a - b for a, b in zip(r, c, strict=True)])


def test_excessos_pareados_exigem_as_mesmas_datas():
    a = _patrimonio(["100", "101", "102"], [None, "0.05", "0.05"])
    b = _patrimonio(["100", "99", "98"], [None, "0.05", "0.05"])
    ea, eb = s.excessos_pareados(a, b)
    assert len(ea) == len(eb) == 2
    outro = _patrimonio(["100", "99", "98"], [None, "0.05", "0.05"], inicio=date(2020, 1, 3))
    with pytest.raises(s.MetricasIncomparaveis, match="datas"):
        s.excessos_pareados(a, outro)


# --- Teste periódico --------------------------------------------------------------------------------------------------


@pytest.mark.parametrize("promocoes", [5, 10, 15])
def test_teste_devido_a_cada_5_promocoes(promocoes: int):
    assert s.teste_devido(promocoes)


@pytest.mark.parametrize("promocoes", [0, 1, 4, 6, 9])
def test_teste_nao_devido(promocoes: int):
    assert not s.teste_devido(promocoes)


@pytest.mark.parametrize(
    ("validacao", "teste", "alerta"),
    [
        (1.0, 0.5, False),
        (1.0, 0.49, True),
        (1.1, 0.55, False),
        (1.1, 0.54, True),
        (1.0, 1.4, False),
        # Validação ≤ 0: a regra literal `sr_t < 0,5 × sr_v` (conservadora, mais pausas) até o usuário decidir
        # (PENDENCIAS [prd-revisor #1] m7). Validação −1,0 com Teste −0,8 (melhor) alerta; com −0,4, não.
        (-1.0, -0.8, True),
        (-1.0, -0.4, False),
        (0.0, -0.01, True),
        (0.0, 0.0, False),
    ],
)
def test_alerta_do_teste_pelo_sharpe(validacao: float, teste: float, alerta: bool):
    a = s.alerta_teste(metricas(teste, split="teste"), metricas(validacao))
    assert a.alerta is alerta
    assert a.limite_sharpe == pytest.approx(0.5 * validacao)
    assert bool(a.motivos) is alerta


@pytest.mark.parametrize(("drawdown", "alerta"), [(0.2, False), (0.201, True)])
def test_alerta_do_teste_pelo_drawdown(drawdown: float, alerta: bool):
    assert s.alerta_teste(metricas(2.0, drawdown, split="teste"), metricas(1.0)).alerta is alerta


def test_alerta_do_teste_com_sharpe_indefinido():
    assert s.alerta_teste(metricas(None, split="teste"), metricas(1.0)).alerta
    assert not s.alerta_teste(metricas(None, split="teste"), metricas(None)).alerta


def test_alerta_do_teste_exige_os_splits_certos():
    with pytest.raises(s.MetricasIncomparaveis, match="Teste"):
        s.alerta_teste(metricas(1.0), metricas(1.0))
    with pytest.raises(s.MetricasIncomparaveis, match="Validação"):
        s.alerta_teste(metricas(1.0, split="teste"), metricas(1.0, split="treino"))
