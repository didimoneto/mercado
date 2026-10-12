"""Regras de risco das estruturas de opções (`backtest.estruturas`): validação e dimensionamento das Ordens de opções
em D, chamadas por `risco.avaliar_ordem` (os tipos, o `Comprometido` e o dimensionamento pelo menor limite são os de
`backtest.risco`). Uma estrutura por Tese, identificada pelo `id_tese` da Ordem:

- `abrir`: o `ativo` é o objeto, que precisa ser objeto de opções do Universo em D; cada série da Ordem é resolvida
  para a série viva em D (`VisaoPregao.serie_opcao`; vencimento depois de D) e as pernas seguem o desenho do
  instrumento (`estruturas.montar_pernas`). Prêmio de referência de cada perna = a marcação de D
  (`backtest.marcacao`). Stop e alvo pelo objeto (fechamento de D) ou pelo prêmio (o da perna; na venda coberta e
  na put coberta, o da perna vendida; nas travas de débito, o prêmio líquido compradas − vendidas; nas de crédito,
  alta com puts e baixa com calls, o custo de recompra vendidas − compradas), no sentido de
  `estruturas.alta_do_gatilho` (a venda coberta, a put coberta e a trava de crédito pelo prêmio ganham com a queda).
- Dimensionamento, em unidades e em múltiplos do lote de opções: o menor entre risco da operação ÷ perda por
  unidade (a perda até o stop pelo prêmio, ou a perda máxima no vencimento, `estruturas.perda_maxima_unitaria`; a
  venda coberta não tem: o risco é o das ações); prêmio ≤ `premio_opcao_max` do patrimônio por operação e a soma
  dos prêmios das opções compradas ≤ `teto_premio_opcoes` (sobre o débito líquido); caixa livre para o débito e o
  caixa reservado (put coberta, trava de crédito); e os limites do instrumento (`_limites_do_instrumento`): teto por
  ativo para a put coberta (strike × quantidade é exposição ao objeto) e ações livres do objeto para a venda coberta.
- `fechar`: encerra todas as pernas da estrutura da Tese (a quantidade toda); `ajustar`: os gatilhos dela (nulo
  mantém), coerentes com a referência de D.
"""

from __future__ import annotations

from collections.abc import Callable, Mapping, Sequence
from dataclasses import replace
from datetime import date
from decimal import Decimal

from mercado.backtest.config import CfgBacktest
from mercado.backtest.conta import ZERO, Conta
from mercado.backtest.estruturas import (
    Estrutura,
    Sinal,
    alta_do_gatilho,
    montar_pernas,
    perda_maxima_unitaria,
    premio_de_referencia,
    premio_investido,
    premio_liquido,
    reserva_unitaria,
)
from mercado.backtest.marcacao import marcar
from mercado.backtest.ordens import Instrumento, Ordem, ReferenciaGatilho
from mercado.backtest.painel import SerieOpcao, VisaoPregao
from mercado.backtest.risco import (
    RISCO_DA_OPERACAO,
    AberturaEstrutura,
    AjusteEstrutura,
    Avaliacao,
    Comprometido,
    FechamentoEstrutura,
    LimitesConta,
    Recusada,
    arredondar_ao_lote_de_opcoes,
    dimensionar,
    gatilhos_fora_da_referencia,
    limites_da_conta,
)


def referencia_do_gatilho(
    instrumento: Instrumento,
    referencia: ReferenciaGatilho,
    pernas: tuple[tuple[SerieOpcao, Sinal], ...],
    premios: Mapping[str, Decimal],
    objeto: Decimal,
) -> tuple[Decimal, bool]:
    """O preço de referência dos gatilhos de uma estrutura e se ela ganha com a alta dele: o objeto, ou o prêmio
    (`estruturas.premio_de_referencia`: o da perna; nas travas, o débito ou, na de crédito, o custo de recompra)."""
    alta = alta_do_gatilho(instrumento, referencia, pernas[0][0].tipo)
    return (objeto if referencia == "objeto" else premio_de_referencia(instrumento, pernas, premios)), alta


def resolver_series(
    tickers: Sequence[str], objeto: str, serie_opcao: Callable[[str], SerieOpcao | None], t: date
) -> tuple[list[SerieOpcao], list[str]]:
    """As séries vivas em `t` de uma abertura sobre `objeto` (`serie_opcao` = `VisaoPregao.serie_opcao`) e o motivo de
    cada ticker que não serve: sem negócio até `t` (ou vencida), opção de outro objeto ou vencimento em `t` (sem pregão
    para executar). Fonte única do motor (`_avaliar_abertura_estrutura`, que recusa pelo primeiro motivo) e da
    validação da Decisão do analista (`analista.regras`, que mostra todos)."""
    series: list[SerieOpcao] = []
    motivos: list[str] = []
    for ticker in tickers:
        serie = serie_opcao(ticker)
        if serie is None:
            motivos.append(f"série {ticker} sem negócio até {t} (ou já vencida)")
        elif serie.objeto != objeto:
            motivos.append(f"série {ticker} é opção de {serie.objeto}, não de {objeto}")
        elif serie.vencimento <= t:
            motivos.append(f"série {ticker} vence em {serie.vencimento}: sem pregão para executar")
        else:
            series.append(serie)
    return series, motivos


def _perda_ate_o_stop(
    stop: Decimal | None, referencia_gatilho: ReferenciaGatilho, ref: Decimal, perda_maxima: Decimal, *, alta: bool
) -> Decimal:
    """Perda por unidade até o stop pelo prêmio (quem ganha com a alta: prêmio − stop; com a queda, como a opção
    vendida e a trava de crédito: stop − prêmio), sem passar da perda máxima; pelo objeto (ou sem stop), a perda
    máxima no vencimento."""
    if stop is None or referencia_gatilho != "premio":
        return perda_maxima
    ate_stop = ref - stop if alta else stop - ref
    return min(ate_stop, perda_maxima) if perda_maxima > 0 else ate_stop


def avaliar_estrutura(
    ordem: Ordem,
    visao: VisaoPregao,
    conta: Conta,
    cfg: CfgBacktest,
    *,
    precos: Mapping[str, Decimal],
    comprometido: Comprometido,
) -> Avaliacao:
    """Valida e dimensiona a Ordem de opções `ordem` em `visao.t` (ver o módulo e `risco.avaliar_ordem`)."""
    if ordem.acao == "abrir":
        return _avaliar_abertura_estrutura(ordem, visao, conta, cfg, precos=precos, comprometido=comprometido)
    estrutura = conta.estruturas.get(ordem.id_tese)
    if estrutura is None or estrutura.instrumento != ordem.instrumento or estrutura.objeto != ordem.ativo:
        return Recusada(
            ordem, f"sem estrutura {ordem.instrumento} em {ordem.ativo} da Tese {ordem.id_tese} para {ordem.acao}"
        )
    if ordem.acao == "fechar":
        if ordem.id_tese in comprometido.estruturas:
            return Recusada(ordem, f"já há fechamento da estrutura da Tese {ordem.id_tese} na fila")
        comprometido.estruturas.add(ordem.id_tese)
        return FechamentoEstrutura(ordem, estrutura.quantidade)
    return _avaliar_ajuste_estrutura(ordem, estrutura, visao, cfg, precos=precos)


def _avaliar_ajuste_estrutura(
    ordem: Ordem, estrutura: Estrutura, visao: VisaoPregao, cfg: CfgBacktest, *, precos: Mapping[str, Decimal]
) -> AjusteEstrutura | Recusada:
    atual = estrutura.gatilhos
    gatilhos = replace(
        atual,
        stop=atual.stop if ordem.stop is None else ordem.stop,
        alvo=atual.alvo if ordem.alvo is None else ordem.alvo,
        prazo_pregoes=atual.prazo_pregoes if ordem.prazo_pregoes is None else ordem.prazo_pregoes,
    )
    if gatilhos.stop is None and cfg.risco.exigir_stop:
        return Recusada(ordem, f"ajuste deixaria a estrutura da Tese {ordem.id_tese} sem stop")
    objeto = visao.ultima_barra(estrutura.objeto)
    if objeto is None:
        return Recusada(ordem, f"{estrutura.objeto} sem preço até {visao.t}")
    pernas = tuple((p.serie, p.sinal) for p in estrutura.pernas)
    ref, alta = referencia_do_gatilho(
        estrutura.instrumento,
        atual.referencia_gatilho,
        pernas,
        {p.chave: precos[p.chave] for p in estrutura.pernas},
        objeto.fechamento,
    )
    fora = gatilhos_fora_da_referencia(gatilhos.stop, gatilhos.alvo, ref, alta=alta)
    return Recusada(ordem, fora) if fora is not None else AjusteEstrutura(ordem, gatilhos)


def _limites_do_instrumento(
    ordem: Ordem,
    conta: Conta,
    *,
    tetos: LimitesConta,
    reserva: Decimal,
    precos: Mapping[str, Decimal],
    comprometido: Comprometido,
) -> dict[str, Decimal]:
    """Os limites (em unidades) que só um instrumento tem: o teto por ativo da put coberta (o strike reservado é
    exposição ao objeto) e as ações livres do objeto da venda coberta."""
    objeto = ordem.ativo
    match ordem.instrumento:
        case "put_coberta":
            posicao = conta.posicoes.get(objeto)
            compra = comprometido.compras.get(objeto)
            no_ativo = (ZERO if posicao is None else posicao.quantidade * precos[objeto]) + (
                ZERO if compra is None else compra.valor
            )
            return {"teto por ativo": (tetos.teto_ativo - no_ativo) / reserva}
        case "venda_coberta":
            return {"ações livres": Decimal(conta.acoes_livres(objeto) - comprometido.cobertas.get(objeto, 0))}
        case _:
            return {}


def _comprometer(comprometido: Comprometido, ordem: Ordem, quantidade: int, debito: Decimal, reserva: Decimal) -> None:
    """O que a abertura aceita de `quantidade` toma para as Ordens seguintes do pregão: a Tese, o débito em prêmios,
    o caixa (débito e reserva) e, na venda coberta, as ações do objeto que ela vai travar."""
    comprometido.estruturas.add(ordem.id_tese)
    comprometido.premios += debito * quantidade
    comprometido.caixa_opcoes += (debito + reserva) * quantidade
    if ordem.instrumento == "venda_coberta":
        comprometido.cobertas[ordem.ativo] = comprometido.cobertas.get(ordem.ativo, 0) + quantidade


def _avaliar_abertura_estrutura(
    ordem: Ordem,
    visao: VisaoPregao,
    conta: Conta,
    cfg: CfgBacktest,
    *,
    precos: Mapping[str, Decimal],
    comprometido: Comprometido,
) -> AberturaEstrutura | Recusada:
    t, objeto = visao.t, ordem.ativo
    if objeto not in visao.objetos_opcoes():
        return Recusada(ordem, f"{objeto} não é objeto de opções do Universo em {t}")
    if ordem.id_tese in conta.estruturas or ordem.id_tese in comprometido.estruturas:
        return Recusada(ordem, f"já há estrutura da Tese {ordem.id_tese} (use ajustar ou fechar)")
    series, motivos = resolver_series(ordem.series, objeto, visao.serie_opcao, t)
    if motivos:
        return Recusada(ordem, motivos[0])
    pernas = montar_pernas(ordem.instrumento, series)
    if isinstance(pernas, str):
        return Recusada(ordem, pernas)
    premios = {serie.chave: marcar(serie, visao, cfg.opcoes).preco for serie, _ in pernas}
    if any(p <= 0 for p in premios.values()):
        return Recusada(ordem, "série com prêmio de referência zero")
    barra_objeto = visao.ultima_barra(objeto)
    if barra_objeto is None:
        return Recusada(ordem, f"{objeto} sem preço até {t}")
    if ordem.stop is None and cfg.risco.exigir_stop:
        return Recusada(ordem, "Ordem de abertura sem stop (as Regras de risco exigem stop)")
    ref, alta = referencia_do_gatilho(
        ordem.instrumento, ordem.referencia_gatilho, pernas, premios, barra_objeto.fechamento
    )
    fora = gatilhos_fora_da_referencia(ordem.stop, ordem.alvo, ref, alta=alta)
    if fora is not None:
        return Recusada(ordem, fora)

    tetos = limites_da_conta(conta.patrimonio(precos), cfg)
    perda = _perda_ate_o_stop(
        ordem.stop,
        ordem.referencia_gatilho,
        ref,
        perda_maxima_unitaria(ordem.instrumento, pernas, premios),
        alta=alta,
    )
    debito = max(premio_liquido(pernas, premios), ZERO)
    reserva = reserva_unitaria(ordem.instrumento, pernas)
    limites: dict[str, Decimal] = {}
    if perda > 0:
        limites[RISCO_DA_OPERACAO] = tetos.risco_da_operacao(ordem.conviccao) / perda
    if debito > 0:
        investido = sum((premio_investido(e, precos) for e in conta.estruturas.values()), ZERO)
        limites["prêmio máximo por operação"] = tetos.premio_max_operacao / debito
        limites["teto de prêmios em opções"] = (tetos.margem_premios(investido) - comprometido.premios) / debito
    if debito + reserva > 0:
        limites["caixa livre"] = comprometido.caixa_livre(conta) / (debito + reserva)
    limites |= _limites_do_instrumento(
        ordem, conta, tetos=tetos, reserva=reserva, precos=precos, comprometido=comprometido
    )
    if not limites:  # trava com prêmio líquido zero: sem perda, débito nem reserva para dimensionar
        return Recusada(ordem, "estrutura sem perda, débito nem reserva nas referências de D: nada a dimensionar")
    lote = cfg.opcoes.lote
    final, limite, ajustes = dimensionar(limites, lambda q: arredondar_ao_lote_de_opcoes(q, lote))
    if final < lote:
        return Recusada(ordem, f"abaixo do lote de opções ({lote}), limitada pelo {limite}")
    _comprometer(comprometido, ordem, final, debito, reserva)
    return AberturaEstrutura(ordem, final, pernas, tuple(premios[serie.chave] for serie, _ in pernas), reserva, ajustes)
