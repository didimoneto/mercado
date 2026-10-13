"""Métricas da Rodada (RF-31, RF-33) e a Métrica-alvo (ADR 0003): Sharpe sobre o CDI, com drawdown máximo ≤ 20%.

Uma Rodada cobre um Split (ADR 0002), então as métricas de uma Rodada são as do Split dela (`metricas.json`
registra qual). Definições (fixas; mudar a Métrica-alvo invalida a comparação entre Versões, ADR 0003):

- retornos diários `r_t = P_t / P_{t−1} − 1` sobre o patrimônio no fechamento de pregões seguidos (n = pregões − 1);
- CDI do dia `c_t` = a taxa creditada em t sobre o caixa do fechamento de t−1 (`PatrimonioDia.cdi`, % ao dia ÷ 100;
  0 onde não houve rendimento): o retorno de quem ficou em caixa de t−1 a t;
- **Sharpe sobre o CDI** (Métrica-alvo) = `média(r − c) / desvio(r − c) × √252`, desvio amostral (n − 1); None com
  menos de 2 retornos ou desvio nulo (≤ 1e-12: uma Rodada só em caixa rende o CDI exato);
- Sortino = `média(r − c) / desvio_negativo × √252`, `desvio_negativo = √(Σ min(r − c, 0)² / n)`; None sem
  excesso negativo;
- volatilidade = desvio amostral de r × √252;
- retorno total = patrimônio final / capital inicial − 1; anualizado = `(1 + total)^(252/n) − 1`;
- CDI acumulado = Π(1 + c_t) − 1; IBOV e BOVA11 = último / primeiro valor conhecido no período − 1; "vs" = retorno
  total − retorno do benchmark (diferença simples, no período);
- drawdown_t = 1 − P_t / máx(P_0..P_t); drawdown máximo, o pico e o vale dele; duração = o maior número de pregões
  seguidos abaixo do pico anterior (inclusive um trecho não recuperado no fim). Violação: drawdown máximo > 20%;
- trades (só os fechados; os abertos no fim são contados à parte): hit rate = fração com `pnl_liquido` > 0 (sobre
  todos os fechados: um trade a zero não é acerto); payoff = média dos ganhos (> 0) / |média das perdas (< 0)| (um
  trade a zero não entra em nenhuma das duas); expectativa = média do `pnl_liquido` (R$) e do `retorno`;
- turnover = (Σ financeiro das execuções / 2) / patrimônio médio, no período e anualizado (× 252 / n);
- custos = emolumentos das execuções; IR pago = débitos de IR no caixa (IRRF e DARF); IR retido no JCP; IR a pagar
  no fim (o DARF do último mês, que vence depois da Rodada, RF-24): o patrimônio final e o retorno **líquidos de IR
  a pagar** são reportados ao lado dos brutos (os brutos continuam sendo a base das demais métricas);
- exposição média = média diária de Σ |valor das posições| (ações e pernas) / patrimônio;
- taxa de Ordens recusadas e não executadas = sobre as Ordens recebidas (pelo motor + as linhas do arquivo recusadas
  na leitura, fora do contrato).

`metricas.json` é o contrato `Metricas` (pydantic, congelado, sem campos extras), lido pelo PRD 5 (revisor), pela
sanidade (Tarefa 7, que preenche `suspeita`) e pelo dashboard (Tarefa 8): `Metricas.model_validate_json` lê o
arquivo de volta. Dinheiro em `Decimal` arredondado ao centavo (texto no JSON), razões em float, datas ISO. Cada
valor aparece uma vez: a Métrica-alvo (Sharpe sobre o CDI, drawdown máximo e a violação) fica só em `metrica_alvo`.

Contadores de saúde: Ordens recebidas, recusadas e não executadas, opções marcadas por modelo, leituras do painel e
pregões. O tempo de execução **não** entra em `metricas.json` (os artefatos não usam o relógio do sistema e são
idênticos byte a byte entre execuções): a CLI o mostra no terminal.
"""

from __future__ import annotations

import math
import statistics
from collections import defaultdict
from collections.abc import Iterable, Sequence
from dataclasses import dataclass
from datetime import date
from decimal import Decimal
from typing import Annotated, Literal

from pydantic import AfterValidator, BaseModel, ConfigDict, PlainSerializer

from mercado.backtest.conta import ZERO
from mercado.backtest.resultado import PatrimonioDia, PosicaoDia, ResultadoRodada
from mercado.backtest.splits import NomeSplit
from mercado.backtest.trades import Trade, trades_fechados
from mercado.regras.custos import CENTAVO

PREGOES_POR_ANO = 252
LIMITE_DRAWDOWN = 0.20
"""Drawdown máximo admitido pela Métrica-alvo (ADR 0003): acima disso a Versão é eliminada."""
DESVIO_NULO = 1e-12
"""Piso do desvio do excesso: abaixo disso o Sharpe é indefinido (o `revisor.selecao` usa o mesmo no bootstrap e no
Sharpe deflacionado)."""
_CEM = Decimal(100)

Dinheiro = Annotated[
    Decimal,
    AfterValidator(lambda v: v.quantize(CENTAVO)),
    PlainSerializer(lambda v: f"{v:f}", return_type=str, when_used="json"),
]
"""Reais ao centavo (texto exato no JSON: `"110.00"`)."""


class _Contrato(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")


class MetricaAlvo(_Contrato):
    """A Métrica-alvo (ADR 0003): Sharpe sobre o CDI, com a Versão eliminada se o drawdown máximo passa do limite."""

    nome: Literal["sharpe_cdi"] = "sharpe_cdi"
    valor: float | None
    limite_drawdown: float = LIMITE_DRAWDOWN
    drawdown_maximo: float
    violacao_drawdown: bool


class Carteira(_Contrato):
    capital_inicial: Dinheiro
    patrimonio_final: Dinheiro
    retorno_total: float
    retorno_anualizado: float | None
    sortino: float | None
    volatilidade: float | None
    drawdown_pico: date | None
    drawdown_vale: date | None
    drawdown_duracao_pregoes: int
    exposicao_media: float | None
    turnover: float | None
    turnover_anual: float | None


class Benchmarks(_Contrato):
    cdi_acumulado: float
    vs_cdi: float
    ibov: float | None
    vs_ibov: float | None
    bova11: float | None
    vs_bova11: float | None


class MetricasTrades(_Contrato):
    """Estatísticas dos trades fechados (os abertos no fim só são contados)."""

    fechados: int
    abertos_no_fim: int
    hit_rate: float | None
    payoff: float | None
    expectativa: Dinheiro | None
    expectativa_retorno: float | None
    media_ganho: Dinheiro | None
    media_perda: Dinheiro | None
    alvo_antes_do_stop: float | None
    mfe_medio: float | None
    mae_medio: float | None
    day_trades: int
    motivos_saida: dict[str, int]


class CustosIR(_Contrato):
    custos: Dinheiro
    ir_pago: Dinheiro
    ir_retido_jcp: Dinheiro
    ir_a_pagar_no_fim: Dinheiro
    patrimonio_final_liquido_ir: Dinheiro
    retorno_total_liquido_ir: float


class ContagemOrdens(_Contrato):
    recebidas: int
    recusadas: int
    invalidas_na_leitura: int
    nao_executadas: int
    taxa_recusadas: float | None
    taxa_nao_executadas: float | None
    execucoes: int


class Saude(_Contrato):
    opcoes_marcadas_por_modelo: int
    leituras_painel: int


class Metricas(_Contrato):
    """O `metricas.json` da Rodada (ver o módulo)."""

    split: NomeSplit
    """Um dos `backtest.splits.NOMES_SPLIT` (o contrato recusa outro nome)."""
    inicio: date
    fim: date
    pregoes: int
    metrica_alvo: MetricaAlvo
    carteira: Carteira
    benchmarks: Benchmarks
    trades: MetricasTrades
    custos_ir: CustosIR
    ordens: ContagemOrdens
    saude: Saude
    suspeita: str | None = None
    """Preenchida pela sanidade (Tarefa 7) quando a Rodada sai da tolerância; None até lá."""


@dataclass(frozen=True)
class Drawdown:
    maximo: float
    pico: date | None
    vale: date | None
    duracao_pregoes: int


def retornos_diarios(patrimonio: Sequence[Decimal]) -> list[float]:
    """`P_t / P_{t−1} − 1` (calculado em Decimal, devolvido em float)."""
    return [float(p / a - 1) for a, p in zip(patrimonio, patrimonio[1:], strict=False)]


def cdi_diario(taxas: Sequence[Decimal | None]) -> list[float]:
    """As taxas do CDI (% ao dia, None sem rendimento) em fração, alinhadas aos retornos (sem o primeiro pregão)."""
    return [0.0 if t is None else float(t / _CEM) for t in taxas[1:]]


def sharpe(retornos: Sequence[float], livre: Sequence[float]) -> float | None:
    """Sharpe sobre o CDI anualizado (a Métrica-alvo; ver o módulo)."""
    excesso = _excesso(retornos, livre)
    if len(excesso) < 2:
        return None
    desvio = statistics.stdev(excesso)
    if desvio <= DESVIO_NULO:
        return None
    return statistics.fmean(excesso) / desvio * math.sqrt(PREGOES_POR_ANO)


def sortino(retornos: Sequence[float], livre: Sequence[float]) -> float | None:
    excesso = _excesso(retornos, livre)
    if not excesso:
        return None
    desvio = math.sqrt(sum(min(e, 0.0) ** 2 for e in excesso) / len(excesso))
    if desvio <= DESVIO_NULO:
        return None
    return statistics.fmean(excesso) / desvio * math.sqrt(PREGOES_POR_ANO)


def volatilidade(retornos: Sequence[float]) -> float | None:
    if len(retornos) < 2:
        return None
    return statistics.stdev(retornos) * math.sqrt(PREGOES_POR_ANO)


def anualizar(retorno_total: float, n: int) -> float | None:
    """`(1 + total)^(252/n) − 1` para n retornos diários (None sem retorno ou com perda total)."""
    if n <= 0 or retorno_total <= -1:
        return None
    return float((1 + retorno_total) ** (PREGOES_POR_ANO / n) - 1)


def serie_drawdown(patrimonio: Sequence[Decimal]) -> list[float]:
    """O drawdown de cada pregão, `1 − P_t / máx(P_0..P_t)` (≥ 0; 0 no pico, e enquanto o pico não for positivo). É
    a série sobre a qual `drawdown` resume e que o dashboard desenha."""
    serie: list[float] = []
    pico: Decimal | None = None
    for p in patrimonio:
        if pico is None or p >= pico:
            pico = p
        serie.append(float(1 - p / pico) if p < pico and pico > 0 else 0.0)
    return serie


def drawdown(patrimonio: Sequence[Decimal], datas: Sequence[date]) -> Drawdown:
    """Drawdown máximo (com o pico e o vale) e a maior sequência de pregões abaixo do pico anterior, sobre
    `serie_drawdown`. Com pico <= 0 não há drawdown definido: `serie_drawdown` dá 0.0, o pregão conta como novo pico
    e o resultado é 0, sem pico/vale e sem duração."""
    maximo, pico_max, vale_max = 0.0, None, None
    duracao, maior_duracao = 0, 0
    data_pico = None
    for queda, d in zip(serie_drawdown(patrimonio), datas, strict=True):
        if queda == 0.0:
            data_pico, duracao = d, 0
            continue
        duracao += 1
        maior_duracao = max(maior_duracao, duracao)
        if queda > maximo:
            maximo, pico_max, vale_max = queda, data_pico, d
    return Drawdown(maximo, pico_max, vale_max, maior_duracao)


def serie_cdi(taxas: Sequence[Decimal | None]) -> list[float]:
    """O CDI acumulado em base 1 a cada pregão (o primeiro não rende, como `cdi_diario`): `Π(1 + c)` até t."""
    if not taxas:
        return []
    serie = [1.0]
    for c in cdi_diario(taxas):
        serie.append(serie[-1] * (1 + c))
    return serie


def normalizar_benchmark(valores: Sequence[Decimal | None]) -> list[float | None]:
    """Cada valor ÷ o primeiro valor conhecido (None antes dele e onde falta). Valor conhecido = não None e positivo
    (um índice ou cota ≤ 0 não é cotação: conta como ausente)."""
    conhecidos = [None if v is None or v <= 0 else v for v in valores]
    base = next((v for v in conhecidos if v is not None), None)
    return [None if v is None or base is None else float(v / base) for v in conhecidos]


def retorno_do_benchmark(valores: Sequence[Decimal | None]) -> float | None:
    """Último / primeiro valor conhecido − 1 (`normalizar_benchmark`; None com menos de dois valores)."""
    normalizados = [v for v in normalizar_benchmark(valores) if v is not None]
    if len(normalizados) < 2:
        return None
    return normalizados[-1] - 1


def metricas_trades(trades: Sequence[Trade]) -> MetricasTrades:
    """Hit rate sobre todos os fechados; payoff e as médias de ganho e de perda só com resultado ≠ 0 (um trade a
    zero não é ganho nem perda)."""
    fechados = trades_fechados(trades)
    ganhos = [t.pnl_liquido for t in fechados if t.pnl_liquido > 0]
    perdas = [t.pnl_liquido for t in fechados if t.pnl_liquido < 0]
    retornos = [t.retorno for t in fechados if t.retorno is not None]
    media_ganho = sum(ganhos, ZERO) / len(ganhos) if ganhos else None
    media_perda = sum(perdas, ZERO) / len(perdas) if perdas else None
    gatilhos = [t.alvo_antes_do_stop for t in fechados if t.alvo_antes_do_stop is not None]
    motivos: dict[str, int] = defaultdict(int)
    for t in fechados:
        motivos[t.motivo_saida or "sem_motivo"] += 1
    return MetricasTrades(
        fechados=len(fechados),
        abertos_no_fim=len(trades) - len(fechados),
        hit_rate=len(ganhos) / len(fechados) if fechados else None,
        payoff=float(media_ganho / abs(media_perda)) if media_ganho is not None and media_perda is not None else None,
        expectativa=sum((t.pnl_liquido for t in fechados), ZERO) / len(fechados) if fechados else None,
        expectativa_retorno=statistics.fmean(retornos) if retornos else None,
        media_ganho=media_ganho,
        media_perda=media_perda,
        alvo_antes_do_stop=sum(gatilhos) / len(gatilhos) if gatilhos else None,
        mfe_medio=_media([t.mfe for t in fechados]),
        mae_medio=_media([t.mae for t in fechados]),
        day_trades=sum(1 for t in fechados if t.day_trade),
        motivos_saida=dict(sorted(motivos.items())),
    )


def calcular_metricas(
    resultado: ResultadoRodada, trades: Sequence[Trade], *, split: NomeSplit, ordens_invalidas: int = 0
) -> Metricas:
    """O `metricas.json` da Rodada (ver o módulo): Métrica-alvo, carteira, benchmarks, trades, custos e IR, Ordens e
    contadores de saúde. `ordens_invalidas` = linhas do arquivo de Ordens recusadas na leitura (fora do contrato):
    contam como recebidas e recusadas."""
    dias = resultado.patrimonio
    valores = [d.patrimonio for d in dias]
    r = retornos_diarios(valores)
    c = cdi_diario([d.cdi for d in dias])
    n = len(r)
    total = float(resultado.retorno)
    dd = drawdown(valores, [d.data for d in dias])
    cdi_acumulado = math.prod(1 + x for x in c) - 1  # = serie_cdi(...)[-1] - 1, sem recalcular o CDI diário
    ibov = retorno_do_benchmark([d.ibov for d in dias])
    bova11 = retorno_do_benchmark([d.bova11 for d in dias])
    final_liquido = resultado.patrimonio_final - resultado.conta.ir_a_pagar
    recebidas = resultado.ordens_recebidas + ordens_invalidas
    recusadas = len(resultado.recusadas) + ordens_invalidas
    nao_executadas = len(resultado.nao_executadas)
    financeiro = sum((x.financeiro for x in resultado.execucoes), ZERO)
    patrimonio_medio = sum(valores, ZERO) / len(valores)
    giro = float(financeiro / 2 / patrimonio_medio) if patrimonio_medio > 0 else None
    return Metricas(
        split=split,
        inicio=resultado.inicio,
        fim=resultado.fim,
        pregoes=len(dias),
        metrica_alvo=MetricaAlvo(
            valor=sharpe(r, c), drawdown_maximo=dd.maximo, violacao_drawdown=dd.maximo > LIMITE_DRAWDOWN
        ),
        carteira=Carteira(
            capital_inicial=resultado.capital_inicial,
            patrimonio_final=resultado.patrimonio_final,
            retorno_total=total,
            retorno_anualizado=anualizar(total, n),
            sortino=sortino(r, c),
            volatilidade=volatilidade(r),
            drawdown_pico=dd.pico,
            drawdown_vale=dd.vale,
            drawdown_duracao_pregoes=dd.duracao_pregoes,
            exposicao_media=exposicao_media(dias, resultado.posicoes),
            turnover=giro,
            turnover_anual=None if giro is None or n == 0 else giro * PREGOES_POR_ANO / n,
        ),
        benchmarks=Benchmarks(
            cdi_acumulado=cdi_acumulado,
            vs_cdi=total - cdi_acumulado,
            ibov=ibov,
            vs_ibov=None if ibov is None else total - ibov,
            bova11=bova11,
            vs_bova11=None if bova11 is None else total - bova11,
        ),
        trades=metricas_trades(trades),
        custos_ir=CustosIR(
            custos=sum((x.custo for x in resultado.execucoes), ZERO),
            ir_pago=sum((p.pago for p in resultado.pagamentos_ir), ZERO),
            ir_retido_jcp=sum((cr.ir_retido for cr in resultado.creditos), ZERO),
            ir_a_pagar_no_fim=resultado.conta.ir_a_pagar,
            patrimonio_final_liquido_ir=final_liquido,
            retorno_total_liquido_ir=float(final_liquido / resultado.capital_inicial - 1),
        ),
        ordens=ContagemOrdens(
            recebidas=recebidas,
            recusadas=recusadas,
            invalidas_na_leitura=ordens_invalidas,
            nao_executadas=nao_executadas,
            taxa_recusadas=recusadas / recebidas if recebidas else None,
            taxa_nao_executadas=nao_executadas / recebidas if recebidas else None,
            execucoes=len(resultado.execucoes),
        ),
        saude=Saude(
            opcoes_marcadas_por_modelo=resultado.marcacoes_por_modelo, leituras_painel=resultado.acessos_painel
        ),
    )


@dataclass(frozen=True)
class SerieExposicao:
    """Exposição bruta diária (Σ |valor das posições| / patrimônio; 0 sem posição ou com patrimônio ≤ 0) por classe de
    posição (em ordem de classe) e no total, alinhada aos pregões."""

    por_classe: dict[str, list[float]]
    total: list[float]


def serie_exposicao(
    dias: Sequence[date], patrimonio: Sequence[Decimal], posicoes: Iterable[tuple[date, str, Decimal]]
) -> SerieExposicao:
    """A `SerieExposicao` dos pregões `dias` (com o `patrimonio` de cada um) a partir das posições `(data, classe,
    valor)`."""
    bruto: dict[tuple[date, str], Decimal] = defaultdict(lambda: ZERO)
    total: dict[date, Decimal] = defaultdict(lambda: ZERO)
    for dia, classe, valor in posicoes:
        bruto[(dia, classe)] += abs(valor)
        total[dia] += abs(valor)

    def razao(x: Decimal, p: Decimal) -> float:
        return float(x / p) if p > 0 else 0.0

    pares = list(zip(dias, patrimonio, strict=True))
    return SerieExposicao(
        por_classe={
            classe: [razao(bruto[(d, classe)], p) for d, p in pares] for classe in sorted({c for _, c in bruto})
        },
        total=[razao(total[d], p) for d, p in pares],
    )


def exposicao_media(dias: Sequence[PatrimonioDia], posicoes: Sequence[PosicaoDia]) -> float | None:
    """Média diária de `serie_exposicao(...).total` (0 nos pregões sem posição)."""
    if not dias:
        return None
    serie = serie_exposicao(
        [d.data for d in dias], [d.patrimonio for d in dias], ((p.data, p.classe, p.valor) for p in posicoes)
    )
    return statistics.fmean(serie.total)


def _excesso(retornos: Sequence[float], livre: Sequence[float]) -> list[float]:
    if len(retornos) != len(livre):
        raise ValueError(f"{len(retornos)} retornos e {len(livre)} taxas livres de risco")
    return [r - c for r, c in zip(retornos, livre, strict=True)]


def _media(valores: Sequence[float | None]) -> float | None:
    conhecidos = [v for v in valores if v is not None]
    return statistics.fmean(conhecidos) if conhecidos else None
