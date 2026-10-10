"""Cálculo de `liberado_em`: o primeiro pregão em cujo fechamento um dado pode ser usado.

Única implementação da tabela "Cálculo de liberado_em" da techspec (Integridade da Avaliação). O
fechamento é às 17h00 (`FECHAMENTO`). A regra geral (`liberado_em`) é:

- hora conhecida até o fechamento, num pregão -> o próprio pregão;
- sem hora, hora depois do fechamento ou data que não é pregão -> o primeiro pregão **após** a data
  de publicação (regra geral de datas sem hora do PRD: evita usar algo divulgado depois do fechamento).

Cada linha da tabela, com a hora que a fonte passa para `liberado_em`:

- Preços, opções, índices: publicado no pregão, hora `FECHAMENTO` -> o próprio pregão
  (`expr_liberado_no_pregao`).
- Demonstrações, FCA, IPE, avisos: DT_RECEB / Data_Entrega, sem hora -> próximo pregão
  (`liberado_entrega_cvm`; `liberacoes_por_data` aplica a regra a uma coluna).
- Proventos: data_aprovacao, sem hora -> próximo pregão (`liberado_provento`); alerta se liberado
  depois da data-com (`provento_liberado_depois_da_data_com`).
- Focus: `publicacao_focus(data_coleta)` (1º pregão da semana seguinte), `HORA_FOCUS` -> esse pregão.
- IPCA, PIB, PNAD (>= 2017): data do calendário IBGE, `HORA_IBGE` -> o pregão da divulgação
  (`liberado_ibge(..., aproximada=False)`).
- IPCA, PIB, PNAD (< 2017, ou período ausente do calendário): defasagem fixa do RF-18a
  (`divulgacao_aproximada_ibge`), sem hora -> próximo pregão (`liberado_ibge(..., aproximada=True)`,
  `qualidade='aproximado'`).
- Meta Selic (SGS 432): início de vigência -> essa data; vigência futura é descartada na carga
  (`liberado_meta_selic`, sem calendário).
- CDI, Selic diária, PTAX, Tesouro, ANBIMA: data_ref / Data Base, `FIM_DO_DIA` -> próximo pregão.

Datas antes do primeiro pregão conhecido, ou num ano sem feriados cadastrados, levantam
`CalendarioIndisponivel` (nunca se inventa um pregão).
"""

from __future__ import annotations

import calendar
from collections.abc import Callable
from datetime import date, time, timedelta
from enum import StrEnum

import polars as pl

from mercado.regras.calendario import Calendario

FECHAMENTO = time(17, 0)
HORA_FOCUS = time(8, 30)
HORA_IBGE = time(9, 0)
FIM_DO_DIA = time.max  # séries com valor do dia fechado só depois do pregão (CDI, PTAX, Tesouro, ANBIMA)


def liberado_em(publicado_em: date, hora: time | None, cal: Calendario) -> date:
    """Primeiro pregão em que o dado pode ser usado no fechamento (ver a tabela do módulo)."""
    if hora is not None and hora <= FECHAMENTO and cal.eh_pregao(publicado_em):
        return publicado_em
    return cal.proximo_pregao(publicado_em)


def expr_liberado_no_pregao(data_pregao: pl.Expr) -> pl.Expr:
    """Preços, opções e índices: liberados no próprio pregão (o fechamento é a decisão de D).

    É a identidade por definição: igual a `liberado_em(data_pregao, FECHAMENTO, cal)`, porque a data
    vem do arquivo do próprio pregão, e dispensa o calendário nas tabelas grandes. Existe para que a
    regra tenha um único dono em `mercado.regras`: toda fonte publicada no próprio pregão (COTAHIST e,
    depois, índices) chama esta função em vez de repetir `pl.col("data").alias("liberado_em")`.
    """
    return data_pregao


def _depois_da_data_sem_hora(publicado_em: date, cal: Calendario) -> date:
    """O próximo pregão após uma data sem hora; antes do primeiro pregão conhecido, esse primeiro pregão.

    O verdadeiro `liberado_em` (o pregão seguinte à data) é no máximo o primeiro pregão conhecido, então a
    troca só atrasa a liberação (conservador) e nenhuma consulta da base cai antes dele.
    """
    primeiro = cal.primeiro_pregao_conhecido
    if primeiro is not None and publicado_em < primeiro:
        return primeiro
    return liberado_em(publicado_em, None, cal)


def liberado_provento(data_aprovacao: date, cal: Calendario) -> date:
    """Proventos: o próximo pregão após a aprovação (data sem hora; ver `_depois_da_data_sem_hora`)."""
    return _depois_da_data_sem_hora(data_aprovacao, cal)


def liberado_entrega_cvm(data_entrega: date, cal: Calendario) -> date:
    """Demonstrações (DT_RECEB), FCA e Eventos do IPE (Data_Entrega): o próximo pregão após a entrega na CVM
    (data sem hora; ver `_depois_da_data_sem_hora`)."""
    return _depois_da_data_sem_hora(data_entrega, cal)


def liberacoes_por_data(datas: pl.Series, regra: Callable[[date], date]) -> pl.Series:
    """`regra` aplicada a cada data de `datas` (Date), calculada uma vez por data distinta (tabelas grandes,
    como `demonstracoes`, repetem a mesma data de entrega em milhares de linhas). Nulo continua nulo."""
    unicas = [d for d in datas.unique().to_list() if d is not None]
    mapa = {d: regra(d) for d in unicas}
    return datas.replace_strict(mapa, default=None, return_dtype=pl.Date()).alias(datas.name)


def provento_liberado_depois_da_data_com(liberado: date, *, data_com: date) -> bool:
    """Alerta da tabela: o provento só ficou público depois da data-com (o backtest não pode antecipá-lo)."""
    return liberado > data_com


def publicacao_focus(data_coleta: date, cal: Calendario) -> date:
    """Focus: publicado no primeiro pregão da semana seguinte à da coleta (segunda, ou depois se feriado)."""
    domingo = data_coleta + timedelta(days=6 - data_coleta.weekday())
    return cal.proximo_pregao(domingo)


def liberado_meta_selic(inicio_vigencia: date, *, hoje: date) -> date | None:
    """Meta Selic: liberada na data de início de vigência; None (descartar na carga) se a data é futura.

    A série SGS 432 é diária (inclui dias sem pregão) e já traz a meta vigente em cada data, então a
    data vale como está; uma vigência depois de `hoje` ainda não aconteceu.
    """
    if inicio_vigencia > hoje:
        return None
    return inicio_vigencia


def fim_do_mes(ano: int, mes: int) -> date:
    """O último dia do mês (fim dos períodos de referência do IBGE)."""
    return date(ano, mes, calendar.monthrange(ano, mes)[1])


class ProdutoIbge(StrEnum):
    """Divulgações do IBGE com regra de liberação própria (a defasagem fixa difere por produto)."""

    IPCA = "ipca"
    PIB = "pib"  # Contas Nacionais Trimestrais
    PNAD_MENSAL = "pnad_mensal"  # PNAD Contínua, trimestre móvel (divulgação mensal)
    PNAD_TRIMESTRAL = "pnad_trimestral"  # PNAD Contínua, trimestre civil


# RF-18a: defasagem fixa conservadora quando não há data oficial (antes de 2017 o IBGE não publica o
# calendário). Conferidas contra o calendário de 2017 a 2027 (docs/fontes-de-dados.md): IPCA saiu de 5 a 12
# dias corridos após o mês (o 15º pregão do mês seguinte é sempre depois); PIB de 59 a 66 dias; PNAD mensal
# de 24 a 62 (o pico é da pandemia; antes de 2017, ~30); PNAD trimestral de 43 a 69, por isso 70 e não os
# 45 dias do exemplo do RF-18a (que valem para o trimestre móvel).
PREGAO_DIVULGACAO_IPCA = 15
DEFASAGEM_IBGE = {
    ProdutoIbge.PIB: timedelta(days=70),
    ProdutoIbge.PNAD_MENSAL: timedelta(days=45),
    ProdutoIbge.PNAD_TRIMESTRAL: timedelta(days=70),
}


def divulgacao_aproximada_ibge(produto: ProdutoIbge, fim_periodo: date, cal: Calendario) -> date:
    """Data de divulgação aproximada (RF-18a) do período que termina em `fim_periodo` (último dia do mês).

    IPCA: o 15º pregão do mês seguinte; PIB e PNAD: `DEFASAGEM_IBGE` dias corridos depois do período.
    """
    if fim_periodo != fim_do_mes(fim_periodo.year, fim_periodo.month):
        raise ValueError(f"{fim_periodo} não é o último dia do mês (fim de período do IBGE)")
    if produto is ProdutoIbge.IPCA:
        pregao = fim_periodo
        for _ in range(PREGAO_DIVULGACAO_IPCA):
            pregao = cal.proximo_pregao(pregao)
        return pregao
    return fim_periodo + DEFASAGEM_IBGE[produto]


def liberado_ibge(divulgacao: date, *, aproximada: bool, cal: Calendario) -> date:
    """IBGE: com data do calendário oficial (9h), o pregão da divulgação; com data aproximada (sem hora), o
    pregão seguinte."""
    return liberado_em(divulgacao, None if aproximada else HORA_IBGE, cal)
