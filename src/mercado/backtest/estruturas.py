"""Estruturas de opções da Conta simulada: pernas, cobertura e invariantes (PRD RF-11, RF-16; techspec "Estruturas").

Toda posição em opção vive numa `Estrutura` (uma por Tese, `Conta.estruturas[id_tese]`), com pernas casadas: a
mesma quantidade em todas (`Estrutura.quantidade`), o mesmo objeto e o mesmo vencimento. Os instrumentos:

- `call`, `put`: a série comprada; sem cobertura (perda máxima = prêmio);
- `venda_coberta`: a call vendida; cobertura = ações do objeto já na carteira, travadas (`acoes_cobertas`);
- `put_coberta`: a put vendida; cobertura = caixa reservado de strike × quantidade (`reserva`);
- `trava_alta`: compra o strike menor e vende o maior (mesmo tipo e vencimento); `trava_baixa`: compra o maior e
  vende o menor. A perna comprada cobre a vendida; na trava de crédito (alta com puts, baixa com calls) a diferença
  dos strikes × quantidade fica reservada no caixa (o que ela pode pagar no vencimento).

A venda coberta é aberta **sobre uma posição em ações que já existe** (a Ordem `abrir venda_coberta` com `ativo` = o
objeto não compra ações): as ações cobertas ficam travadas até a estrutura sair (a Conta recusa vendê-las) e só
saem pelo exercício. O caixa reservado (put coberta e travas de crédito) continua no caixa e rendendo CDI, mas não
paga compras, aberturas nem IR (`Conta.caixa_livre`).

Invariantes (`verificar_cobertura`, conferidas pelo motor no fechamento de todo pregão): ações do objeto ≥ ações
cobertas; caixa ≥ caixa reservado; pernas casadas (mesma quantidade positiva, mesmo objeto e vencimento, tipos e
sinais do instrumento). Nenhuma perna vendida existe fora de uma estrutura coberta.

`perda_maxima_unitaria` dá o que uma unidade da estrutura pode perder no vencimento, pelos prêmios de referência (a
base do dimensionamento no `risco`).
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from datetime import date
from decimal import ROUND_FLOOR, Decimal
from typing import TYPE_CHECKING, Literal

from mercado.backtest.ordens import Gatilhos, Instrumento, ReferenciaGatilho, ganha_com_alta
from mercado.backtest.painel import SerieOpcao

if TYPE_CHECKING:
    from mercado.backtest.conta import Conta

ZERO = Decimal(0)
Sinal = Literal[1, -1]
INSTRUMENTOS_DE_OPCOES: tuple[Instrumento, ...] = (
    "call",
    "put",
    "trava_alta",
    "trava_baixa",
    "venda_coberta",
    "put_coberta",
)


class CoberturaQuebrada(RuntimeError):
    """Uma invariante de cobertura das estruturas não vale (opção vendida descoberta): erro do motor."""


@dataclass(frozen=True)
class Perna:
    """Uma perna: a série, o sinal (+1 comprada, −1 vendida) e o prêmio médio por unidade com os custos (o que a
    perna custou, se comprada, ou o que rendeu líquido, se vendida): a base do resultado e do IR."""

    serie: SerieOpcao
    sinal: Sinal
    premio_medio: Decimal

    @property
    def chave(self) -> str:
        return self.serie.chave

    @property
    def comprada(self) -> bool:
        return self.sinal == 1


@dataclass(frozen=True)
class Estrutura:
    """Uma posição em opções de uma Tese (ver o módulo)."""

    id_tese: str
    instrumento: Instrumento
    objeto: str
    pernas: tuple[Perna, ...]
    quantidade: int
    """Quantidade de cada perna (pernas casadas)."""
    aberta_em: date
    conviccao: int
    gatilhos: Gatilhos = Gatilhos()
    reserva_unitaria: Decimal = ZERO
    """Caixa reservado por unidade (put coberta: strike; trava de crédito: diferença dos strikes)."""

    def __post_init__(self) -> None:
        motivo = _pernas_invalidas(self)
        if motivo is not None:
            raise CoberturaQuebrada(f"estrutura {self.id_tese} ({self.instrumento}): {motivo}")

    @property
    def vencimento(self) -> date:
        return self.pernas[0].serie.vencimento

    @property
    def acoes_cobertas(self) -> int:
        return self.quantidade if self.instrumento == "venda_coberta" else 0

    @property
    def reserva(self) -> Decimal:
        return self.reserva_unitaria * self.quantidade

    def valor(self, precos: Mapping[str, Decimal]) -> Decimal:
        """Valor de mercado (pernas vendidas negativas) aos `precos` por chave da série."""
        return sum((p.sinal * self.quantidade * precos[p.chave] for p in self.pernas), ZERO)


def montar_pernas(instrumento: Instrumento, series: Sequence[SerieOpcao]) -> tuple[tuple[SerieOpcao, Sinal], ...] | str:
    """As pernas (série, sinal) do instrumento a partir das séries da Ordem, ou o motivo da recusa (tipo errado,
    vencimentos ou objetos diferentes, strikes iguais na trava)."""
    if instrumento not in INSTRUMENTOS_DE_OPCOES:
        raise ValueError(f"{instrumento} não é instrumento de opções")
    if len({s.objeto for s in series}) > 1:
        return "séries de objetos diferentes"
    if instrumento in ("trava_alta", "trava_baixa"):
        if len(series) != 2:
            return f"{instrumento} precisa de 2 séries"
        a, b = sorted(series, key=lambda s: s.strike)
        if a.tipo != b.tipo:
            return f"{instrumento} com séries de tipos diferentes ({a.tipo} e {b.tipo})"
        if a.vencimento != b.vencimento:
            return f"{instrumento} com vencimentos diferentes ({a.vencimento} e {b.vencimento})"
        if a.strike == b.strike:
            return f"{instrumento} com strikes iguais ({a.strike})"
        return ((a, 1), (b, -1)) if instrumento == "trava_alta" else ((b, 1), (a, -1))
    (serie,) = series
    tipo_esperado = "call" if instrumento in ("call", "venda_coberta") else "put"
    if serie.tipo != tipo_esperado:
        return f"{instrumento} precisa de uma {tipo_esperado}, {serie.ticker} é {serie.tipo}"
    return ((serie, -1 if instrumento in ("venda_coberta", "put_coberta") else 1),)


def trava_de_credito(instrumento: Instrumento, tipo: str) -> bool:
    """Trava de alta com puts ou de baixa com calls: abre recebendo prêmio e pode pagar a diferença dos strikes."""
    return (instrumento, tipo) in (("trava_alta", "put"), ("trava_baixa", "call"))


def reserva_unitaria(instrumento: Instrumento, pernas: Sequence[tuple[SerieOpcao, Sinal]]) -> Decimal:
    """Caixa a reservar por unidade: strike na put coberta, a diferença dos strikes na trava de crédito."""
    if instrumento == "put_coberta":
        return pernas[0][0].strike
    if instrumento in ("trava_alta", "trava_baixa") and trava_de_credito(instrumento, pernas[0][0].tipo):
        return abs(pernas[0][0].strike - pernas[1][0].strike)
    return ZERO


def premio_liquido(pernas: Sequence[tuple[SerieOpcao, Sinal]], premios: Mapping[str, Decimal]) -> Decimal:
    """Prêmio líquido por unidade (positivo = débito: compradas − vendidas) aos `premios` por chave."""
    return sum((sinal * premios[serie.chave] for serie, sinal in pernas), ZERO)


def premio_investido(estrutura: Estrutura, precos: Mapping[str, Decimal]) -> Decimal:
    """O débito líquido da estrutura aos `precos` por chave (as pernas marcadas): max(prêmio líquido, 0) × quantidade.
    A métrica do teto de prêmios em opções, a mesma do débito de uma abertura nova (`risco`): a venda coberta, a put
    coberta e a trava de crédito (prêmio líquido ≤ 0) não investem nada; a trava de débito investe o débito líquido."""
    pernas = tuple((p.serie, p.sinal) for p in estrutura.pernas)
    return max(premio_liquido(pernas, precos), ZERO) * estrutura.quantidade


def sinal_do_premio(instrumento: Instrumento, tipo: str) -> Sinal:
    """Como o prêmio dos gatilhos de uma trava soma as pernas: +1 (compradas − vendidas, o débito) na trava de débito,
    −1 (vendidas − compradas, o custo de recompra) na de crédito; nos dois casos a referência é positiva."""
    return -1 if trava_de_credito(instrumento, tipo) else 1


def premio_de_referencia(
    instrumento: Instrumento, pernas: Sequence[tuple[SerieOpcao, Sinal]], premios: Mapping[str, Decimal]
) -> Decimal:
    """O prêmio que os gatilhos pelo prêmio olham: o da perna (call, put; a vendida na venda coberta e na put
    coberta) ou, nas travas, o prêmio líquido no sentido de `sinal_do_premio`."""
    if instrumento in ("trava_alta", "trava_baixa"):
        return sinal_do_premio(instrumento, pernas[0][0].tipo) * premio_liquido(pernas, premios)
    return premios[pernas[0][0].chave]


def alta_do_gatilho(instrumento: Instrumento, referencia: ReferenciaGatilho, tipo: str) -> bool:
    """`ordens.ganha_com_alta` com o tipo das séries (`tipo`) resolvendo a trava de crédito."""
    return ganha_com_alta(instrumento, referencia, credito=trava_de_credito(instrumento, tipo))


def perda_maxima_unitaria(
    instrumento: Instrumento, pernas: Sequence[tuple[SerieOpcao, Sinal]], premios: Mapping[str, Decimal]
) -> Decimal:
    """O que uma unidade pode perder até o vencimento aos prêmios de referência: o prêmio (compra), o débito ou a
    diferença dos strikes menos o crédito (travas), strike − prêmio (put coberta). Na venda coberta o risco é o das
    ações, já dimensionado nelas: zero."""
    liquido = premio_liquido(pernas, premios)
    match instrumento:
        case "call" | "put":
            return liquido
        case "trava_alta" | "trava_baixa":
            if not trava_de_credito(instrumento, pernas[0][0].tipo):
                return max(liquido, ZERO)  # débito: no máximo o que pagou
            return max(abs(pernas[0][0].strike - pernas[1][0].strike) + liquido, ZERO)  # largura − crédito
        case "put_coberta":
            return max(pernas[0][0].strike + liquido, ZERO)  # liquido = −prêmio
        case "venda_coberta":
            return ZERO
    raise ValueError(f"{instrumento} não é instrumento de opções")


def _pernas_invalidas(e: Estrutura) -> str | None:
    if e.quantidade <= 0:
        return f"quantidade {e.quantidade}"
    if e.reserva_unitaria < 0:
        return f"reserva negativa {e.reserva_unitaria}"
    series = [p.serie for p in e.pernas]
    if any(s.objeto != e.objeto for s in series):
        return f"perna de outro objeto que {e.objeto}"
    if len({s.vencimento for s in series}) != 1:
        return "pernas com vencimentos diferentes"
    esperadas = montar_pernas(e.instrumento, series)
    if isinstance(esperadas, str):
        return esperadas
    if {(s.chave, sinal) for s, sinal in esperadas} != {(p.chave, p.sinal) for p in e.pernas}:
        return "pernas fora do desenho do instrumento"
    return None


def verificar_cobertura(conta: Conta) -> None:
    """Confere as invariantes de cobertura (ver o módulo); `CoberturaQuebrada` se alguma não vale."""
    cobertas: dict[str, int] = {}
    for e in conta.estruturas.values():
        cobertas[e.objeto] = cobertas.get(e.objeto, 0) + e.acoes_cobertas
    for objeto, quantidade in cobertas.items():
        posicao = conta.posicoes.get(objeto)
        tem = 0 if posicao is None else posicao.quantidade
        if quantidade > tem:
            raise CoberturaQuebrada(f"venda coberta de {quantidade} {objeto} com {tem} ações na carteira")
    if conta.caixa < conta.caixa_reservado:
        raise CoberturaQuebrada(f"caixa {conta.caixa} abaixo do caixa reservado {conta.caixa_reservado}")


def quantidade_pela_razao(quantidade: int, razao: Decimal) -> int:
    """Quantidade de uma perna depois de um desdobramento/grupamento do objeto (inteira, para baixo: a da venda
    coberta nunca passa das ações cobertas, que também arredondam para baixo)."""
    return int((quantidade * razao).to_integral_value(rounding=ROUND_FLOOR))
