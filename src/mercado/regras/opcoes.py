"""Regras das opções sobre ações/ETFs da B3: tipo, estilo e dias úteis até o vencimento.

- Opção sobre ação/ETF: TPMERC 070/080 com CODBDI 78 (compra) ou 82 (venda). Opções de índice
  (CODBDI 74/75) ficam fora (PRD: opções sobre índice fora de escopo).
- Tipo pelo mercado do COTAHIST (TPMERC): 070 = call, 080 = put.
- Estilo pelo NOMRES: o primeiro token é a raiz da série, e a raiz com sufixo "E" é europeia. A raiz
  não tem tamanho fixo (PETR/PETRE, mas BRAVA/BRAVAE em 2024) e pode terminar em E (VALE/VALEE),
  então o token é europeu quando termina em "E" **e** difere das 4 letras do ticker. Conferido contra
  o `OptnStyle` do InstrumentsConsolidated da B3 em 2026-10-08: 15.207 de 15.207 séries.
- Dias úteis até o vencimento: pregões depois de D até o vencimento (DATVEN), pelo calendário.
- Tempo em anos na base 252 (`anos_uteis`) e taxa livre de risco = CDI do dia anualizado, contínua na
  mesma base (`taxa_do_cdi`): descontar `du` dias úteis por `exp(-r * du/252)` é compor o CDI diário.
- Proventos em dinheiro que entram na precificação de uma série em D: data-ex depois de D e até o
  vencimento (`dividendo_ate_vencimento`); com data-ex em D o fechamento do objeto já é "ex".
- Moneyness = strike / spot (`moneyness`; vetorizado em `expr_moneyness`): abaixo de 1 a call está dentro do dinheiro.

Vencimento e exercício por época (`regra_vencimento`, pela data do vencimento; docs/custos-e-tributacao.md):
- Vencimentos até abr/2021: 3ª segunda-feira do mês; exercício manual, modelado como "exerce se estiver
  ≥ R$ 0,01 dentro do dinheiro" ([?]; o motor marca o exercício como modelado).
- Desde mai/2021: 3ª sexta-feira; exercício automático se ≥ R$ 0,01 dentro do dinheiro pelo fechamento do
  objeto no vencimento ([V]).
- Data real de cada série: o DATVEN do COTAHIST (fonte de verdade). `vencimento_padrao` reproduz a regra
  para quem precisa do vencimento de um mês sem ter a série (ex.: escolher "o vencimento seguinte"; e
  `eh_vencimento_mensal` separa as séries do vencimento mensal das semanais):
  3ª segunda sem pregão → pregão seguinte; 3ª sexta sem pregão → pregão anterior; carnaval na 3ª segunda
  foi decidido caso a caso pela B3 (`_VENCIMENTOS_EXCEPCIONAIS`). Conferido em 2026-10-11 contra o DATVEN do
  vencimento principal (o de mais séries) de cada mês de jan/2010 a dez/2027 na base: 216 meses, nenhuma
  divergência.
- Sem calendário (`eh_vencimento_mensal_aproximado`, para quem só tem o DATVEN de séries já negociadas, como o
  Snapshot, que não tem feriados cadastrados para todas as datas passadas): mensal = a até
  `TOLERANCIA_VENCIMENTO_MENSAL` do vencimento nominal do mês (o ajuste de feriado é de 1–2 pregões), ou a data da
  exceção da B3 nos meses de `_VENCIMENTOS_EXCEPCIONAIS`. As semanais (desde 2024, sextas) ficam a pelo menos 7 dias
  do nominal. Conferido em 2026-10-12 contra todos os 340 vencimentos de opções da base (226 meses, 2010–2028):
  exatamente um mensal por mês, sempre o vencimento principal; desvio do nominal entre −1 e +1 dia fora das exceções;
  nenhuma semanal a menos de 7 dias. Com o calendário da época, `eh_vencimento_mensal` é a regra exata.
- Vencimento trimestral (`eh_vencimento_trimestral`): o mensal de março, junho, setembro ou dezembro
  (`MESES_VENCIMENTO_TRIMESTRAL`).
- Exercício antecipado por dividendo (`exercicio_antecipado_por_dividendo`): a call americana dentro do dinheiro
  (≥ R$ 0,01) é exercida na data-com quando o provento em dinheiro por ação supera o valor extrínseco dela (preço −
  intrínseco): o titular troca o tempo que ainda resta na opção pelo provento (PRD RF-15).
- Último pregão de negociação (`ultimo_pregao_negociacao`): o próprio vencimento até mar/2013 e desde
  mai/2021; de abr/2013 a abr/2021, o pregão anterior ao vencimento. Inferido do COTAHIST ([?]): nenhum
  negócio de opção sobre ação com data = DATVEN de abr/2013 a abr/2021, ~70 séries por vencimento antes
  e milhares depois; o último pregão com negócio bate com a regra nos 335 vencimentos com mais de 500
  linhas na base (2026-10-11).
"""

from __future__ import annotations

import math
from dataclasses import dataclass
from datetime import date, timedelta
from decimal import Decimal
from typing import Literal

import polars as pl

from mercado.regras.calendario import Calendario

TipoOpcao = Literal["call", "put"]
Estilo = Literal["americana", "europeia"]

TIPO_POR_TPMERC: dict[str, TipoOpcao] = {"070": "call", "080": "put"}
CODBDI_OPCOES = frozenset({"78", "82"})  # opções de compra/venda sobre ações e ETFs


def expr_eh_opcao_de_acao(tpmerc: pl.Expr, codbdi: pl.Expr) -> pl.Expr:
    """Registro de opção sobre ação/ETF (mercado de opções e CODBDI 78/82)."""
    return tpmerc.is_in(list(TIPO_POR_TPMERC)) & codbdi.is_in(list(CODBDI_OPCOES))


def expr_tipo(tpmerc: pl.Expr) -> pl.Expr:
    """Valores de `TipoOpcao` pelo TPMERC (nulo para outros mercados)."""
    return tpmerc.replace_strict(TIPO_POR_TPMERC, default=None, return_dtype=pl.String)


def expr_estilo(nomres: pl.Expr, ticker: pl.Expr) -> pl.Expr:
    """Valores de `Estilo` pelo NOMRES (nulo se o NOMRES estiver vazio)."""
    raiz = nomres.str.strip_chars().str.split(" ").list.first()
    europeia = raiz.str.ends_with("E") & (raiz != ticker.str.slice(0, 4))
    return (
        pl.when(raiz.is_null() | (raiz == ""))
        .then(pl.lit(None, pl.String))
        .when(europeia)
        .then(pl.lit("europeia"))
        .otherwise(pl.lit("americana"))
    )


def dias_uteis_ate_vencimento(d: date, vencimento: date, cal: Calendario) -> int:
    """Pregões depois de `d` até `vencimento` (0 no próprio vencimento); recusa opção já vencida."""
    if vencimento < d:
        raise ValueError(f"opção vencida em {vencimento}, antes de {d}")
    return cal.dias_uteis(d, vencimento)


DIAS_UTEIS_ANO = 252


def anos_uteis(du: int) -> float:
    """Tempo em anos na base 252 (`du` dias úteis até o vencimento)."""
    if du < 0:
        raise ValueError(f"dias úteis negativos: {du}")
    return du / DIAS_UTEIS_ANO


def taxa_do_cdi(cdi_ao_dia: Decimal) -> float:
    """CDI do dia (SGS 12, % ao dia) como taxa contínua ao ano na base 252: `252 * ln(1 + cdi/100)`."""
    fator = 1 + float(cdi_ao_dia) / 100
    if fator <= 0:
        raise ValueError(f"CDI inválido: {cdi_ao_dia}% ao dia")
    return DIAS_UTEIS_ANO * math.log(fator)


def dividendo_ate_vencimento(d: date, data_ex: date, vencimento: date) -> bool:
    """O provento com essa data-ex entra na precificação em D de uma série com esse vencimento."""
    return d < data_ex <= vencimento


def _conferir_spot(spot: Decimal) -> None:
    if spot <= 0:
        raise ValueError(f"spot precisa ser positivo, veio {spot}")


def moneyness(strike: Decimal, spot: Decimal) -> float:
    """Strike / spot (fechamento bruto do objeto)."""
    _conferir_spot(spot)
    return float(strike / spot)


def expr_moneyness(strike: pl.Expr, spot: Decimal) -> pl.Expr:
    """`moneyness` vetorizado: a coluna `strike` (Float64) / `spot`, conferido positivo uma vez."""
    _conferir_spot(spot)
    return strike.cast(pl.Float64) / float(spot)


# --- Vencimento e exercício por época -------------------------------------------------------------------

EpocaVencimento = Literal["segunda", "sexta"]

INICIO_VENCIMENTO_SEXTA = date(2021, 5, 1)
"""Primeiro mês com vencimento na 3ª sexta e exercício automático (o de abr/2021 ainda foi na 3ª segunda)."""
INICIO_SEM_NEGOCIO_NO_VENCIMENTO = date(2013, 4, 1)
"""De abr/2013 até a mudança de mai/2021 as séries deixaram de negociar no dia do vencimento."""
LIMIAR_EXERCICIO = Decimal("0.01")
"""Opção exercida no vencimento se estiver pelo menos R$ 0,01 dentro do dinheiro; abaixo disso vira pó."""

_DIA_DA_SEMANA: dict[EpocaVencimento, int] = {"segunda": 0, "sexta": 4}
_VENCIMENTOS_EXCEPCIONAIS: dict[tuple[int, int], date] = {
    # Carnaval na 3ª segunda: a B3 antecipou (2010, 2012, 2015) ou adiou (2021) uma semana. DATVEN real.
    (2010, 2): date(2010, 2, 8),
    (2012, 2): date(2012, 2, 13),
    (2015, 2): date(2015, 2, 9),
    (2021, 2): date(2021, 2, 22),
}


@dataclass(frozen=True)
class RegraVencimento:
    """Regra de vencimento e exercício que vale para um vencimento."""

    epoca: EpocaVencimento
    exercicio_automatico: bool  # False = manual na época, modelado como "exerce se ITM ≥ R$ 0,01"
    negocia_no_vencimento: bool  # a série ainda tem pregão de negociação no próprio vencimento


@dataclass(frozen=True)
class DecisaoExercicio:
    """Resultado de uma série no vencimento: exercida ou pó."""

    exerce: bool
    intrinseco: Decimal  # por ação, nunca negativo
    automatico: bool  # False = exercício manual da época, modelado


def _epoca(mes: date) -> EpocaVencimento:
    """Época do mês que contém `mes` (qualquer dia do mês serve)."""
    return "sexta" if mes.replace(day=1) >= INICIO_VENCIMENTO_SEXTA else "segunda"


def regra_vencimento(vencimento: date) -> RegraVencimento:
    """A regra da época do mês de `vencimento`.

    A época vem do mês-calendário da data passada, não do mês de referência da série: um vencimento de
    abr/2021 que caísse em maio por feriado seria classificado como "sexta". Na prática não acontece (os
    ajustes de feriado ficam no mesmo mês; ver `vencimento_padrao`), mas quem chama passa a data real.
    """
    mes = vencimento.replace(day=1)
    epoca = _epoca(mes)
    return RegraVencimento(
        epoca=epoca,
        exercicio_automatico=epoca == "sexta",
        negocia_no_vencimento=not (INICIO_SEM_NEGOCIO_NO_VENCIMENTO <= mes < INICIO_VENCIMENTO_SEXTA),
    )


def vencimento_nominal(ano: int, mes: int) -> date:
    """3ª segunda (até abr/2021) ou 3ª sexta (desde mai/2021) do mês, sem olhar feriados."""
    primeiro = date(ano, mes, 1)
    deslocamento = (_DIA_DA_SEMANA[_epoca(primeiro)] - primeiro.weekday()) % 7
    return primeiro + timedelta(days=deslocamento + 14)


def vencimento_padrao(ano: int, mes: int, cal: Calendario) -> date:
    """Vencimento das opções sobre ações do mês, com o ajuste de feriado da época (o DATVEN da série prevalece)."""
    nominal = vencimento_nominal(ano, mes)
    if cal.eh_pregao(nominal):
        return nominal
    excecao = _VENCIMENTOS_EXCEPCIONAIS.get((ano, mes))  # só refina a falta de pregão; nunca contraria `cal`
    if excecao is not None and cal.eh_pregao(excecao):
        return excecao
    if _epoca(nominal) == "segunda":
        return cal.proximo_pregao(nominal)
    return cal.pregao_anterior(nominal)


def eh_vencimento_mensal(vencimento: date, cal: Calendario) -> bool:
    """Se `vencimento` é o vencimento mensal (padrão) do mês dele, com o ajuste de feriado e as exceções da B3
    (`vencimento_padrao`); False para as séries semanais e qualquer outra data."""
    return vencimento == vencimento_padrao(vencimento.year, vencimento.month, cal)


TOLERANCIA_VENCIMENTO_MENSAL = timedelta(days=3)
"""Distância máxima entre o vencimento mensal e o nominal do mês (ver o módulo; na base o desvio é de no máximo 1 dia
e as semanais ficam a 7)."""
MESES_VENCIMENTO_TRIMESTRAL = frozenset({3, 6, 9, 12})


def eh_vencimento_mensal_aproximado(vencimento: date) -> bool:
    """Se `vencimento` é o mensal do mês dele sem consultar o calendário (ver o módulo): a data da exceção da B3 nos
    meses de `_VENCIMENTOS_EXCEPCIONAIS`; senão, a até `TOLERANCIA_VENCIMENTO_MENSAL` de `vencimento_nominal`.

    Só para DATVENs reais de séries: uma data sem pregão perto do nominal (ex.: 2014-04-21, Tiradentes) também dá True,
    ao contrário de `eh_vencimento_mensal`, mas nenhuma série vence nela."""
    excecao = _VENCIMENTOS_EXCEPCIONAIS.get((vencimento.year, vencimento.month))
    if excecao is not None:
        return vencimento == excecao
    return abs(vencimento - vencimento_nominal(vencimento.year, vencimento.month)) <= TOLERANCIA_VENCIMENTO_MENSAL


def eh_vencimento_trimestral(vencimento: date) -> bool:
    """Se `vencimento` é o mensal (`eh_vencimento_mensal_aproximado`) de um mês de `MESES_VENCIMENTO_TRIMESTRAL`."""
    return vencimento.month in MESES_VENCIMENTO_TRIMESTRAL and eh_vencimento_mensal_aproximado(vencimento)


def ultimo_pregao_negociacao(vencimento: date, cal: Calendario) -> date:
    """Último pregão em que uma série com esse vencimento negocia (o vencimento ou o pregão anterior)."""
    if regra_vencimento(vencimento).negocia_no_vencimento:
        return vencimento
    return cal.pregao_anterior(vencimento)


def valor_intrinseco(tipo: TipoOpcao, strike: Decimal, objeto: Decimal) -> Decimal:
    """Quanto a opção está dentro do dinheiro, por ação (zero fora ou no dinheiro)."""
    if tipo == "call":
        diferenca = objeto - strike
    elif tipo == "put":
        diferenca = strike - objeto
    else:
        raise ValueError(f"tipo de opção desconhecido: {tipo!r}")
    return max(diferenca, Decimal(0))


def exercicio_no_vencimento(
    tipo: TipoOpcao, strike: Decimal, fechamento_objeto: Decimal, vencimento: date
) -> DecisaoExercicio:
    """Exercício ou pó no vencimento pelo fechamento do objeto, pela regra da época do vencimento."""
    intrinseco = valor_intrinseco(tipo, strike, fechamento_objeto)
    return DecisaoExercicio(
        exerce=intrinseco >= LIMIAR_EXERCICIO,
        intrinseco=intrinseco,
        automatico=regra_vencimento(vencimento).exercicio_automatico,
    )


def exercicio_antecipado_por_dividendo(
    provento_por_acao: Decimal, preco_opcao: Decimal, strike: Decimal, fechamento_objeto: Decimal
) -> bool:
    """Se uma call americana vendida é exercida na data-com: dentro do dinheiro (≥ R$ 0,01) e o provento em dinheiro
    por ação maior que o valor extrínseco (preço da call − intrínseco, nunca negativo)."""
    intrinseco = valor_intrinseco("call", strike, fechamento_objeto)
    extrinseco = max(preco_opcao - intrinseco, Decimal(0))
    return intrinseco >= LIMIAR_EXERCICIO and provento_por_acao > extrinseco
