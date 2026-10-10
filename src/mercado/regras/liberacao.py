"""Cálculo de `liberado_em`: o primeiro pregão em cujo fechamento um dado pode ser usado.

Única implementação da tabela "Cálculo de liberado_em" da techspec (Integridade da Avaliação). O
fechamento é às 17h00 (`FECHAMENTO`). A regra geral (`liberado_em`) é:

- hora conhecida até o fechamento, num pregão -> o próprio pregão;
- sem hora, hora depois do fechamento ou data que não é pregão -> o primeiro pregão **após** a data
  de publicação (regra geral de datas sem hora do PRD: evita usar algo divulgado depois do fechamento).

Cada linha da tabela, com a hora que a fonte passa para `liberado_em`:

- Preços, opções, índices: publicado no pregão, hora `FECHAMENTO` -> o próprio pregão
  (`expr_liberado_no_pregao`).
- Demonstrações, IPE, avisos: DT_RECEB / Data_Entrega, sem hora (`None`) -> próximo pregão.
- Proventos: data_aprovacao, sem hora -> próximo pregão (`liberado_provento`); alerta se liberado
  depois da data-com (`provento_liberado_depois_da_data_com`).
- Focus: `publicacao_focus(data_coleta)` (1º pregão da semana seguinte), `HORA_FOCUS` -> esse pregão.
- IPCA, PIB, PNAD (>= 2017): data do calendário IBGE, `HORA_IBGE` -> o pregão da divulgação.
- IPCA, PIB, PNAD (< 2017): defasagem fixa do RF-18a, sem hora -> próximo pregão
  (`qualidade='aproximado'`).
- Meta Selic (SGS 432): início de vigência -> essa data; vigência futura é descartada na carga
  (`liberado_meta_selic`, sem calendário).
- CDI, Selic diária, PTAX, Tesouro, ANBIMA: data_ref / Data Base, `FIM_DO_DIA` -> próximo pregão.

Datas antes do primeiro pregão conhecido, ou num ano sem feriados cadastrados, levantam
`CalendarioIndisponivel` (nunca se inventa um pregão).
"""

from __future__ import annotations

from datetime import date, time, timedelta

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


def liberado_provento(data_aprovacao: date, cal: Calendario) -> date:
    """Proventos: o próximo pregão após a aprovação (data sem hora).

    Aprovação antes do primeiro pregão conhecido vira esse primeiro pregão: o verdadeiro `liberado_em`
    (o pregão seguinte à aprovação) é no máximo ele, então a troca só atrasa a liberação (conservador) e
    nenhuma consulta da base cai antes dele.
    """
    primeiro = cal.primeiro_pregao_conhecido
    if primeiro is not None and data_aprovacao < primeiro:
        return primeiro
    return liberado_em(data_aprovacao, None, cal)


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
