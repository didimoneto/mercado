"""Fatores de ajuste de proventos: única fonte das regras do preço ajustado (techspec, "Integridade da Avaliação").

O preço ajustado em D multiplica cada preço bruto pelo produto dos fatores das data-ex posteriores a ele
(só eventos com data-ex e liberação até D; quem os seleciona é `mercado/derivados/precos_ajustados.sql`,
usado por `BaseEm`). Cada data-ex de um ativo tem um **fator de preço** (`fator_data_ex`), produto de:

- dinheiro (dividendo, JCP, rendimento): `1 − valor / fechamento_data_com`, com a soma dos valores brutos
  por ação com essa data-ex e o fechamento bruto do último pregão com direito (data-com). Fora de (0, 1)
  não há fator (valor negativo, sem fechamento, ou valor maior ou igual ao preço: dado incoerente, que
  fica para o relatório de qualidade);
- desdobramento, grupamento e bonificação: `1 / razão`, sendo a **razão do evento** o número de ações
  depois por ação antes (desdobramento 1:2 -> razão 2 -> preços anteriores × 0,5; grupamento 10:1 ->
  razão 0,1 -> preços anteriores × 10); vários eventos na mesma data multiplicam as razões.

Subscrição fica na tabela `proventos`, mas não ajusta (o direito é negociado à parte). A data-ex é o
primeiro pregão depois da data-com (`data_ex`). O campo `factor` da B3 (`GetListedSupplementCompany`)
não tem a mesma unidade em todo evento; `razao_do_fator_b3` converte.

O fator que o preço ajustado usa é a expressão SQL `sql_fator_data_ex`, que o SQL do preço ajustado
recebe pronta, com as listas de tipos (`TIPOS_EM_DINHEIRO`, `TIPOS_DE_RAZAO`) passadas como parâmetros
por `BaseEm`: o SQL não repete nenhuma fórmula nem lista de tipos. A versão escalar (`fator_data_ex`,
`fator_dinheiro`, `fator_razao`, em `Decimal`) é o oráculo dos testes da expressão SQL.
"""

from __future__ import annotations

from datetime import date
from decimal import Decimal

from mercado.regras.calendario import Calendario

TIPOS_EM_DINHEIRO = ("dividendo", "jcp", "rendimento")
TIPOS_DE_RAZAO = ("desdobramento", "grupamento", "bonificacao")
TIPOS_SEM_AJUSTE = ("subscricao",)
TIPOS = (*TIPOS_EM_DINHEIRO, *TIPOS_DE_RAZAO, *TIPOS_SEM_AJUSTE)

_CEM = Decimal(100)
_UM = Decimal(1)


def razao_do_fator_b3(tipo: str, fator_b3: Decimal) -> Decimal:
    """Razão do evento (ações depois ÷ ações antes; na subscrição, ações subscritas por ação) a partir do
    campo `factor` da B3.

    Conferido em eventos conhecidos (docs/fontes-de-dados.md): desdobramento e bonificação vêm como o
    percentual de ações novas (MGLU 10/2020 desdobramento 1:4 = 300; PETR 2008 1:2 = 100; CIEL 2017
    bonificação de 20% = 20); grupamento vem como a própria razão (MGLU 05/2024 10:1 = 0,1); subscrição
    como o percentual subscrito (20 = 0,2 ação nova por ação).
    """
    if fator_b3 <= 0:
        raise ValueError(f"{tipo}: fator da B3 precisa ser positivo, veio {fator_b3}")
    if tipo in ("desdobramento", "bonificacao"):
        return _UM + fator_b3 / _CEM
    if tipo == "grupamento":
        return fator_b3
    if tipo == "subscricao":
        return fator_b3 / _CEM
    raise ValueError(f"tipo de evento sem razão: {tipo!r}")


def fator_dinheiro(valor: Decimal, fechamento_data_com: Decimal | None) -> Decimal | None:
    """`1 − valor/fechamento_data_com`; None se não houver fator coerente em (0, 1]."""
    if fechamento_data_com is None or fechamento_data_com <= 0 or valor < 0 or valor >= fechamento_data_com:
        return None
    return _UM - valor / fechamento_data_com


def fator_razao(razao: Decimal) -> Decimal | None:
    """`1/razão` (fator dos preços anteriores à data-ex); None se a razão não for positiva."""
    if razao <= 0:
        return None
    return _UM / razao


def fator_data_ex(
    valor_dinheiro: Decimal | None, razao: Decimal | None, fechamento_data_com: Decimal | None
) -> Decimal | None:
    """Fator de preço de uma data-ex de um ativo: o do dinheiro (soma dos proventos em dinheiro com essa
    data-ex) vezes o dos eventos (produto das razões). None se nenhum dos dois existe (a série não muda)."""
    d = None if valor_dinheiro is None else fator_dinheiro(valor_dinheiro, fechamento_data_com)
    r = None if razao is None else fator_razao(razao)
    return None if d is None and r is None else (d or _UM) * (r or _UM)


def data_ex(data_com: date, cal: Calendario) -> date:
    """Data-ex: o primeiro pregão depois da data-com (o primeiro sem direito ao provento)."""
    return cal.proximo_pregao(data_com)


def sql_fator_data_ex(valor_dinheiro: str, razao: str, fechamento_data_com: str) -> str:
    """Expressão SQL (DuckDB) de `fator_data_ex` sobre as colunas/expressões dadas; NULL quando a série não muda.

    Calculada em DOUBLE: os fatores se multiplicam ao longo da série e voltam a `Decimal` só no preço.
    """
    dinheiro = (
        f"CASE WHEN {valor_dinheiro} >= 0 AND {fechamento_data_com} > 0 AND {valor_dinheiro} < {fechamento_data_com} "
        f"THEN 1 - CAST({valor_dinheiro} AS DOUBLE) / CAST({fechamento_data_com} AS DOUBLE) END"
    )
    eventos = f"CASE WHEN {razao} > 0 THEN 1 / CAST({razao} AS DOUBLE) END"
    return (
        f"(CASE WHEN ({dinheiro}) IS NULL AND ({eventos}) IS NULL THEN NULL "
        f"ELSE coalesce({dinheiro}, 1.0) * coalesce({eventos}, 1.0) END)"
    )
