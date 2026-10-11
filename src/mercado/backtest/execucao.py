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

O fracionário (resto abaixo do lote padrão) executa ao mesmo preço do lote padrão (simplificação registrada). Sem
fracionário (`lote.fracionario: false`, lote mínimo = lote padrão), a compra fica em lotes inteiros, mas numa saída
da posição inteira (fechamento, gatilho, saída agendada) o resto abaixo do lote vai junto, no fracionário, fora do
teto de participação (que corta só os lotes inteiros): sem isso um resto vindo de um evento de razão (300 → 30 num
grupamento 10:1) ou do teto arredondado ao lote (150 com teto 100 deixa 50) nunca venderia.

Saídas que não vêm de uma Ordem (`gatilhos`, passos 4 e 7 do motor):

- **gatilho intradiário** (`executar_gatilho`): stop ao preço do stop menos o slippage da faixa (a ordem de stop vira
  ordem a mercado), tick para baixo, nunca abaixo da mínima nem acima da máxima do pregão; alvo ao preço do alvo, sem
  slippage (ordem limitada). Gap na abertura: o stop executa na abertura menos o slippage, o alvo na abertura, os dois
  com a taxa de leilão. Fora do leilão a taxa é a `vista`, ou `vista_day_trade` se a posição foi aberta no mesmo
  pregão (a saída é marcada como day trade). A participação de 10% vale também aqui: o que passar fica como saída
  agendada para a abertura seguinte, com o mesmo motivo;
- **saída agendada** (`Saida`, de um prazo vencido ou da sobra de um gatilho): vende a posição inteira no leilão de
  abertura, como um fechamento; se o ativo não negocia, ou a participação corta, o que falta continua agendado
  (diferente de uma Ordem, uma saída não se perde);
- **fechamento por Ordem**: sempre a posição inteira no pregão da execução (um desdobramento no data-ex muda a
  quantidade decidida em D).

Ações cobertas por uma venda coberta (`Conta.acoes_cobertas`) nunca saem por essas vendas: o fechamento, o gatilho e
a saída agendada vendem só as ações livres; enquanto cobertas, saem só pelo exercício (`backtest.exercicio`). Uma
saída agendada (ou um gatilho) que só encontra ações cobertas não executa nada e fica agendada (o motor), até a
cobertura acabar (pó, encerramento da venda coberta) ou o exercício levar as ações; o gatilho de uma posição em parte
coberta vende as livres e as cobertas entram no `resta` dele, que o motor agenda como qualquer sobra.

A compra de ação tem uma única fábrica, `comprar_posicao` (o leilão e a entrega do objeto no exercício), como a venda
tem `vender_posicao`.

**Opções**: a execução das estruturas no leilão fica em `backtest.execucao_opcoes`; o vencimento e o exercício, em
`backtest.exercicio`. Daqui saem a `Execucao`, as taxas e as fábricas comuns.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date
from decimal import ROUND_CEILING, ROUND_FLOOR, Decimal
from typing import Literal, NamedTuple

from mercado.backtest.config import CfgBacktest, FaixaSlippage
from mercado.backtest.conta import ZERO, Conta, Posicao, financeiro
from mercado.backtest.gatilhos import Disparo
from mercado.backtest.ordens import Gatilhos, Ordem
from mercado.backtest.painel import Barra, VisaoPregao
from mercado.backtest.risco import Abertura, Fechamento, arredondar_ao_lote
from mercado.regras.custos import CENTAVO, Cobranca, TabelaCustos, TipoCusto
from mercado.regras.tributacao import ClasseIR, classe_ir

Lado = Literal["compra", "venda"]
MotivoSaida = Literal["stop", "alvo", "prazo", "fechamento", "exercicio", "po", "deslistagem", "exercicio_antecipado"]
"""Motivo de saída de uma posição (techspec, "Trades"); a compra não tem motivo."""
TIPO_CUSTO_ABERTURA: TipoCusto = "leilao"
TIPO_CUSTO_INTRADIARIO: TipoCusto = "vista"
TIPO_CUSTO_DAY_TRADE: TipoCusto = "vista_day_trade"
TIPO_CUSTO_OPCAO: TipoCusto = "opcao"
TIPO_CUSTO_OPCAO_DAY_TRADE: TipoCusto = "opcao_day_trade"
TIPO_CUSTO_EXERCICIO: TipoCusto = "exercicio"
BPS = Decimal(10_000)


@dataclass(frozen=True)
class EntregaExercicio:
    """A entrega do objeto num exercício (`backtest.exercicio`), a valor econômico: a estrutura exercida e o
    fechamento do objeto usado na decisão do exercício. No caixa a entrega é ao strike (`Execucao.preco`); nos trades
    (`backtest.trades`) ela é transferida entre a estrutura e a ação a `preco_referencia`."""

    id_tese: str
    """A Tese da estrutura exercida."""
    preco_referencia: Decimal
    """O fechamento do objeto na decisão do exercício (`FatoOpcao.fechamento_objeto`)."""


@dataclass(frozen=True)
class Execucao:
    """Uma compra ou venda executada. `ordem` é None nas saídas que não vêm de uma Ordem (gatilho, prazo,
    deslistagem); `ativo` e `id_tese` existem sempre."""

    data: date
    ativo: str
    id_tese: str
    lado: Lado
    quantidade_pedida: int
    quantidade: int
    preco: Decimal
    abertura: Decimal | None
    """Abertura do pregão. Flag semântica do IR: None no que não foi negociado no pregão (deslistagem, exercício,
    pó, liquidação pelo intrínseco), que não pareia em day trade (`ir._parear`)."""
    slippage_bps: Decimal
    financeiro: Decimal
    custo: Decimal
    tipo_custo: TipoCusto | None
    """Taxa de emolumentos aplicada (None na liquidação por deslistagem, sem custo)."""
    classe: ClasseIR
    """Classe do ativo para o IR (`regras.tributacao.ClasseIR`; base da isenção e do IRRF), validada na execução."""
    ordem: Ordem | None = None
    resultado: Decimal | None = None
    """Ganho realizado, líquido dos custos. Flag semântica do IR (`backtest.ir`): None na compra que abre uma posição
    e na venda que abre uma perna de opção vendida (o prêmio só realiza no encerramento); preenchido em toda venda
    de ação e em todo encerramento de perna, inclusive a recompra (compra com resultado) de uma vendida."""
    motivo_parcial: str | None = None
    motivo_saida: MotivoSaida | None = None
    day_trade: bool = False
    """Venda de uma posição aberta no mesmo pregão."""
    entrega_exercicio: EntregaExercicio | None = None
    """Preenchida só na compra ou venda do objeto entregue num exercício (o valor econômico da entrega)."""

    @property
    def valor_liquido(self) -> Decimal:
        """O valor com os custos: o que a compra custou (financeiro + custo) ou o que a venda rendeu (financeiro −
        custo); sempre ≥ 0."""
        return self.financeiro + self.custo if self.lado == "compra" else self.financeiro - self.custo

    @property
    def fluxo(self) -> Decimal:
        """O efeito no caixa: a venda entra (+), a compra sai (−)."""
        return self.valor_liquido if self.lado == "venda" else -self.valor_liquido


@dataclass(frozen=True)
class Saida:
    """Saída da posição inteira em `ativo` agendada para o leilão de abertura (prazo vencido ou sobra de um
    gatilho), mantida na fila até executar."""

    ativo: str
    id_tese: str
    motivo: MotivoSaida
    agendada_em: date


@dataclass(frozen=True)
class SaidaAdiada:
    """A saída agendada não executou (ou executou só em parte) no pregão: continua na fila."""

    saida: Saida
    motivo: str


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
        return (abertura * (1 + bps / BPS)).quantize(CENTAVO, rounding=ROUND_CEILING)
    return (abertura * (1 - bps / BPS)).quantize(CENTAVO, rounding=ROUND_FLOOR)


def limite_participacao(quantidade_negociada: int, cfg: CfgBacktest) -> int:
    """Quantidade máxima que a Ordem toma do pregão (fração da quantidade negociada, arredondada ao lote)."""
    return arredondar_ao_lote(quantidade_negociada * cfg.execucao.participacao_max, cfg.lote)


def maximo_pelo_caixa(caixa: Decimal, preco: Decimal, t: date, cfg: CfgBacktest) -> int:
    """Maior quantidade (no lote) cuja compra a `preco`, com o custo de leilão de `t`, cabe no `caixa`."""
    quantidade = arredondar_ao_lote(caixa / preco, cfg.lote)
    custos = cfg.custos()
    while quantidade > 0 and _total_compra(quantidade, preco, t, custos) > caixa:
        quantidade = arredondar_ao_lote(quantidade - 1, cfg.lote)
    return quantidade


def _total_compra(quantidade: int, preco: Decimal, t: date, custos: TabelaCustos) -> Decimal:
    bruto = financeiro(quantidade, preco)
    return bruto + custos.cobranca(TIPO_CUSTO_ABERTURA).custo(t, bruto)


def executar(aceita: Abertura | Fechamento, visao: VisaoPregao, conta: Conta, cfg: CfgBacktest) -> ResultadoExecucao:
    """Executa no pregão `visao.t` (o seguinte à decisão) uma `Abertura` (compra) ou um `Fechamento` (venda da
    posição inteira de agora, como uma saída com motivo `fechamento`)."""
    ordem, t = aceita.ordem, visao.t
    if ordem.data_decisao >= t:
        raise ValueError(f"Ordem de {ordem.data_decisao} não pode executar em {t}: só no pregão seguinte")
    if isinstance(aceita, Fechamento):
        posicao = conta.posicoes.get(ordem.ativo)
        if posicao is None:
            return NaoExecutada(t, ordem, aceita.quantidade, f"sem posição em {ordem.ativo} no pregão de execução")
        venda = _vender_no_leilao(posicao, visao, conta, cfg, "fechamento", ordem=ordem, excedente="sem execução")
        return NaoExecutada(t, ordem, posicao.quantidade, venda) if isinstance(venda, str) else venda
    return _comprar_no_leilao(aceita, visao, conta, cfg)


def _comprar_no_leilao(aceita: Abertura, visao: VisaoPregao, conta: Conta, cfg: CfgBacktest) -> ResultadoExecucao:
    ordem, t, pedida = aceita.ordem, visao.t, aceita.quantidade
    barra = visao.barra(ordem.ativo)
    if barra is None or barra.negocios <= 0:
        return NaoExecutada(t, ordem, pedida, f"{ordem.ativo} sem negócio em {t}")
    bps = _bps_do_ativo(ordem.ativo, visao, cfg)
    preco = preco_com_slippage(barra.abertura, bps, "compra")
    quantidade, corte = _quantidade_na_participacao(pedida, barra, cfg, "sem execução")
    motivos = [corte] if corte else []
    pelo_caixa = maximo_pelo_caixa(conta.caixa_livre, preco, t, cfg)
    if pelo_caixa < quantidade:
        motivos.append(f"caixa insuficiente: {quantidade - pelo_caixa} sem execução")
        quantidade = pelo_caixa
    parcial = "; ".join(motivos) or None
    if quantidade < cfg.lote.minimo:
        return NaoExecutada(t, ordem, pedida, parcial or "abaixo do lote mínimo")
    return comprar_posicao(
        ordem.ativo,
        quantidade,
        preco,
        t,
        conta,
        classe=barra.classe,
        id_tese=ordem.id_tese,
        aberta_em=t,
        conviccao=ordem.conviccao,
        gatilhos=ordem.gatilhos,
        abertura=barra.abertura,
        bps=bps,
        cobranca=cfg.custos().cobranca(TIPO_CUSTO_ABERTURA),
        pedida=pedida,
        ordem=ordem,
        parcial=parcial,
    )


def comprar_posicao(
    ativo: str,
    quantidade: int,
    preco: Decimal,
    t: date,
    conta: Conta,
    *,
    classe: str,
    id_tese: str,
    aberta_em: date,
    conviccao: int,
    gatilhos: Gatilhos,
    abertura: Decimal | None,
    cobranca: Cobranca,
    bps: Decimal = ZERO,
    pedida: int | None = None,
    ordem: Ordem | None = None,
    parcial: str | None = None,
    ajuste_custo: Decimal = ZERO,
) -> Execucao:
    """A única fábrica de `Execucao` de compra de ação: compra `quantidade` de `ativo` a `preco` no pregão `t` com os
    emolumentos da `cobranca` (`Conta.comprar`, com a Tese, a abertura, a convicção e os
    gatilhos que a posição passa a ter e o `ajuste_custo` que entra só no custo médio, como o prêmio da opção
    exercida). Também a entrega do objeto no exercício (`backtest.exercicio`, `abertura=None`). `pedida` é a
    quantidade pedida (padrão: a comprada)."""
    bruto = financeiro(quantidade, preco)
    taxa = cobranca.custo(t, bruto)
    validada = classe_ir(classe)  # antes de mexer na Conta: classe desconhecida falha sem compra pela metade
    conta.comprar(
        ativo,
        quantidade,
        preco,
        taxa,
        classe=validada,
        id_tese=id_tese,
        aberta_em=aberta_em,
        conviccao=conviccao,
        gatilhos=gatilhos,
        ajuste_custo=ajuste_custo,
    )
    return Execucao(
        data=t,
        ativo=ativo,
        id_tese=id_tese,
        lado="compra",
        quantidade_pedida=quantidade if pedida is None else pedida,
        quantidade=quantidade,
        preco=preco,
        abertura=abertura,
        slippage_bps=bps,
        financeiro=bruto,
        custo=taxa,
        tipo_custo=cobranca.tipo,
        classe=validada,
        ordem=ordem,
        motivo_parcial=parcial,
    )


def _bps_do_ativo(ativo: str, visao: VisaoPregao, cfg: CfgBacktest) -> Decimal:
    """Slippage (bps) da faixa de liquidez do ativo: volume médio dos pregões antes de `visao.t`."""
    return slippage_bps(visao.volume_medio(ativo, cfg.execucao.janela_liquidez_pregoes), cfg.execucao.slippage_acoes)


def _quantidade_na_participacao(
    quantidade: int, barra: Barra, cfg: CfgBacktest, excedente: str
) -> tuple[int, str | None]:
    """`quantidade` limitada ao teto de participação no pregão, com o motivo do corte (`excedente` diz o que acontece
    com o que passou: "sem execução" numa Ordem, "ficam agendadas" numa saída)."""
    teto = limite_participacao(barra.quantidade, cfg)
    if teto >= quantidade:
        return quantidade, None
    return teto, f"participação: até {teto} de {barra.quantidade} negociadas; {quantidade - teto} {excedente}"


# --- vendas: Ordem de fechamento e saídas que não vêm de uma Ordem -------------------------------------------------


def _quantidade_da_saida(
    posicao: Posicao, barra: Barra, conta: Conta, cfg: CfgBacktest, excedente: str
) -> tuple[int, str | None]:
    """Quanto da posição inteira sai no pregão: das ações livres (as cobertas por venda coberta ficam), os lotes
    inteiros limitados ao teto de participação, mais (sem fracionário) o resto abaixo do lote, que vai junto no
    fracionário (ver o módulo)."""
    livres = conta.acoes_livres(posicao.ativo)
    resto = 0 if cfg.lote.fracionario else livres % cfg.lote.padrao
    quantidade, parcial = _quantidade_na_participacao(livres - resto, barra, cfg, excedente)
    return quantidade + resto, parcial


def vender_posicao(
    posicao: Posicao,
    quantidade: int,
    preco: Decimal,
    t: date,
    conta: Conta,
    *,
    motivo: MotivoSaida,
    abertura: Decimal | None,
    bps: Decimal = ZERO,
    cobranca: Cobranca | None,
    ordem: Ordem | None = None,
    day_trade: bool = False,
    parcial: str | None = None,
) -> Execucao:
    """A única fábrica de `Execucao` de venda de ação: vende `quantidade` da `posicao` a `preco` no pregão `t`, com os
    emolumentos da `cobranca` (None: sem custo, como na deslistagem). Também a entrega
    do objeto no exercício (`backtest.exercicio`)."""
    bruto = financeiro(quantidade, preco)
    taxa = ZERO if cobranca is None else cobranca.custo(t, bruto)
    classe = classe_ir(posicao.classe)  # antes de mexer na Conta (Posicao.classe ainda é `str`)
    venda = conta.vender(posicao.ativo, quantidade, preco, taxa)
    return Execucao(
        data=t,
        ativo=posicao.ativo,
        id_tese=posicao.id_tese,
        lado="venda",
        quantidade_pedida=posicao.quantidade,
        quantidade=quantidade,
        preco=preco,
        abertura=abertura,
        slippage_bps=bps,
        financeiro=venda.financeiro,
        custo=taxa,
        tipo_custo=None if cobranca is None else cobranca.tipo,
        classe=classe,
        ordem=ordem,
        resultado=venda.resultado,
        motivo_parcial=parcial,
        motivo_saida=motivo,
        day_trade=day_trade,
    )


def _vender_no_leilao(
    posicao: Posicao,
    visao: VisaoPregao,
    conta: Conta,
    cfg: CfgBacktest,
    motivo: MotivoSaida,
    *,
    excedente: str,
    ordem: Ordem | None = None,
) -> Execucao | str:
    """Vende a posição inteira no leilão de abertura de `visao.t` (abertura menos o slippage, taxa de leilão, teto de
    participação). Devolve a `Execucao` (com `motivo_parcial` se a participação cortou) ou, se nada executou, o
    motivo."""
    barra = visao.barra(posicao.ativo)
    if barra is None or barra.negocios <= 0:
        return f"{posicao.ativo} sem negócio em {visao.t}"
    quantidade, parcial = _quantidade_da_saida(posicao, barra, conta, cfg, excedente)
    if quantidade <= 0:
        if conta.acoes_livres(posicao.ativo) <= 0:
            return f"as {posicao.quantidade} ações de {posicao.ativo} cobrem venda coberta"
        return parcial or "abaixo do lote mínimo"
    bps = _bps_do_ativo(posicao.ativo, visao, cfg)
    return vender_posicao(
        posicao,
        quantidade,
        preco_com_slippage(barra.abertura, bps, "venda"),
        visao.t,
        conta,
        motivo=motivo,
        abertura=barra.abertura,
        bps=bps,
        cobranca=cfg.custos().cobranca(TIPO_CUSTO_ABERTURA),
        ordem=ordem,
        parcial=parcial,
    )


class ResultadoGatilho(NamedTuple):
    """O que a venda pelo gatilho fez no pregão: a `execucao` (None se nada vendeu: a participação não deixou vender
    nem o lote mínimo, ou todas as ações cobrem venda coberta) e o que `resta` da posição (as ações livres que a
    participação cortou e as cobertas). Quem agenda a saída do resto para o leilão seguinte é o motor: uma saída não
    se perde."""

    execucao: Execucao | None
    resta: int


def executar_gatilho(
    posicao: Posicao, disparo: Disparo, barra: Barra, visao: VisaoPregao, conta: Conta, cfg: CfgBacktest
) -> ResultadoGatilho:
    """Vende a posição de ação pelo `disparo` de stop ou alvo sobre a própria `barra` dela no pregão `visao.t` (ver o
    módulo; só as ações livres). `resta` > 0 quando a participação cortou ou há ações cobertas: o resto é da saída
    agendada (motor)."""
    day_trade = posicao.aberta_em == visao.t
    quantidade, parcial = _quantidade_da_saida(posicao, barra, conta, cfg, "ficam agendadas")
    if quantidade <= 0:
        return ResultadoGatilho(None, posicao.quantidade)
    bps = ZERO
    preco = disparo.preco
    if disparo.motivo == "stop":
        bps = _bps_do_ativo(posicao.ativo, visao, cfg)
        preco = preco_com_slippage(preco, bps, "venda")
    preco = min(max(preco, barra.minima), barra.maxima)
    if disparo.na_abertura:
        tipo: TipoCusto = TIPO_CUSTO_ABERTURA
    else:
        tipo = TIPO_CUSTO_DAY_TRADE if day_trade else TIPO_CUSTO_INTRADIARIO
    resta = posicao.quantidade - quantidade
    execucao = vender_posicao(
        posicao,
        quantidade,
        preco,
        visao.t,
        conta,
        motivo=disparo.motivo,
        abertura=barra.abertura,
        bps=bps,
        cobranca=cfg.custos().cobranca(tipo),
        day_trade=day_trade,
        parcial=parcial,
    )
    return ResultadoGatilho(execucao, resta)


def executar_saida(saida: Saida, visao: VisaoPregao, conta: Conta, cfg: CfgBacktest) -> Execucao | SaidaAdiada | None:
    """Executa no leilão de abertura de `visao.t` a `saida` agendada (posição inteira, abertura menos o slippage).
    None se a posição já não existe (saiu por outro caminho); `SaidaAdiada` se não executou nada; uma `Execucao`
    com `motivo_parcial` se a participação cortou (o resto continua agendado)."""
    posicao = conta.posicoes.get(saida.ativo)
    if posicao is None:
        return None
    if saida.agendada_em >= visao.t:
        raise ValueError(f"saída agendada em {saida.agendada_em} não executa em {visao.t}: só no pregão seguinte")
    venda = _vender_no_leilao(posicao, visao, conta, cfg, saida.motivo, excedente="ficam agendadas")
    return SaidaAdiada(saida, venda) if isinstance(venda, str) else venda


def liquidar_deslistado(posicao: Posicao, preco: Decimal, t: date, conta: Conta) -> Execucao:
    """Liquida a posição inteira de um ativo deslistado pelo último preço negociado (no tick), sem custo
    (`backtest.eventos`)."""
    return vender_posicao(
        posicao,
        posicao.quantidade,
        preco.quantize(CENTAVO),
        t,
        conta,
        motivo="deslistagem",
        abertura=None,
        cobranca=None,
    )
