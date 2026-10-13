"""Seleção estatística de Versões (PRD revisor RF-16 a RF-21; ADR 0003 e 0013; techspec "Integridade da Avaliação").

Módulo puro (sem LLM e sem disco além da leitura de `config/ciclo.yaml` quando a seção não é passada). Tudo o que
decide automaticamente sobre uma Versão fica aqui:

- **critério de candidata** (`criterio_candidata`): na Validação amostrada, Métrica-alvo (Sharpe sobre o CDI) ≥
  vigente + 0,10 e drawdown máximo ≤ 20%;
- **critério de Promoção** (`criterio_promocao`): o mesmo na Rodada completa **nomeada**; a anonimizada do par só
  informa a contaminação (Δ = nomeada − anonimizada), nunca muda a decisão;
- **Sharpe deflacionado** (`sharpe_deflacionado`; Bailey & López de Prado, 2014): a probabilidade de o Sharpe
  verdadeiro superar o máximo esperado de N tentativas sem habilidade, corrigida pela assimetria e pela curtose (N e
  a variância vêm do contador de tentativas, `revisor.contador`);
- **bootstrap pareado** (`bootstrap_pareado`): IC do ΔSharpe reamostrando os mesmos dias nas duas séries;
- **alerta do Teste** (`alerta_teste`): Sharpe no Teste < 0,5 × Sharpe na Validação, ou drawdown > 20%; e quando o
  Teste é devido (`teste_devido`: a cada 5 Promoções).

O bootstrap e o Sharpe deflacionado são **informativos** (techspec): a Promoção automática usa só o critério fixo.

Convenções:

- **Métrica-alvo indefinida vale 0** (`valor_comparavel`, `sharpe_comparavel`): o `metricas.json` traz Sharpe nulo
  quando o excesso sobre o CDI não tem desvio (a Rodada rendeu o CDI: Sharpe 0 na prática). Com menos de 3 pregões
  não há o que comparar (`MetricasIncomparaveis`). O bootstrap segue a mesma regra em cada reamostragem; o raio-X do
  Treino também (`revisor.raiox`, comparação com as Estratégias de referência).
- **Fronteira do ΔSharpe**: o Δ é arredondado a 9 casas antes de comparar (`1,20 − 1,10` dá `0,0999…98` em float e
  precisa passar em +0,10). O drawdown é comparado sem arredondar, como a `violacao_drawdown` do `metricas.json`.
- **Comparabilidade**: as Rodadas comparadas são da Validação, com o mesmo período (início, fim e pregões); a base
  (`carga_id`) e as Datas de decisão são conferidas por quem as escolhe (Ciclo).
- Parâmetros em `config/ciclo.yaml` (`revisor.config`); cada função aceita a seção dela (padrão: a do projeto).
"""

from __future__ import annotations

import math
from collections.abc import Sequence
from decimal import Decimal
from typing import Literal

import numpy as np
import numpy.typing as npt
import polars as pl
from scipy.stats import kurtosis, norm, skew

from mercado.backtest.metricas import DESVIO_NULO, PREGOES_POR_ANO, Metricas, cdi_diario, retornos_diarios
from mercado.revisor.config import CfgBootstrap, CfgSelecao, CfgTeste, cfg_ciclo_padrao
from mercado.revisor.contador import ContagemTentativas
from mercado.revisor.modelos import ModeloRevisor

EULER_MASCHERONI = 0.5772156649015329
_CASAS_DELTA = 9
_PREGOES_MINIMOS = 3
"""Com menos pregões há menos de 2 retornos diários e o Sharpe não existe."""

Serie = npt.NDArray[np.float64]


class MetricasIncomparaveis(ValueError):
    """As Rodadas não podem ser comparadas: Split errado, períodos ou datas diferentes, pregões de menos."""


# --- critérios --------------------------------------------------------------------------------------------------------


class Veredito(ModeloRevisor):
    """O resultado de um critério (candidata ou Promoção) e os números que o decidiram."""

    criterio: Literal["candidata", "promocao"]
    aprovado: bool
    sharpe: float
    """Métrica-alvo da Versão nova (a nomeada, na Promoção), com indefinida = 0."""
    sharpe_vigente: float
    delta_sharpe: float
    """`sharpe − sharpe_vigente`, arredondado a 9 casas."""
    drawdown_maximo: float
    """Drawdown máximo da Versão nova (o da vigente não entra no critério)."""
    motivos: tuple[str, ...]
    """Por que foi reprovada (vazio quando aprovada)."""
    sharpe_anonimizado: float | None = None
    """Promoção: a Métrica-alvo da Rodada completa anonimizada do par (informativa)."""
    contaminacao: float | None = None
    """Promoção: `sharpe − sharpe_anonimizado` (positivo: a nomeada foi melhor, compatível com contaminação)."""


def valor_comparavel(metrica_alvo: float | None) -> float:
    """Uma Métrica-alvo para comparar: indefinida (sem desvio do excesso sobre o CDI) = 0."""
    return 0.0 if metrica_alvo is None else metrica_alvo


def sharpe_comparavel(m: Metricas) -> float:
    """A Métrica-alvo de `m` para comparar Versões: o Sharpe sobre o CDI, com indefinido (sem desvio do excesso) = 0.
    `MetricasIncomparaveis` com menos de 3 pregões."""
    if m.pregoes < _PREGOES_MINIMOS:
        raise MetricasIncomparaveis(f"Rodada de {m.pregoes} pregões: a Métrica-alvo precisa de pelo menos 3")
    return valor_comparavel(m.metrica_alvo.valor)


def criterio_candidata(cand: Metricas, vig: Metricas, cfg: CfgSelecao | None = None) -> Veredito:
    """A Versão nova vira candidata (RF-16)? Métricas das Rodadas amostradas da Validação, mesmo período."""
    _exigir_validacao(cand, vig)
    return _veredito("candidata", cand, vig, cfg or cfg_ciclo_padrao().selecao)


def criterio_promocao(
    completa_nom: Metricas, completa_anon: Metricas, vig: Metricas, cfg: CfgSelecao | None = None
) -> Veredito:
    """A candidata é promovida (RF-17)? O critério da candidata sobre a Rodada completa nomeada; a anonimizada do par
    entra só como informação de contaminação (RF-18)."""
    _exigir_validacao(completa_nom, completa_anon, vig)
    veredito = _veredito("promocao", completa_nom, vig, cfg or cfg_ciclo_padrao().selecao)
    anon = sharpe_comparavel(completa_anon)
    return veredito.model_copy(
        update={"sharpe_anonimizado": anon, "contaminacao": round(veredito.sharpe - anon, _CASAS_DELTA)}
    )


def _veredito(criterio: Literal["candidata", "promocao"], nova: Metricas, vig: Metricas, cfg: CfgSelecao) -> Veredito:
    sr, sr_vig = sharpe_comparavel(nova), sharpe_comparavel(vig)
    delta = round(sr - sr_vig, _CASAS_DELTA)
    minimo, limite = float(cfg.delta_sharpe_min), float(cfg.drawdown_max)
    dd = nova.metrica_alvo.drawdown_maximo
    motivos: list[str] = []
    if delta < minimo:
        motivos.append(f"ΔSharpe {delta:+.4f} abaixo do mínimo de {minimo:+.2f} sobre a vigente ({sr_vig:.4f})")
    if dd > limite:
        motivos.append(f"drawdown máximo {dd:.2%} acima do limite de {limite:.0%}")
    return Veredito(
        criterio=criterio,
        aprovado=not motivos,
        sharpe=sr,
        sharpe_vigente=sr_vig,
        delta_sharpe=delta,
        drawdown_maximo=dd,
        motivos=tuple(motivos),
    )


def _exigir_validacao(primeira: Metricas, *outras: Metricas) -> None:
    for m in (primeira, *outras):
        if m.split != "validacao":
            raise MetricasIncomparaveis(
                f"a seleção compara Rodadas da Validação; veio uma do Split {m.split!r} (ADR 0002)"
            )
    for m in outras:
        if (m.inicio, m.fim, m.pregoes) != (primeira.inicio, primeira.fim, primeira.pregoes):
            raise MetricasIncomparaveis(
                f"período diferente: {primeira.inicio}..{primeira.fim} ({primeira.pregoes} pregões) vs "
                f"{m.inicio}..{m.fim} ({m.pregoes} pregões)"
            )


# --- Sharpe deflacionado ----------------------------------------------------------------------------------------------


def sharpe_minimo_esperado(n_tentativas: int, var_sr_tentativas: float) -> float:
    """SR0: o máximo esperado dos Sharpes de `n_tentativas` independentes sem habilidade, com variância
    `var_sr_tentativas` entre elas (Bailey & López de Prado, 2014, eq. do "False Strategy Theorem"):
    `√V · ((1 − γ)·Φ⁻¹(1 − 1/N) + γ·Φ⁻¹(1 − 1/(N·e)))`, γ = Euler–Mascheroni. Zero com uma tentativa ou sem
    variância (sem seleção, a referência é Sharpe 0). Mesma periodicidade das observações (não anualizado)."""
    if n_tentativas < 1:
        raise ValueError(f"número de tentativas precisa ser ≥ 1: {n_tentativas}")
    if var_sr_tentativas < 0:
        raise ValueError(f"variância dos Sharpes negativa: {var_sr_tentativas}")
    if n_tentativas == 1 or var_sr_tentativas == 0:
        return 0.0
    g = EULER_MASCHERONI
    esperado = (1 - g) * float(norm.ppf(1 - 1 / n_tentativas)) + g * float(norm.ppf(1 - 1 / (n_tentativas * math.e)))
    return math.sqrt(var_sr_tentativas) * esperado


def sharpe_deflacionado(
    sr: float, n_tentativas: int, var_sr_tentativas: float, n_obs: int, assimetria: float, curtose: float
) -> float:
    """DSR (Bailey & López de Prado, 2014): `Φ((SR − SR0)·√(T − 1) / √(1 − γ3·SR + (γ4 − 1)/4·SR²))`, a probabilidade
    de o Sharpe verdadeiro superar SR0 (`sharpe_minimo_esperado`). `sr` e `var_sr_tentativas` na periodicidade das
    `n_obs` observações (não anualizados); `curtose` é a não excedente (normal = 3). Com uma tentativa é o Sharpe
    probabilístico contra 0. `ValueError` com menos de 2 observações ou com o radicando ≤ 0."""
    if n_obs < 2:
        raise ValueError(f"o Sharpe deflacionado precisa de pelo menos 2 observações: {n_obs}")
    radicando = 1 - assimetria * sr + (curtose - 1) / 4 * sr**2
    if radicando <= 0:
        raise ValueError(f"1 − γ3·SR + (γ4 − 1)/4·SR² = {radicando} ≤ 0 (assimetria/curtose incompatíveis com o SR)")
    sr0 = sharpe_minimo_esperado(n_tentativas, var_sr_tentativas)
    return float(norm.cdf((sr - sr0) * math.sqrt(n_obs - 1) / math.sqrt(radicando)))


def sharpe_deflacionado_da_rodada(excesso: Sequence[float] | Serie, contagem: ContagemTentativas) -> float:
    """O Sharpe deflacionado de uma Rodada da Validação: o Sharpe diário, a assimetria e a curtose do `excesso`
    diário sobre o CDI (`excesso_diario`) e, das tentativas na mesma Validação (`contagem`), N e a variância dos
    Sharpes anualizados desanualizada (÷ 252). Momentos populacionais (`scipy.stats.skew`/`kurtosis`, sem correção de
    viés), como no artigo. `ValueError` se o excesso não tem desvio (Sharpe indefinido) ou se a `contagem` está vazia
    (a Rodada precisa estar registrada no contador antes do DSR)."""
    if contagem.tentativas < 1:
        raise ValueError(f"nenhuma tentativa na base {contagem.carga_id}: registre a Rodada no contador antes do DSR")
    x = np.asarray(excesso, dtype=np.float64)
    desvio = float(np.std(x, ddof=1)) if len(x) >= 2 else 0.0
    if desvio <= DESVIO_NULO:
        raise ValueError("excesso sem desvio: o Sharpe da Rodada é indefinido")
    sr = float(np.mean(x)) / desvio
    var = 0.0 if contagem.variancia is None else contagem.variancia / PREGOES_POR_ANO
    return sharpe_deflacionado(sr, contagem.tentativas, var, len(x), float(skew(x)), float(kurtosis(x, fisher=False)))


# --- bootstrap pareado ------------------------------------------------------------------------------------------------


class IntervaloConfianca(ModeloRevisor):
    """IC do ΔSharpe (candidata − vigente, anualizado) pelo bootstrap pareado (percentis)."""

    delta_sharpe: float
    """O ΔSharpe na amostra original."""
    inferior: float
    superior: float
    nivel: float
    reamostragens: int
    semente: int


def bootstrap_pareado(
    r_cand: Sequence[float] | Serie,
    r_vig: Sequence[float] | Serie,
    cfg: CfgBootstrap | None = None,
) -> IntervaloConfianca:
    """Bootstrap pareado dos retornos diários em excesso sobre o CDI (`excesso_diario`) da candidata e da vigente,
    nas mesmas datas: cada reamostragem sorteia (com reposição) os mesmos dias nas duas séries e mede o ΔSharpe
    (média/desvio amostral × √252, como a Métrica-alvo; sem desvio = 0). IC de `cfg.confianca` pelos percentis, com
    `cfg.reamostragens` reamostragens e `cfg.semente` (padrão: `config/ciclo.yaml`, 5000, 90%, 0). Determinístico
    pela semente."""
    cfg = cfg or cfg_ciclo_padrao().bootstrap
    n, semente, nivel = cfg.reamostragens, cfg.semente, float(cfg.confianca)
    a, b = np.asarray(r_cand, dtype=np.float64), np.asarray(r_vig, dtype=np.float64)
    if a.shape != b.shape or a.ndim != 1:
        raise ValueError(f"séries desalinhadas: {a.shape} e {b.shape} (o bootstrap é pareado, mesmas datas)")
    if len(a) < 2:
        raise ValueError(f"o bootstrap precisa de pelo menos 2 dias: {len(a)}")
    indices = np.random.default_rng(semente).integers(0, len(a), size=(n, len(a)))
    deltas = _sharpes(a[indices]) - _sharpes(b[indices])
    cauda = (1 - nivel) / 2 * 100
    inferior, superior = np.percentile(deltas, [cauda, 100 - cauda])
    ponto = _sharpes(a[np.newaxis, :])[0] - _sharpes(b[np.newaxis, :])[0]
    return IntervaloConfianca(
        delta_sharpe=float(ponto),
        inferior=float(inferior),
        superior=float(superior),
        nivel=nivel,
        reamostragens=n,
        semente=semente,
    )


def _sharpes(amostras: Serie) -> Serie:
    """Sharpe anualizado de cada linha (0 onde o desvio é nulo)."""
    desvio = np.std(amostras, axis=1, ddof=1)
    media = np.mean(amostras, axis=1)
    com_desvio = desvio > DESVIO_NULO
    sr = np.zeros(len(amostras), dtype=np.float64)
    sr[com_desvio] = media[com_desvio] / desvio[com_desvio] * math.sqrt(PREGOES_POR_ANO)
    return sr


def excesso_diario(patrimonio: pl.DataFrame) -> Serie:
    """Os retornos diários em excesso sobre o CDI (`r − c`, a base da Métrica-alvo: `backtest.metricas`) do
    `patrimonio.parquet` de uma Rodada (colunas `patrimonio` e `cdi`)."""
    valores = [Decimal(v) for v in patrimonio["patrimonio"].to_list()]
    taxas = [None if t is None else Decimal(t) for t in patrimonio["cdi"].to_list()]
    r, c = retornos_diarios(valores), cdi_diario(taxas)
    return np.asarray([x - y for x, y in zip(r, c, strict=True)], dtype=np.float64)


def excessos_pareados(cand: pl.DataFrame, vig: pl.DataFrame) -> tuple[Serie, Serie]:
    """`excesso_diario` das duas Rodadas, que precisam ter os mesmos pregões (`MetricasIncomparaveis`)."""
    if cand["data"].to_list() != vig["data"].to_list():
        raise MetricasIncomparaveis("as Rodadas não têm as mesmas datas de pregão: o bootstrap pareado não se aplica")
    return excesso_diario(cand), excesso_diario(vig)


# --- Teste periódico --------------------------------------------------------------------------------------------------


class AlertaTeste(ModeloRevisor):
    """O resultado do Teste periódico frente à Validação (RF-21); com `alerta`, o Ciclo pausa."""

    alerta: bool
    sharpe_teste: float
    sharpe_validacao: float
    limite_sharpe: float
    """`fator × sharpe_validacao` (0,5 ×): abaixo disso, alerta."""
    drawdown_maximo: float
    motivos: tuple[str, ...]


def teste_devido(promocoes: int, cfg: CfgTeste | None = None) -> bool:
    """O Teste roda depois desta Promoção? (a cada 5: 5ª, 10ª…)."""
    a_cada = (cfg or cfg_ciclo_padrao().teste).a_cada_promocoes
    return promocoes > 0 and promocoes % a_cada == 0


def alerta_teste(teste: Metricas, validacao: Metricas, cfg: CfgTeste | None = None) -> AlertaTeste:
    """Alerta quando o Sharpe no Teste fica abaixo de 0,5 × o Sharpe na Validação (a regra literal, também com
    Sharpe da Validação ≤ 0) ou o drawdown no Teste passa de 20%. Indefinido vale 0 (`sharpe_comparavel`)."""
    if teste.split != "teste":
        raise MetricasIncomparaveis(f"o alerta do Teste precisa de uma Rodada do Teste; veio {teste.split!r}")
    if validacao.split != "validacao":
        raise MetricasIncomparaveis(f"o alerta do Teste compara com a Validação; veio {validacao.split!r}")
    cfg = cfg or cfg_ciclo_padrao().teste
    sr_t, sr_v = sharpe_comparavel(teste), sharpe_comparavel(validacao)
    limite_sr = round(float(cfg.fator_sharpe) * sr_v, _CASAS_DELTA)
    dd, limite_dd = teste.metrica_alvo.drawdown_maximo, float(cfg.drawdown_max)
    motivos: list[str] = []
    if round(sr_t, _CASAS_DELTA) < limite_sr:
        motivos.append(
            f"Sharpe no Teste {sr_t:.4f} abaixo de {float(cfg.fator_sharpe):g} × o da Validação ({sr_v:.4f})"
        )
    if dd > limite_dd:
        motivos.append(f"drawdown máximo no Teste {dd:.2%} acima do limite de {limite_dd:.0%}")
    return AlertaTeste(
        alerta=bool(motivos),
        sharpe_teste=sr_t,
        sharpe_validacao=sr_v,
        limite_sharpe=limite_sr,
        drawdown_maximo=dd,
        motivos=tuple(motivos),
    )
