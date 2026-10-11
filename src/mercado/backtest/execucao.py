"""Execução das Ordens no leilão de abertura do pregão seguinte à decisão (RF-04, RF-05, RF-21).

Uma Ordem decidida em D (passo 10) executa no passo 3 de D+1, nunca com preço de D:

- preço = abertura de D+1 com slippage contra a Ordem (compra acima, venda abaixo), arredondado ao tick de
  R$ 0,01 para o lado desfavorável. O slippage em bps vem da faixa de liquidez do ativo: volume financeiro médio dos
  `janela_liquidez_pregoes` pregões antes de D+1 (`config/backtest.yaml`);
- sem negócio em D+1 (suspensão, deslistagem) → não executa, com o motivo;
- participação ≤ `participacao_max` da quantidade negociada no pregão (lote padrão); o excedente não executa e é
  registrado (a Ordem não vai para o pregão seguinte);
- custo = emolumentos da taxa de **leilão** vigente em D+1 (`regras.custos`, corretagem zero);
- compra limitada ao caixa (o caixa nunca fica negativo): a quantidade cai ao máximo que o caixa paga.

O fracionário (resto abaixo do lote padrão) executa ao mesmo preço do lote padrão (simplificação registrada).
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date
from decimal import ROUND_CEILING, ROUND_FLOOR, Decimal
from typing import Literal

from mercado.backtest.config import CfgBacktest, FaixaSlippage
from mercado.backtest.conta import Conta, financeiro
from mercado.backtest.ordens import Ordem
from mercado.backtest.painel import VisaoPregao
from mercado.backtest.risco import Abertura, NaFila, arredondar_ao_lote
from mercado.regras.custos import CENTAVO, TipoCusto, custo

Lado = Literal["compra", "venda"]
TIPO_CUSTO_ABERTURA: TipoCusto = "leilao"
_BPS = Decimal(10_000)


@dataclass(frozen=True)
class Execucao:
    data: date
    ordem: Ordem
    lado: Lado
    quantidade_pedida: int
    quantidade: int
    preco: Decimal
    abertura: Decimal
    slippage_bps: Decimal
    financeiro: Decimal
    custo: Decimal
    resultado: Decimal | None = None
    """Ganho da venda sobre o custo médio, líquido dos custos (None na compra)."""
    motivo_parcial: str | None = None


@dataclass(frozen=True)
class NaoExecutada:
    data: date
    ordem: Ordem
    quantidade: int
    motivo: str


ResultadoExecucao = Execucao | NaoExecutada


def slippage_bps(volume_medio: Decimal, faixas: tuple[FaixaSlippage, ...]) -> Decimal:
    """Bps da primeira faixa (em ordem decrescente) cujo `volume_minimo` o volume médio alcança."""
    for faixa in faixas:
        if volume_medio >= faixa.volume_minimo:
            return faixa.bps
    raise ValueError(f"nenhuma faixa de slippage cobre o volume {volume_medio}")  # a config exige faixa 0


def preco_com_slippage(abertura: Decimal, bps: Decimal, lado: Lado) -> Decimal:
    """Abertura ± slippage, no tick de R$ 0,01 desfavorável à Ordem."""
    if lado == "compra":
        return (abertura * (1 + bps / _BPS)).quantize(CENTAVO, rounding=ROUND_CEILING)
    return (abertura * (1 - bps / _BPS)).quantize(CENTAVO, rounding=ROUND_FLOOR)


def limite_participacao(quantidade_negociada: int, cfg: CfgBacktest) -> int:
    """Quantidade máxima que a Ordem toma do pregão (fração da quantidade negociada, arredondada ao lote)."""
    return arredondar_ao_lote(quantidade_negociada * cfg.execucao.participacao_max, cfg.lote)


def maximo_pelo_caixa(caixa: Decimal, preco: Decimal, t: date, cfg: CfgBacktest) -> int:
    """Maior quantidade (no lote) cuja compra a `preco`, com o custo de leilão de `t`, cabe no `caixa`."""
    quantidade = arredondar_ao_lote(caixa / preco, cfg.lote)
    while quantidade > 0 and _total_compra(quantidade, preco, t) > caixa:
        quantidade = arredondar_ao_lote(quantidade - 1, cfg.lote)
    return quantidade


def _total_compra(quantidade: int, preco: Decimal, t: date) -> Decimal:
    bruto = financeiro(quantidade, preco)
    return bruto + custo(t, TIPO_CUSTO_ABERTURA, bruto)


def executar(aceita: NaFila, visao: VisaoPregao, conta: Conta, cfg: CfgBacktest) -> ResultadoExecucao:
    """Executa no pregão `visao.t` (o seguinte à decisão) uma `Abertura` (compra) ou um `Fechamento` (venda)."""
    ordem, t = aceita.ordem, visao.t
    if ordem.data_decisao >= t:
        raise ValueError(f"Ordem de {ordem.data_decisao} não pode executar em {t}: só no pregão seguinte")
    lado: Lado = "compra" if isinstance(aceita, Abertura) else "venda"
    pedida = aceita.quantidade
    if lado == "venda":
        posicao = conta.posicoes.get(ordem.ativo)
        if posicao is None:
            return NaoExecutada(t, ordem, pedida, f"sem posição em {ordem.ativo} no pregão de execução")
        pedida = min(pedida, posicao.quantidade)
    barra = visao.barra(ordem.ativo)
    if barra is None or barra.negocios <= 0:
        return NaoExecutada(t, ordem, pedida, f"{ordem.ativo} sem negócio em {t}")
    bps = slippage_bps(
        visao.volume_medio(ordem.ativo, cfg.execucao.janela_liquidez_pregoes), cfg.execucao.slippage_acoes
    )
    preco = preco_com_slippage(barra.abertura, bps, lado)
    quantidade = pedida
    motivos: list[str] = []
    teto = limite_participacao(barra.quantidade, cfg)
    if teto < quantidade:
        motivos.append(f"participação: até {teto} de {barra.quantidade} negociadas; {quantidade - teto} sem execução")
        quantidade = teto
    if lado == "compra":
        pelo_caixa = maximo_pelo_caixa(conta.caixa, preco, t, cfg)
        if pelo_caixa < quantidade:
            motivos.append(f"caixa insuficiente: {quantidade - pelo_caixa} sem execução")
            quantidade = pelo_caixa
    parcial = "; ".join(motivos) or None
    if quantidade < cfg.lote.minimo:
        return NaoExecutada(t, ordem, pedida, parcial or "abaixo do lote mínimo")
    bruto = financeiro(quantidade, preco)
    taxa = custo(t, TIPO_CUSTO_ABERTURA, bruto)
    resultado = None
    if lado == "compra":
        conta.comprar(
            ordem.ativo,
            quantidade,
            preco,
            taxa,
            classe=barra.classe,
            id_tese=ordem.id_tese,
            aberta_em=t,
            conviccao=ordem.conviccao,
            gatilhos=ordem.gatilhos,
        )
    else:
        resultado = conta.vender(ordem.ativo, quantidade, preco, taxa).resultado
    return Execucao(
        data=t,
        ordem=ordem,
        lado=lado,
        quantidade_pedida=pedida,
        quantidade=quantidade,
        preco=preco,
        abertura=barra.abertura,
        slippage_bps=bps,
        financeiro=bruto,
        custo=taxa,
        resultado=resultado,
        motivo_parcial=parcial,
    )
