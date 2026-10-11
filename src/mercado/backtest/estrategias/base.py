"""O contrato comum das Estratégias de referência: decidem Ordens (contrato v1) no fechamento de cada pregão.

Uma estratégia lê o mercado **só** pela `VisaoPregao` do pregão em que decide (o `PainelPIT` dela, aberto na mesma
`BaseEm` do motor) e olha a própria Conta simulada (posições e estruturas no fechamento) para não repetir ou perder
uma Ordem. Ela não muda a Conta: as Ordens vão para o motor como as do analista (RF-30), executam no leilão do pregão
seguinte e passam pelas mesmas Regras de risco. Determinística: a aleatória sorteia de uma semente declarada.
"""

from __future__ import annotations

from abc import ABC, abstractmethod
from datetime import date
from decimal import ROUND_CEILING, ROUND_FLOOR, Decimal

from mercado.backtest.conta import Conta
from mercado.backtest.ordens import AcaoOrdem, Instrumento, Ordem
from mercado.backtest.painel import VisaoPregao
from mercado.regras.custos import CENTAVO


class Estrategia(ABC):
    """Uma Estratégia de referência (ver o módulo)."""

    nome: str
    """Nome da Estratégia de referência (`estrategias.NomeEstrategia`, que `estrategias.criar_estrategia` instancia) e
    prefixo do `id_tese` das Ordens."""
    historico_dias: int = 60
    """Dias corridos de histórico de preços que o painel da estratégia carrega antes do início do Split."""
    opcoes_de: tuple[str, ...] = ()
    """Objetos cujas cadeias de opções o painel da estratégia carrega (nenhum, por padrão)."""

    @abstractmethod
    def decidir(self, visao: VisaoPregao, conta: Conta) -> list[Ordem]:
        """As Ordens decididas no fechamento de `visao.t`, com a Conta de lá (sem mudá-la)."""


def nova_ordem(
    t: date,
    *,
    id_tese: str,
    tese: str,
    acao: AcaoOrdem,
    instrumento: Instrumento,
    ativo: str,
    series: tuple[str, ...] = (),
    stop: Decimal | None = None,
    alvo: Decimal | None = None,
    conviccao: int = 5,
    prazo_pregoes: int | None = None,
) -> Ordem:
    """Uma Ordem do contrato v1 decidida em `t`."""
    return Ordem(
        versao=1,
        data_decisao=t,
        id_tese=id_tese,
        tese=tese,
        acao=acao,
        instrumento=instrumento,
        ativo=ativo,
        series=series,
        stop=stop,
        alvo=alvo,
        referencia_gatilho="objeto",
        conviccao=conviccao,
        prazo_pregoes=prazo_pregoes,
    )


def abaixo(preco: Decimal, fracao: Decimal) -> Decimal:
    """`preco × (1 − fracao)` no centavo de baixo (o stop fica no tick, abaixo do preço)."""
    return (preco * (1 - fracao)).quantize(CENTAVO, rounding=ROUND_FLOOR)


def acima(preco: Decimal, fracao: Decimal) -> Decimal:
    """`preco × (1 + fracao)` no centavo de cima (o alvo fica no tick, acima do preço)."""
    return (preco * (1 + fracao)).quantize(CENTAVO, rounding=ROUND_CEILING)
