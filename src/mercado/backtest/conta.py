"""Conta simulada: caixa, posições, direitos a proventos, IR a pagar e prejuízos a compensar por categoria.

Dinheiro em `Decimal`. O financeiro de cada operação (quantidade × preço) e os custos são arredondados ao centavo
(meio para cima) por quem os calcula; o rendimento do CDI entra sem arredondar, como a cota de um fundo DI (é o que
faz "100% CDI" bater exatamente com o CDI acumulado).

Invariantes (testadas a cada operação): caixa nunca negativo, nenhuma posição negativa ou zerada guardada (venda a
descoberto é proibida) e patrimônio = caixa + valor de mercado das posições. O custo médio por ação inclui os custos
de compra (base do IR, regra brasileira do custo médio ponderado); a venda não muda o custo médio do que sobra.
Direitos, IR a pagar e prejuízos são só estado nesta etapa: proventos entram com os eventos e o IR com a apuração
mensal.
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass, field, replace
from datetime import date
from decimal import ROUND_HALF_UP, Decimal

from mercado.backtest.ordens import CONVICCOES, Gatilhos
from mercado.regras.custos import CENTAVO
from mercado.regras.tributacao import Categoria

ZERO = Decimal(0)


def ao_centavo(valor: Decimal) -> Decimal:
    """Arredonda ao centavo, meio para cima (a regra do dinheiro das operações)."""
    return valor.quantize(CENTAVO, rounding=ROUND_HALF_UP)


def financeiro(quantidade: int, preco: Decimal) -> Decimal:
    """Valor financeiro de uma operação, ao centavo."""
    return ao_centavo(quantidade * preco)


class CaixaInsuficiente(ValueError):
    """A operação deixaria o caixa negativo."""


class PosicaoInsuficiente(ValueError):
    """Venda maior que a posição (venda a descoberto é proibida) ou de ativo sem posição."""


@dataclass(frozen=True)
class Posicao:
    """Posição comprada num ativo, com a Tese que a abriu, a convicção da abertura e os gatilhos dela.

    `conviccao` é a da Ordem de abertura: fixa o risco da operação para os ajustes de stop (um `ajustar` não
    renova o orçamento de risco com a convicção dele)."""

    ativo: str
    quantidade: int
    custo_medio: Decimal
    classe: str
    id_tese: str
    aberta_em: date
    conviccao: int
    gatilhos: Gatilhos = Gatilhos()

    def __post_init__(self) -> None:
        if self.quantidade <= 0:
            raise PosicaoInsuficiente(f"posição de {self.ativo} com quantidade {self.quantidade}")
        if self.conviccao not in CONVICCOES:
            raise ValueError(f"posição de {self.ativo} com convicção {self.conviccao} fora de 1 a 5")


@dataclass(frozen=True)
class Direito:
    """Direito a um provento em dinheiro, nascido na data-com e creditado no pagamento."""

    ativo: str
    tipo: str
    data_com: date
    data_pagamento: date | None
    quantidade: int
    valor_por_acao: Decimal


@dataclass(frozen=True)
class Venda:
    """Resultado de uma venda: financeiro, custo e ganho (líquido dos custos, sobre o custo médio)."""

    ativo: str
    quantidade: int
    financeiro: Decimal
    custo: Decimal
    resultado: Decimal


@dataclass
class Conta:
    caixa: Decimal
    posicoes: dict[str, Posicao] = field(default_factory=dict)
    direitos: list[Direito] = field(default_factory=list)
    ir_a_pagar: Decimal = ZERO
    prejuizos: dict[Categoria, Decimal] = field(default_factory=lambda: {"comum": ZERO, "day_trade": ZERO})

    def __post_init__(self) -> None:
        if self.caixa < 0:
            raise CaixaInsuficiente(f"caixa inicial negativo: {self.caixa}")

    @classmethod
    def nova(cls, capital: Decimal) -> Conta:
        return cls(caixa=capital)

    # --- caixa --------------------------------------------------------------------------------------------------

    def creditar(self, valor: Decimal) -> None:
        if valor < 0:
            raise ValueError(f"crédito negativo: {valor}")
        self.caixa += valor

    def debitar(self, valor: Decimal) -> None:
        if valor < 0:
            raise ValueError(f"débito negativo: {valor}")
        if valor > self.caixa:
            raise CaixaInsuficiente(f"débito de {valor} com caixa de {self.caixa}")
        self.caixa -= valor

    # --- operações ----------------------------------------------------------------------------------------------

    def comprar(
        self,
        ativo: str,
        quantidade: int,
        preco: Decimal,
        custo: Decimal,
        *,
        classe: str,
        id_tese: str,
        aberta_em: date,
        conviccao: int,
        gatilhos: Gatilhos,
    ) -> Decimal:
        """Compra `quantidade` de `ativo` a `preco` com `custo`; abre a posição ou aumenta a existente (custo médio
        ponderado com os custos; Tese, convicção e gatilhos da compra nova). Devolve o total debitado do caixa."""
        if quantidade <= 0:
            raise ValueError(f"compra de {quantidade} {ativo}")
        total = financeiro(quantidade, preco) + custo
        self.debitar(total)
        atual = self.posicoes.get(ativo)
        somada = quantidade if atual is None else atual.quantidade + quantidade
        custo_anterior = ZERO if atual is None else atual.quantidade * atual.custo_medio
        self.posicoes[ativo] = Posicao(
            ativo=ativo,
            quantidade=somada,
            custo_medio=(custo_anterior + total) / somada,
            classe=classe,
            id_tese=id_tese,
            aberta_em=aberta_em,
            conviccao=conviccao,
            gatilhos=gatilhos,
        )
        return total

    def vender(self, ativo: str, quantidade: int, preco: Decimal, custo: Decimal) -> Venda:
        """Vende `quantidade` de `ativo` a `preco` com `custo`; credita o líquido e devolve o resultado."""
        atual = self.posicoes.get(ativo)
        if quantidade <= 0 or atual is None or quantidade > atual.quantidade:
            tem = 0 if atual is None else atual.quantidade
            raise PosicaoInsuficiente(f"venda de {quantidade} {ativo} com posição de {tem}")
        bruto = financeiro(quantidade, preco)
        if custo > bruto:
            raise ValueError(f"custo ({custo}) maior que o financeiro da venda ({bruto})")
        self.creditar(bruto - custo)
        resultado = bruto - custo - quantidade * atual.custo_medio
        if quantidade == atual.quantidade:
            del self.posicoes[ativo]
        else:
            self.posicoes[ativo] = replace(atual, quantidade=atual.quantidade - quantidade)
        return Venda(ativo, quantidade, bruto, custo, resultado)

    def ajustar_gatilhos(self, ativo: str, gatilhos: Gatilhos) -> None:
        atual = self.posicoes.get(ativo)
        if atual is None:
            raise PosicaoInsuficiente(f"sem posição em {ativo} para ajustar")
        self.posicoes[ativo] = replace(atual, gatilhos=gatilhos)

    # --- valor --------------------------------------------------------------------------------------------------

    def valor_posicoes(self, precos: Mapping[str, Decimal]) -> Decimal:
        """Valor de mercado das posições aos `precos` (um por ativo com posição; falta = `KeyError`)."""
        return sum((p.quantidade * precos[p.ativo] for p in self.posicoes.values()), ZERO)

    def patrimonio(self, precos: Mapping[str, Decimal]) -> Decimal:
        return self.caixa + self.valor_posicoes(precos)
