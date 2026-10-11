"""Execução das estruturas de opções no leilão de abertura (`backtest.estruturas`; RF-11, RF-21).

Só executam no leilão de abertura de um pregão com negócio em **todas** as séries da estrutura (`abrir_estrutura`,
`fechar_estrutura`); sem negócio, a abertura não executa e o encerramento fica agendado até haver negócio (o motor).
Preço = abertura da série ± `max(1 tick, k × abertura)`, com `k` da faixa do volume financeiro médio da série
(`config/backtest.yaml`, `opcoes.slippage`), no tick contra a Ordem (a venda nunca abaixo de R$ 0,01); custo = taxa de
opções (`opcao`, ou `opcao_day_trade` no encerramento no pregão da abertura) sobre o prêmio; quantidade em múltiplos
do lote de opções, a mesma em todas as pernas, limitada pela participação de cada série, pelas ações livres (venda
coberta) e pelo caixa livre (débito das pernas e caixa reservado). O `slippage_bps` de uma perna é o slippage efetivo
sobre a abertura.

As execuções das pernas são `Execucao`s de classe `opcao` (`painel.CLASSE_OPCAO`) com `ativo` = ticker da série,
todas de `execucao_de_perna` (também o vencimento, o exercício e a liquidação de `backtest.exercicio`); a venda que
abre uma perna vendida não tem `resultado` (realiza no encerramento, ver `backtest.ir`), e o encerramento de uma perna
vendida é uma compra com `resultado`. O caixa de uma negociação é sempre `Execucao.fluxo`: o teste do caixa monta as
execuções hipotéticas das pernas com a mesma fábrica e soma o fluxo delas.
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass, replace
from datetime import date
from decimal import ROUND_CEILING, ROUND_FLOOR, Decimal

from mercado.backtest.config import CfgBacktest, FaixaSlippageOpcao
from mercado.backtest.conta import ZERO, Conta, financeiro
from mercado.backtest.estruturas import Estrutura, Perna, Sinal
from mercado.backtest.execucao import (
    BPS,
    TIPO_CUSTO_OPCAO,
    TIPO_CUSTO_OPCAO_DAY_TRADE,
    Execucao,
    Lado,
    MotivoSaida,
    NaoExecutada,
)
from mercado.backtest.ordens import Ordem
from mercado.backtest.painel import CLASSE_OPCAO, Barra, SerieOpcao, VisaoPregao
from mercado.backtest.risco import AberturaEstrutura, arredondar_ao_lote_de_opcoes
from mercado.regras.custos import CENTAVO, Cobranca


def k_slippage_opcao(volume_medio: Decimal, faixas: tuple[FaixaSlippageOpcao, ...]) -> Decimal:
    """`k` (fração do prêmio) da primeira faixa (em ordem decrescente) cujo `volume_minimo` o volume médio alcança."""
    for faixa in faixas:
        if volume_medio >= faixa.volume_minimo:
            return faixa.k
    raise ValueError(f"nenhuma faixa de slippage de opções cobre o volume {volume_medio}")


def preco_opcao(abertura: Decimal, k: Decimal, lado: Lado) -> Decimal:
    """Abertura da série ± `max(1 tick, k × abertura)`, no tick contra a Ordem; a venda nunca abaixo de 1 tick."""
    slippage = max(CENTAVO, abertura * k)
    if lado == "compra":
        return (abertura + slippage).quantize(CENTAVO, rounding=ROUND_CEILING)
    return max((abertura - slippage).quantize(CENTAVO, rounding=ROUND_FLOOR), CENTAVO)


def lado_da_perna(sinal: Sinal, *, encerrando: bool) -> Lado:
    """O lado da negociação de uma perna: abrir compra a comprada e vende a vendida; encerrar inverte."""
    return "compra" if (sinal == 1) != encerrando else "venda"


def execucao_de_perna(
    ticker: str,
    lado: Lado,
    quantidade: int,
    preco: Decimal,
    t: date,
    cobranca: Cobranca | None,
    *,
    id_tese: str,
    pedida: int,
    abertura: Decimal | None = None,
    slippage_bps: Decimal = ZERO,
    ordem: Ordem | None = None,
    motivo: MotivoSaida | None = None,
    parcial: str | None = None,
    day_trade: bool = False,
) -> Execucao:
    """A única fábrica de `Execucao` de perna de opção (a abertura e o encerramento no leilão, o exercício, o pó e a
    liquidação pelo intrínseco): `quantidade` × `preco` com os emolumentos da `cobranca` (None, ou
    financeiro zero: sem custo). O caixa da negociação é `Execucao.fluxo`;
    o `resultado` de um encerramento quem preenche é quem encerra (`resultado_do_encerramento`)."""
    bruto = financeiro(quantidade, preco)
    cobrada = cobranca if bruto > 0 else None
    return Execucao(
        data=t,
        ativo=ticker,
        id_tese=id_tese,
        lado=lado,
        quantidade_pedida=pedida,
        quantidade=quantidade,
        preco=preco,
        abertura=abertura,
        slippage_bps=slippage_bps,
        financeiro=bruto,
        custo=ZERO if cobrada is None else cobrada.custo(t, bruto),
        tipo_custo=None if cobrada is None else cobrada.tipo,
        classe=CLASSE_OPCAO,
        ordem=ordem,
        motivo_parcial=parcial,
        motivo_saida=motivo,
        day_trade=day_trade,
    )


@dataclass(frozen=True)
class _PernaNoLeilao:
    serie: SerieOpcao
    lado: Lado
    """O lado da negociação no leilão (o da perna na abertura, o inverso no encerramento)."""
    barra: Barra
    preco: Decimal

    def bps(self) -> Decimal:
        return (abs(self.preco - self.barra.abertura) / self.barra.abertura * BPS).quantize(CENTAVO)

    def executar(
        self,
        quantidade: int,
        t: date,
        cobranca: Cobranca,
        *,
        id_tese: str,
        pedida: int,
        ordem: Ordem | None,
        parcial: str | None,
        motivo: MotivoSaida | None = None,
        day_trade: bool = False,
    ) -> Execucao:
        """A negociação da perna no leilão (o resultado do encerramento quem calcula é `fechar_estrutura`)."""
        return execucao_de_perna(
            self.serie.ticker,
            self.lado,
            quantidade,
            self.preco,
            t,
            cobranca,
            id_tese=id_tese,
            pedida=pedida,
            abertura=self.barra.abertura,
            slippage_bps=self.bps(),
            ordem=ordem,
            motivo=motivo,
            parcial=parcial,
            day_trade=day_trade,
        )


def _pernas_no_leilao(
    pernas: tuple[tuple[SerieOpcao, Sinal], ...], visao: VisaoPregao, cfg: CfgBacktest, *, encerrando: bool
) -> list[_PernaNoLeilao] | str:
    """O preço de cada perna no leilão de `visao.t` (encerrar inverte o lado), ou o motivo se alguma não negociou."""
    saida: list[_PernaNoLeilao] = []
    for serie, sinal in pernas:
        barra = visao.barra(serie.chave)
        if barra is None or barra.negocios <= 0:
            return f"{serie.ticker} sem negócio em {visao.t}"
        lado = lado_da_perna(sinal, encerrando=encerrando)
        volume = visao.volume_medio(serie.chave, cfg.execucao.janela_liquidez_pregoes)
        k = k_slippage_opcao(volume, cfg.opcoes.slippage)
        saida.append(_PernaNoLeilao(serie, lado, barra, preco_opcao(barra.abertura, k, lado)))
    return saida


def _fluxo(pernas: list[_PernaNoLeilao], quantidade: int, t: date, cobranca: Cobranca, id_tese: str) -> Decimal:
    """Caixa líquido das pernas a `quantidade` (negativo = débito), antes de executar (o teste do caixa): a soma do
    `Execucao.fluxo` das execuções que o leilão faria, montadas pela mesma fábrica."""
    return sum(
        (
            perna.executar(quantidade, t, cobranca, id_tese=id_tese, pedida=quantidade, ordem=None, parcial=None).fluxo
            for perna in pernas
        ),
        ZERO,
    )


def _participacao_das_pernas(
    pernas: list[_PernaNoLeilao], quantidade: int, cfg: CfgBacktest, excedente: str
) -> tuple[int, list[str]]:
    motivos: list[str] = []
    for perna in pernas:
        teto = arredondar_ao_lote_de_opcoes(perna.barra.quantidade * cfg.execucao.participacao_max, cfg.opcoes.lote)
        if teto < quantidade:
            motivos.append(
                f"participação: até {teto} de {perna.barra.quantidade} negociadas em {perna.serie.ticker}; "
                f"{quantidade - teto} {excedente}"
            )
            quantidade = teto
    return quantidade, motivos


def _maximo_pelo_caixa(quantidade: int, lote: int, cabe: Callable[[int], bool]) -> int:
    """A maior quantidade até `quantidade` que `cabe` no caixa: `quantidade` (toda, mesmo fora do lote: o resto de uma
    estrutura depois de um grupamento) ou, descendo, o maior múltiplo do `lote` abaixo dela (0 se nenhum cabe)."""
    while quantidade > 0 and not cabe(quantidade):
        quantidade = arredondar_ao_lote_de_opcoes(quantidade - 1, lote)
    return quantidade


def abrir_estrutura(
    aceita: AberturaEstrutura, visao: VisaoPregao, conta: Conta, cfg: CfgBacktest
) -> tuple[Execucao, ...] | NaoExecutada:
    """Abre no leilão de `visao.t` a estrutura de `aceita` (ver o módulo): todas as pernas na mesma quantidade, ou
    nenhuma."""
    ordem, t, pedida = aceita.ordem, visao.t, aceita.quantidade
    if ordem.data_decisao >= t:
        raise ValueError(f"Ordem de {ordem.data_decisao} não pode executar em {t}: só no pregão seguinte")
    pernas = _pernas_no_leilao(aceita.pernas, visao, cfg, encerrando=False)
    if isinstance(pernas, str):
        return NaoExecutada(t, ordem, pedida, pernas)
    lote, cobranca = cfg.opcoes.lote, cfg.custos().cobranca(TIPO_CUSTO_OPCAO)
    quantidade, motivos = _participacao_das_pernas(pernas, pedida, cfg, "sem execução")
    if ordem.instrumento == "venda_coberta":
        livres = arredondar_ao_lote_de_opcoes(conta.acoes_livres(ordem.ativo), lote)
        if livres < quantidade:
            motivos.append(f"ações livres de {ordem.ativo}: {livres}; {quantidade - livres} sem execução")
            quantidade = livres
    pelo_caixa = _maximo_pelo_caixa(
        quantidade,
        lote,
        lambda q: conta.caixa_livre + _fluxo(pernas, q, t, cobranca, ordem.id_tese) >= aceita.reserva_unitaria * q,
    )
    if pelo_caixa < quantidade:
        motivos.append(f"caixa livre insuficiente: {quantidade - pelo_caixa} sem execução")
        quantidade = pelo_caixa
    parcial = "; ".join(motivos) or None
    if quantidade < lote:
        return NaoExecutada(t, ordem, pedida, parcial or f"abaixo do lote de opções ({lote})")
    execucoes = tuple(
        perna.executar(
            quantidade,
            t,
            cobranca,
            id_tese=ordem.id_tese,
            ordem=ordem,
            parcial=parcial,
            pedida=pedida,
        )
        for perna in pernas
    )
    estrutura = Estrutura(
        id_tese=ordem.id_tese,
        instrumento=ordem.instrumento,
        objeto=ordem.ativo,
        pernas=tuple(
            Perna(serie, sinal, x.valor_liquido / quantidade)
            for (serie, sinal), x in zip(aceita.pernas, execucoes, strict=True)
        ),
        quantidade=quantidade,
        aberta_em=t,
        conviccao=ordem.conviccao,
        gatilhos=ordem.gatilhos,
        reserva_unitaria=aceita.reserva_unitaria,
    )
    conta.abrir_estrutura(estrutura, sum((x.fluxo for x in execucoes), ZERO))
    return execucoes


def resultado_do_encerramento(perna: Perna, quantidade: int, valor: Decimal, taxa: Decimal) -> Decimal:
    """Resultado de encerrar `quantidade` da perna recebendo (comprada) ou pagando (vendida) `valor` com `taxa`: o
    titular ganha valor − taxa − custo; o lançador, o prêmio recebido − valor − taxa."""
    base = quantidade * perna.premio_medio
    return valor - taxa - base if perna.comprada else base - valor - taxa


def fechar_estrutura(
    estrutura: Estrutura,
    visao: VisaoPregao,
    conta: Conta,
    cfg: CfgBacktest,
    motivo: MotivoSaida,
    *,
    ordem: Ordem | None = None,
) -> tuple[Execucao, ...] | str:
    """Encerra no leilão de `visao.t` as pernas da `estrutura` (vende as compradas, recompra as vendidas), na mesma
    quantidade, toda ou o que a participação e o caixa deixarem (o resto fica com quem chamou agendar). Devolve as
    execuções ou o motivo de não ter executado nada."""
    t, lote = visao.t, cfg.opcoes.lote
    pernas = _pernas_no_leilao(tuple((p.serie, p.sinal) for p in estrutura.pernas), visao, cfg, encerrando=True)
    if isinstance(pernas, str):
        return pernas
    total = estrutura.quantidade
    quantidade, motivos = _participacao_das_pernas(pernas, total, cfg, "ficam agendadas")
    day_trade = estrutura.aberta_em == t
    cobranca = cfg.custos().cobranca(TIPO_CUSTO_OPCAO_DAY_TRADE if day_trade else TIPO_CUSTO_OPCAO)
    pelo_caixa = _maximo_pelo_caixa(
        quantidade,
        lote,
        lambda q: (
            conta.caixa_livre + estrutura.reserva_unitaria * q + _fluxo(pernas, q, t, cobranca, estrutura.id_tese) >= 0
        ),
    )
    if pelo_caixa < quantidade:
        motivos.append(f"caixa livre insuficiente para a recompra: {quantidade - pelo_caixa} ficam agendadas")
        quantidade = pelo_caixa
    parcial = "; ".join(motivos) or None
    if quantidade <= 0:
        return parcial or "nada a encerrar"
    execucoes = []
    for perna, original in zip(pernas, estrutura.pernas, strict=True):
        x = perna.executar(
            quantidade,
            t,
            cobranca,
            id_tese=estrutura.id_tese,
            ordem=ordem,
            motivo=motivo,
            parcial=parcial,
            pedida=total,
            day_trade=day_trade,
        )
        execucoes.append(replace(x, resultado=resultado_do_encerramento(original, quantidade, x.financeiro, x.custo)))
    conta.reduzir_estrutura(estrutura.id_tese, quantidade, sum((x.fluxo for x in execucoes), ZERO))
    return tuple(execucoes)
