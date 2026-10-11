"""Vencimento, exercício, exercício antecipado e liquidação das estruturas de opções (passo 6; `backtest.estruturas`).

- **Vencimento** (`vencer`, no pregão do DATVEN da série, ou no primeiro pregão processado depois dele): cada perna é
  exercida se estiver ≥ R$ 0,01 dentro do dinheiro pelo fechamento do objeto no vencimento, pela regra da época
  (`regras.opcoes.exercicio_no_vencimento`; antes de mai/2021 o exercício era manual e fica marcado como modelado),
  e vira pó caso contrário (encerrada a zero: o titular perde o prêmio, o lançador o ganha). A decisão de cada perna
  é tomada uma vez, com o strike no centavo (meio para cima: a base traz strikes ajustados com 10 casas), e a mesma
  decisão dá o desfecho, o motivo e o preço da perna. O exercício entrega o objeto ao strike com o custo de exercício
  (a taxa `exercicio` sobre strike × quantidade): a call comprada compra as ações (se o caixa livre pagar), a put
  comprada vende ações livres (se houver), a venda coberta vende as ações cobertas e a put coberta compra com o
  caixa reservado. O prêmio vai para o custo ou o preço do objeto (IN 1.585, art. 60, como `ir.valor_com_premio`):
  a perna sai com resultado zero e o resultado da venda do objeto (ou o custo médio da compra) leva o prêmio. Quando
  o exercício físico pediria o que a Conta não tem (call sem caixa, put sem ações livres; venda a descoberto é
  proibida) e nas travas (as duas pernas, sempre), a perna é **liquidada pelo intrínseco**: encerrada ao valor
  intrínseco, com a taxa de opções, como quem vende/recompra a série no vencimento. A put coberta sem caixa para o
  exercício (só se a invariante de caixa reservado quebrou) também é liquidada assim, registrada como liquidação.
- **Exercício antecipado** (`exercer_antecipado`, na data-com de um provento em dinheiro do objeto): a call
  americana da venda coberta é exercida quando o provento por ação supera o valor extrínseco dela
  (`regras.opcoes.exercicio_antecipado_por_dividendo`, com o preço da marcação do pregão); as ações cobertas saem ao
  strike antes do fechamento da data-com, então a Conta não tem direito ao provento.
- **Liquidação** (`liquidar_estrutura`): todas as pernas pelo intrínseco a um preço do objeto (a deslistagem do
  objeto, sem custo).

As pernas encerradas são `Execucao`s de `execucao_opcoes.execucao_de_perna` (a mesma fábrica do leilão), com
`abertura=None`: não foram negociadas no pregão e não pareiam em day trade no IR. O caixa de cada uma é
`Execucao.fluxo`; a estrutura sai da Conta na mesma operação que encerra as pernas.
"""

from __future__ import annotations

from collections.abc import Iterable, Sequence
from dataclasses import dataclass, replace
from datetime import date
from decimal import ROUND_HALF_UP, Decimal
from typing import Literal

from mercado.backtest.config import CfgBacktest
from mercado.backtest.conta import ZERO, Conta, financeiro
from mercado.backtest.estruturas import Estrutura, Perna
from mercado.backtest.execucao import (
    TIPO_CUSTO_EXERCICIO,
    TIPO_CUSTO_OPCAO,
    EntregaExercicio,
    Execucao,
    MotivoSaida,
    comprar_posicao,
    vender_posicao,
)
from mercado.backtest.execucao_opcoes import execucao_de_perna, lado_da_perna, resultado_do_encerramento
from mercado.backtest.marcacao import marcar
from mercado.backtest.ordens import Gatilhos
from mercado.backtest.painel import ProventoEmDinheiro, VisaoPregao
from mercado.regras.custos import CENTAVO, Cobranca, TabelaCustos
from mercado.regras.opcoes import (
    DecisaoExercicio,
    exercicio_antecipado_por_dividendo,
    exercicio_no_vencimento,
    valor_intrinseco,
)

DesfechoPerna = Literal["exercicio", "po", "liquidada"]
TipoFatoOpcao = Literal["vencimento", "exercicio_antecipado", "liquidacao_opcoes"]
"""Os tipos de evento da trilha dos fatos de opções (`motor.TipoEvento` é composto com eles)."""


@dataclass(frozen=True)
class FatoOpcao:
    """O que aconteceu com uma estrutura no vencimento, no exercício antecipado ou numa liquidação: as execuções
    (pernas encerradas e o objeto entregue) e, por perna, a decisão e o desfecho."""

    estrutura: Estrutura
    tipo: TipoFatoOpcao
    fechamento_objeto: Decimal
    desfechos: tuple[tuple[Perna, DecisaoExercicio, DesfechoPerna], ...]
    execucoes: tuple[Execucao, ...]
    detalhe: str = ""


def _strike(perna: Perna) -> Decimal:
    """O strike no centavo (meio para cima), o mesmo na decisão, no preço da perna e na entrega do objeto."""
    return perna.serie.strike.quantize(CENTAVO, rounding=ROUND_HALF_UP)


def _decisoes(estrutura: Estrutura, fechamento_objeto: Decimal) -> tuple[DecisaoExercicio, ...]:
    """Exercício ou pó de cada perna pelo `fechamento_objeto`, decidido uma vez (ver o módulo)."""
    return tuple(
        exercicio_no_vencimento(perna.serie.tipo, _strike(perna), fechamento_objeto, estrutura.vencimento)
        for perna in estrutura.pernas
    )


def _encerrar_perna(
    estrutura: Estrutura,
    perna: Perna,
    preco: Decimal,
    t: date,
    *,
    motivo: MotivoSaida,
    cobranca: Cobranca | None,
    resultado: Decimal | None = None,
) -> Execucao:
    """A execução que tira a perna inteira a `preco` por unidade (venda da comprada, compra da vendida); `resultado`
    explícito no exercício físico (zero: o prêmio vai para o objeto)."""
    q = estrutura.quantidade
    x = execucao_de_perna(
        perna.serie.ticker,
        lado_da_perna(perna.sinal, encerrando=True),
        q,
        preco,
        t,
        cobranca,
        id_tese=estrutura.id_tese,
        pedida=q,
        motivo=motivo,
    )
    return replace(
        x, resultado=resultado_do_encerramento(perna, q, x.financeiro, x.custo) if resultado is None else resultado
    )


def _liquidar_pernas(
    estrutura: Estrutura,
    decisoes: Sequence[DecisaoExercicio],
    t: date,
    conta: Conta,
    *,
    cobranca: Cobranca | None,
    motivo_itm: MotivoSaida,
) -> list[Execucao]:
    """Encerra todas as pernas pelo intrínseco das `decisoes` (pó, a zero, nas que não exercem) e tira a estrutura da
    Conta com o fluxo líquido (a reserva liberada paga a perna vendida)."""
    execucoes = [
        _encerrar_perna(
            estrutura,
            perna,
            decisao.intrinseco.quantize(CENTAVO, rounding=ROUND_HALF_UP) if decisao.exerce else ZERO,
            t,
            motivo=motivo_itm if decisao.exerce else "po",
            cobranca=cobranca,
        )
        for perna, decisao in zip(estrutura.pernas, decisoes, strict=True)
    ]
    conta.reduzir_estrutura(estrutura.id_tese, estrutura.quantidade, sum((x.fluxo for x in execucoes), ZERO))
    return execucoes


def liquidar_estrutura(
    estrutura: Estrutura, fechamento_objeto: Decimal, t: date, conta: Conta, detalhe: str
) -> FatoOpcao:
    """Liquida a estrutura pelo intrínseco ao último preço do objeto, sem custo (objeto deslistado)."""
    execucoes = _liquidar_pernas(
        estrutura, _decisoes(estrutura, fechamento_objeto), t, conta, cobranca=None, motivo_itm="deslistagem"
    )
    return FatoOpcao(estrutura, "liquidacao_opcoes", fechamento_objeto, (), tuple(execucoes), detalhe)


def _fechamento_objeto(visao: VisaoPregao, objeto: str, ate: date) -> tuple[Decimal, str]:
    barra = visao.ultima_barra(objeto, ate=ate)
    if barra is None:
        raise RuntimeError(f"{objeto} sem nenhum preço até {ate}: sem fechamento para o exercício")
    return barra.fechamento, barra.classe


def _entregar_objeto(
    estrutura: Estrutura,
    perna: Perna,
    t: date,
    conta: Conta,
    classe_objeto: str,
    fechamento_objeto: Decimal,
    *,
    motivo: MotivoSaida,
    custos: TabelaCustos,
) -> list[Execucao]:
    """Exercício físico da única perna, numa operação só: tira a estrutura da Conta (liberando a reserva e as ações
    cobertas), encerra a perna a zero com resultado zero e compra ou vende o objeto ao strike com o custo de
    exercício, com o prêmio no custo ou no preço (IN 1.585, art. 60). A execução do objeto leva a
    `EntregaExercicio` (a estrutura e o `fechamento_objeto` da decisão: o valor econômico da entrega nos trades)."""
    q, strike, objeto = estrutura.quantidade, _strike(perna), estrutura.objeto
    entregue = EntregaExercicio(estrutura.id_tese, fechamento_objeto)
    conta.reduzir_estrutura(estrutura.id_tese, q, ZERO)
    zerada = _encerrar_perna(estrutura, perna, ZERO, t, motivo=motivo, cobranca=None, resultado=ZERO)
    premio = q * perna.premio_medio * perna.sinal  # pago (+, titular) ou recebido (−, lançador)
    compra = (perna.serie.tipo == "call") == perna.comprada  # titular de call e lançador de put compram
    if compra:
        atual = conta.posicoes.get(objeto)
        entrega = comprar_posicao(
            objeto,
            q,
            strike,
            t,
            conta,
            classe=classe_objeto,
            id_tese=estrutura.id_tese if atual is None else atual.id_tese,
            aberta_em=t if atual is None else atual.aberta_em,
            conviccao=estrutura.conviccao if atual is None else atual.conviccao,
            gatilhos=Gatilhos() if atual is None else atual.gatilhos,
            abertura=None,
            cobranca=custos.cobranca(TIPO_CUSTO_EXERCICIO),
            ajuste_custo=premio,  # valor_com_premio("compra", ...): o prêmio pago soma, o recebido abate
        )
        # A posição continua da Tese que já a tinha; a execução é da estrutura exercida (como na venda abaixo).
        return [zerada, replace(entrega, id_tese=estrutura.id_tese, entrega_exercicio=entregue)]
    posicao = conta.posicoes[objeto]
    venda = vender_posicao(
        posicao, q, strike, t, conta, motivo=motivo, abertura=None, cobranca=custos.cobranca(TIPO_CUSTO_EXERCICIO)
    )
    if venda.resultado is None:
        raise RuntimeError(f"entrega de {q} {objeto} no exercício da Tese {estrutura.id_tese} sem resultado da venda")
    # valor_com_premio("venda", ...): o prêmio recebido (lançador de call) soma ao preço, o pago (titular de put) sai.
    return [
        zerada,
        replace(venda, id_tese=estrutura.id_tese, resultado=venda.resultado - premio, entrega_exercicio=entregue),
    ]


def _com_series_atuais(estrutura: Estrutura, visao: VisaoPregao) -> Estrutura:
    """A estrutura com a série de cada perna na linha mais recente até `visao.t` (a B3 ajusta strikes)."""
    return replace(estrutura, pernas=tuple(replace(p, serie=visao.opcao(p.chave) or p.serie) for p in estrutura.pernas))


def vencer(estrutura: Estrutura, visao: VisaoPregao, conta: Conta, cfg: CfgBacktest) -> FatoOpcao:
    """Vencimento da `estrutura` (ver o módulo), no pregão `visao.t` (o do vencimento, ou o primeiro depois dele), com
    os custos da configuração da Rodada (`cfg.custos()`, como `exercer_antecipado` e as execuções)."""
    custos = cfg.custos()
    t, vencimento = visao.t, estrutura.vencimento
    if vencimento > t:
        raise ValueError(f"estrutura {estrutura.id_tese} vence em {vencimento}, não em {t}")
    fechamento, classe_objeto = _fechamento_objeto(visao, estrutura.objeto, vencimento)
    estrutura = _com_series_atuais(estrutura, visao)
    decisoes = _decisoes(estrutura, fechamento)
    if estrutura.instrumento in ("trava_alta", "trava_baixa"):
        execucoes = _liquidar_pernas(
            estrutura, decisoes, t, conta, cobranca=custos.cobranca(TIPO_CUSTO_OPCAO), motivo_itm="exercicio"
        )
        desfechos: tuple[tuple[Perna, DecisaoExercicio, DesfechoPerna], ...] = tuple(
            (perna, decisao, "liquidada" if decisao.exerce else "po")
            for perna, decisao in zip(estrutura.pernas, decisoes, strict=True)
        )
        return FatoOpcao(estrutura, "vencimento", fechamento, desfechos, tuple(execucoes))
    (perna,), (decisao,) = estrutura.pernas, decisoes
    if not decisao.exerce:
        execucoes = _liquidar_pernas(estrutura, decisoes, t, conta, cobranca=None, motivo_itm="exercicio")
        return FatoOpcao(estrutura, "vencimento", fechamento, ((perna, decisao, "po"),), tuple(execucoes))
    falta = _falta_para_o_exercicio(estrutura, _strike(perna), t, conta, custos)
    if falta is not None:
        execucoes = _liquidar_pernas(
            estrutura, decisoes, t, conta, cobranca=custos.cobranca(TIPO_CUSTO_OPCAO), motivo_itm="exercicio"
        )
        return FatoOpcao(estrutura, "vencimento", fechamento, ((perna, decisao, "liquidada"),), tuple(execucoes), falta)
    execucoes = _entregar_objeto(
        estrutura, perna, t, conta, classe_objeto, fechamento, motivo="exercicio", custos=custos
    )
    return FatoOpcao(estrutura, "vencimento", fechamento, ((perna, decisao, "exercicio"),), tuple(execucoes))


def _falta_para_o_exercicio(
    estrutura: Estrutura, strike: Decimal, t: date, conta: Conta, custos: TabelaCustos
) -> str | None:
    """O que a Conta não tem para o exercício físico da perna única (None se tem tudo; ver o módulo)."""
    q = estrutura.quantidade
    bruto = financeiro(q, strike)
    total = bruto + custos.cobranca(TIPO_CUSTO_EXERCICIO).custo(t, bruto)
    match estrutura.instrumento:
        case "call" if conta.caixa_livre < total:
            return f"caixa livre {conta.caixa_livre} não paga o exercício ({total})"
        case "put" if conta.acoes_livres(estrutura.objeto) < q:
            return f"sem {q} ações livres de {estrutura.objeto} para entregar"
        case "put_coberta" if conta.caixa_livre + estrutura.reserva < total:
            return f"caixa livre com a reserva {conta.caixa_livre + estrutura.reserva} não paga o exercício ({total})"
    return None


def provento_na_data_com(proventos: Iterable[ProventoEmDinheiro]) -> Decimal:
    """O provento em dinheiro por ação (bruto) somado dos eventos da mesma data-com."""
    return sum((p.valor for p in proventos), ZERO)


def exercer_antecipado(
    estrutura: Estrutura, visao: VisaoPregao, conta: Conta, cfg: CfgBacktest, provento_por_acao: Decimal
) -> FatoOpcao | None:
    """Exercício antecipado da call americana de uma venda coberta na data-com (`visao.t`) de um provento em dinheiro
    do objeto, se o provento supera o valor extrínseco dela (ver o módulo); None se não exerce."""
    t = visao.t
    if estrutura.instrumento != "venda_coberta" or estrutura.vencimento <= t:
        return None
    estrutura = _com_series_atuais(estrutura, visao)
    (perna,) = estrutura.pernas
    serie = perna.serie
    if serie.estilo != "americana":
        return None
    fechamento, classe_objeto = _fechamento_objeto(visao, estrutura.objeto, t)
    preco = marcar(serie, visao, cfg.opcoes).preco
    strike = _strike(perna)
    if not exercicio_antecipado_por_dividendo(provento_por_acao, preco, strike, fechamento):
        return None
    intrinseco = valor_intrinseco("call", strike, fechamento)
    decisao = DecisaoExercicio(exerce=True, intrinseco=intrinseco, automatico=False)
    execucoes = _entregar_objeto(
        estrutura, perna, t, conta, classe_objeto, fechamento, motivo="exercicio_antecipado", custos=cfg.custos()
    )
    detalhe = f"provento {provento_por_acao} por ação > extrínseco {max(preco - intrinseco, ZERO)} (call a {preco})"
    return FatoOpcao(
        estrutura, "exercicio_antecipado", fechamento, ((perna, decisao, "exercicio"),), tuple(execucoes), detalhe
    )
