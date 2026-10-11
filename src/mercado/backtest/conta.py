"""Conta simulada: caixa, posições, direitos a proventos, IR a pagar e prejuízos a compensar por categoria.

Dinheiro em `Decimal`. O financeiro de cada operação (quantidade × preço) e os custos são arredondados ao centavo
(meio para cima) por quem os calcula; o rendimento do CDI entra sem arredondar, como a cota de um fundo DI (é o que
faz "100% CDI" bater exatamente com o CDI acumulado).

Invariantes (testadas a cada operação): caixa nunca negativo, nenhuma posição negativa ou zerada guardada (venda a
descoberto é proibida) e patrimônio = caixa + valor de mercado das posições. O custo médio por ação inclui os custos
de compra (base do IR, regra brasileira do custo médio ponderado); a venda não muda o custo médio do que sobra.
Desdobramento, grupamento e bonificação (`aplicar_razao`) multiplicam a quantidade pela razão do evento e preservam
o custo total (o custo médio é dividido pela razão); a fração de ação é liquidada em dinheiro. Direitos a proventos
são criados e creditados por `backtest.eventos`. O estado do IR (prejuízos a compensar por categoria, crédito de
IRRF e débitos a pagar) é escrito pela apuração mensal (`backtest.ir`).
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass, field, replace
from datetime import date
from decimal import ROUND_FLOOR, ROUND_HALF_UP, Decimal
from typing import Literal

from mercado.backtest.ordens import CONVICCOES, Gatilhos
from mercado.regras.custos import CENTAVO
from mercado.regras.tributacao import Categoria

ZERO = Decimal(0)
CASAS_QUANTIDADE = Decimal("0.000001")
"""Quantidade × razão é arredondada a 6 casas antes de separar a fração: a razão da base vem com 12 casas e uma
dízima (grupamento 7:1 = 0,142857142850) daria 99,999999995 ações em vez de 100."""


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
    """Direito a um provento em dinheiro de quem tinha a posição no fechamento da data-com, creditado no primeiro
    pregão a partir de `data_credito` (ver `backtest.eventos`)."""

    ativo: str
    tipo: str
    data_com: date
    data_pagamento: date | None
    """A data de pagamento informada pela B3 (nula na maior parte do histórico)."""
    data_credito: date
    """Quando o motor credita: o pagamento informado ou, sem ele, o pregão em que o direito nasceu."""
    quantidade: int
    valor_por_acao: Decimal
    """Valor bruto por ação (no JCP, antes do IR retido)."""


@dataclass(frozen=True)
class Fracionamento:
    """Resultado de um desdobramento, grupamento ou bonificação numa posição: a quantidade antes e depois, a fração
    de ação liquidada em dinheiro e o ganho dessa fração sobre o custo médio (base do IR)."""

    ativo: str
    razao: Decimal
    quantidade_antes: int
    quantidade_depois: int
    fracao: Decimal
    valor_fracao: Decimal
    resultado_fracao: Decimal


@dataclass(frozen=True)
class Venda:
    """Resultado de uma venda: financeiro, custo e ganho (líquido dos custos, sobre o custo médio)."""

    ativo: str
    quantidade: int
    financeiro: Decimal
    custo: Decimal
    resultado: Decimal


@dataclass(frozen=True)
class DebitoIR:
    """IR apurado e ainda não pago: o IRRF retido (vence no próprio mês da apuração) ou o DARF (no mês seguinte);
    paga-se no último pregão do mês do `vencimento`, ou no primeiro pregão com caixa se atrasou (`backtest.ir`)."""

    mes_apuracao: date
    tipo: Literal["irrf", "darf"]
    valor: Decimal
    """O que falta pagar."""
    vencimento: date
    """O mês do pagamento (primeiro dia)."""


@dataclass
class Conta:
    caixa: Decimal
    posicoes: dict[str, Posicao] = field(default_factory=dict)
    direitos: list[Direito] = field(default_factory=list)
    ir_pendente: list[DebitoIR] = field(default_factory=list)
    """Débitos de IR apurados e ainda não pagos, na ordem da apuração."""
    saldo_irrf: Decimal = ZERO
    """IRRF retido que ainda não foi abatido de IR devido (crédito para os meses seguintes)."""
    prejuizos: dict[Categoria, Decimal] = field(default_factory=lambda: {"comum": ZERO, "day_trade": ZERO})
    """Prejuízo acumulado por categoria, transportado sem prazo."""

    def __post_init__(self) -> None:
        if self.caixa < 0:
            raise CaixaInsuficiente(f"caixa inicial negativo: {self.caixa}")

    @classmethod
    def nova(cls, capital: Decimal) -> Conta:
        return cls(caixa=capital)

    @property
    def ir_a_pagar(self) -> Decimal:
        """Total de IR apurado e ainda não pago."""
        return sum((d.valor for d in self.ir_pendente), ZERO)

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

    def aplicar_razao(self, ativo: str, razao: Decimal, preco_fracao: Decimal, gatilhos: Gatilhos) -> Fracionamento:
        """Multiplica a posição em `ativo` pela `razao` do evento (ações depois ÷ antes), com o mesmo custo total.

        A fração de ação é vendida a `preco_fracao` (preço por ação depois do evento), creditada ao centavo e sem
        custo; se não sobra nenhuma ação inteira, a posição sai. `gatilhos` são os da posição já ajustados."""
        atual = self.posicoes.get(ativo)
        if atual is None:
            raise PosicaoInsuficiente(f"sem posição em {ativo} para o evento")
        if razao <= 0:
            raise ValueError(f"razão do evento precisa ser positiva, veio {razao}")
        exata = (atual.quantidade * razao).quantize(CASAS_QUANTIDADE, rounding=ROUND_HALF_UP)
        inteira = int(exata.to_integral_value(rounding=ROUND_FLOOR))
        fracao = exata - inteira
        custo_medio = atual.quantidade * atual.custo_medio / exata
        valor_fracao = ao_centavo(fracao * preco_fracao)
        if valor_fracao > 0:
            self.creditar(valor_fracao)
        if inteira == 0:
            del self.posicoes[ativo]
        else:
            self.posicoes[ativo] = replace(atual, quantidade=inteira, custo_medio=custo_medio, gatilhos=gatilhos)
        return Fracionamento(
            ativo=ativo,
            razao=razao,
            quantidade_antes=atual.quantidade,
            quantidade_depois=inteira,
            fracao=fracao,
            valor_fracao=valor_fracao,
            resultado_fracao=valor_fracao - fracao * custo_medio,
        )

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
