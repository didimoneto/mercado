"""Regras de risco: validação das Ordens contra o mercado em D e dimensionamento (RF-09 a RF-12).

O analista propõe stop, alvo e convicção; o motor calcula o tamanho, sempre no passo 10 do pregão D, com o
patrimônio e os preços de fechamento de D (a execução é no pregão seguinte):

- risco da operação = patrimônio × `risco_por_operacao` × `fator_conviccao[conviccao]` (1% × {.2,.4,.6,.8,1});
- ação: quantidade = risco / (preço de referência − stop), com o fechamento de D como preço de referência;
- tetos em reais (`config/backtest.yaml`): por ativo, por setor (setor do FCA; ativo sem setor, como ETF, fica fora
  do teto de setor), exposição bruta e caixa livre, descontado o que as Ordens já aceitas no dia comprometeram;
- a quantidade que exceder um teto é reduzida ao máximo permitido e o motivo vai para `ajustes`; depois vem o
  arredondamento ao lote (padrão + fracionário); abaixo do lote mínimo a Ordem é recusada com o motivo.

Sem stop: recusada se `exigir_stop` (o padrão); senão (configuração de benchmark), só os tetos e o caixa limitam.
Instrumento fora de `instrumentos_permitidos` é recusado; os de opções ainda não são simulados e também são
recusados, com esse motivo (as proibições do contrato, como venda a descoberto, já barram na leitura da Ordem).

`avaliar_ordem` devolve uma variante por desfecho: `Abertura` e `Fechamento` vão para a fila do pregão seguinte,
`Ajuste` traz os gatilhos finais da posição (o motor os aplica já em D) e `Recusada` traz o motivo.

Ajuste (`ajustar`): campo nulo **mantém** o gatilho atual da posição (um ajuste só de stop não apaga alvo nem
prazo; não há como remover um gatilho por ajuste). Os gatilhos resultantes passam pelas mesmas Regras da abertura,
com o fechamento de D como referência: stop obrigatório se `exigir_stop`, stop abaixo e alvo acima da referência.
Um stop igual ou mais apertado (maior) que o atual é sempre aceito, assim como o primeiro stop de uma posição sem
stop; um stop afrouxado só se a perda até ele, quantidade × (referência − stop), couber no risco da operação da
convicção da **abertura** (`Posicao.conviccao`, RF-09): a convicção de um `ajustar` não renova o orçamento de risco
(abrir com convicção 1 e afrouxar com convicção 5 é recusado se passar do risco da convicção 1).
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass, field, replace
from decimal import ROUND_FLOOR, Decimal
from typing import NamedTuple

from mercado.backtest.config import CfgBacktest, CfgLote
from mercado.backtest.conta import ZERO, Conta, Posicao
from mercado.backtest.ordens import Gatilhos, Ordem
from mercado.backtest.painel import VisaoPregao

INSTRUMENTOS_SIMULADOS = frozenset({"acao"})
"""Instrumentos que o motor já simula; os de opções entram com a simulação de opções."""


@dataclass(frozen=True)
class Abertura:
    """Compra aceita no passo 10, na fila para o leilão do pregão seguinte."""

    ordem: Ordem
    quantidade: int
    referencia: Decimal
    """Preço de referência do dimensionamento (fechamento de D)."""
    ajustes: tuple[str, ...] = ()
    """Reduções feitas pelos tetos, com o motivo."""


@dataclass(frozen=True)
class Fechamento:
    """Venda da posição inteira aceita no passo 10, na fila para o leilão do pregão seguinte."""

    ordem: Ordem
    quantidade: int


@dataclass(frozen=True)
class Ajuste:
    """Gatilhos finais da posição depois de um `ajustar` aceito (campos nulos da Ordem já resolvidos)."""

    ordem: Ordem
    gatilhos: Gatilhos


@dataclass(frozen=True)
class Recusada:
    ordem: Ordem
    motivo: str


NaFila = Abertura | Fechamento
"""O que vai para o leilão do pregão seguinte."""
Avaliacao = Abertura | Fechamento | Ajuste | Recusada


class Compra(NamedTuple):
    """Uma compra já aceita no pregão: o setor do ativo e o valor que ela compromete."""

    setor: str | None
    valor: Decimal


@dataclass
class Comprometido:
    """O que as Ordens já aceitas no pregão comprometem (compras) ou liberam (fechamentos), para os tetos da Ordem
    seguinte. A compra compromete quantidade × referência; o fechamento libera o valor da posição ao fechamento de D
    (estimativa: a venda é na abertura de D+1, com slippage; a execução limita a compra ao caixa de fato)."""

    compras: dict[str, Compra] = field(default_factory=dict)
    """Ativo → compra aceita (setor, valor comprometido)."""
    fechando: dict[str, Decimal] = field(default_factory=dict)
    """Ativo → valor liberado."""

    @property
    def total(self) -> Decimal:
        return sum((compra.valor for compra in self.compras.values()), ZERO)

    @property
    def liberado(self) -> Decimal:
        return sum(self.fechando.values(), ZERO)

    def no_setor(self, setor: str) -> Decimal:
        return sum((compra.valor for compra in self.compras.values() if compra.setor == setor), ZERO)


def arredondar_ao_lote(quantidade: Decimal | int, lote: CfgLote) -> int:
    """Maior quantidade negociável até `quantidade`: inteira com fracionário, senão múltipla do lote padrão."""
    inteira = int(Decimal(quantidade).to_integral_value(rounding=ROUND_FLOOR))
    if inteira <= 0:
        return 0
    return inteira if lote.fracionario else inteira - inteira % lote.padrao


def risco_da_operacao(patrimonio: Decimal, conviccao: int, cfg: CfgBacktest) -> Decimal:
    """Perda máxima até o stop, em reais (patrimônio × 1% × fator da convicção)."""
    return patrimonio * cfg.risco.risco_por_operacao * cfg.risco.fator(conviccao)


def dimensionar_acao(
    ordem: Ordem,
    *,
    patrimonio: Decimal,
    preco_referencia: Decimal,
    limites: Mapping[str, Decimal],
    cfg: CfgBacktest,
) -> Abertura | Recusada:
    """A compra de ação de `ordem` dimensionada pelo stop e pela convicção dela, ou a recusa com o motivo.

    `limites` são os tetos em reais ainda livres (nome do teto → valor); o menor deles limita a quantidade."""
    if not limites:
        raise ValueError("dimensionar_acao precisa de pelo menos um limite (o caixa livre)")
    bruta: Decimal | None = None
    if ordem.stop is not None:
        bruta = risco_da_operacao(patrimonio, ordem.conviccao, cfg) / (preco_referencia - ordem.stop)
    nome_limite, maxima = min(
        ((nome, max(livre, ZERO) / preco_referencia) for nome, livre in limites.items()), key=lambda par: par[1]
    )
    if bruta is None or maxima < bruta:
        quantidade, limitada = maxima, True
    else:
        quantidade, limitada = bruta, False
    final = arredondar_ao_lote(quantidade, cfg.lote)
    if final < cfg.lote.minimo:
        motivo = f"abaixo do lote mínimo ({cfg.lote.minimo})"
        return Recusada(ordem, f"{motivo}, limitada pelo {nome_limite}" if limitada else motivo)
    ajustes: tuple[str, ...] = ()
    if bruta is not None and limitada:
        ajustes = (f"reduzida pelo {nome_limite}: de {arredondar_ao_lote(bruta, cfg.lote)} para {final}",)
    return Abertura(ordem, final, preco_referencia, ajustes)


def avaliar_ordem(
    ordem: Ordem,
    visao: VisaoPregao,
    conta: Conta,
    cfg: CfgBacktest,
    *,
    precos: Mapping[str, Decimal],
    comprometido: Comprometido,
) -> Avaliacao:
    """Valida e dimensiona `ordem` no pregão `visao.t` (sua Data de decisão) com a Conta no fechamento.

    `precos` são os fechamentos de `t` das posições (os da marcação do passo 8). Uma Ordem aceita atualiza
    `comprometido`."""
    if ordem.instrumento not in cfg.risco.instrumentos_permitidos:
        return Recusada(ordem, f"instrumento {ordem.instrumento} não permitido pelas Regras de risco")
    if ordem.instrumento not in INSTRUMENTOS_SIMULADOS:
        return Recusada(ordem, f"instrumento {ordem.instrumento} ainda não é simulado pelo motor")
    posicao = conta.posicoes.get(ordem.ativo)
    match ordem.acao:
        case "abrir":
            return _avaliar_abertura(ordem, visao, conta, cfg, precos=precos, comprometido=comprometido)
        case "fechar":
            if posicao is None:
                return Recusada(ordem, f"sem posição em {ordem.ativo} para fechar")
            if ordem.ativo in comprometido.fechando:
                return Recusada(ordem, f"já há fechamento de {ordem.ativo} na fila")
            comprometido.fechando[ordem.ativo] = posicao.quantidade * precos[ordem.ativo]
            return Fechamento(ordem, posicao.quantidade)
        case "ajustar":
            if posicao is None:
                return Recusada(ordem, f"sem posição em {ordem.ativo} para ajustar")
            return _avaliar_ajuste(ordem, posicao, conta, cfg, precos=precos)


def _gatilhos_fora_da_referencia(stop: Decimal | None, alvo: Decimal | None, referencia: Decimal) -> str | None:
    if stop is not None and stop >= referencia:
        return f"stop {stop} não fica abaixo do preço de referência {referencia}"
    if alvo is not None and alvo <= referencia:
        return f"alvo {alvo} não fica acima do preço de referência {referencia}"
    return None


def _avaliar_ajuste(
    ordem: Ordem, posicao: Posicao, conta: Conta, cfg: CfgBacktest, *, precos: Mapping[str, Decimal]
) -> Ajuste | Recusada:
    atual = posicao.gatilhos
    gatilhos = replace(
        atual,
        stop=atual.stop if ordem.stop is None else ordem.stop,
        alvo=atual.alvo if ordem.alvo is None else ordem.alvo,
        prazo_pregoes=atual.prazo_pregoes if ordem.prazo_pregoes is None else ordem.prazo_pregoes,
    )
    stop, referencia = gatilhos.stop, precos[ordem.ativo]
    if stop is None:
        if cfg.risco.exigir_stop:
            return Recusada(ordem, f"ajuste deixaria {ordem.ativo} sem stop (as Regras de risco exigem stop)")
    elif atual.stop is not None and stop < atual.stop:
        perda = posicao.quantidade * (referencia - stop)
        risco = risco_da_operacao(conta.patrimonio(precos), posicao.conviccao, cfg)
        if perda > risco:
            return Recusada(
                ordem,
                f"stop afrouxado de {atual.stop} para {stop}: perda até o stop ({perda:.2f}) passa do risco da "
                f"operação da convicção da abertura ({posicao.conviccao}: {risco:.2f})",
            )
    fora = _gatilhos_fora_da_referencia(stop, gatilhos.alvo, referencia)
    if fora is not None:
        return Recusada(ordem, fora)
    return Ajuste(ordem, gatilhos)


def _avaliar_abertura(
    ordem: Ordem,
    visao: VisaoPregao,
    conta: Conta,
    cfg: CfgBacktest,
    *,
    precos: Mapping[str, Decimal],
    comprometido: Comprometido,
) -> Abertura | Recusada:
    if ordem.ativo not in visao.universo():
        return Recusada(ordem, f"{ordem.ativo} fora do Universo em {visao.t}")
    if ordem.ativo in conta.posicoes or ordem.ativo in comprometido.compras:
        return Recusada(ordem, f"já há posição aberta em {ordem.ativo} (use ajustar ou fechar)")
    barra = visao.ultima_barra(ordem.ativo)
    if barra is None:
        return Recusada(ordem, f"{ordem.ativo} sem preço até {visao.t}")
    referencia = barra.fechamento
    if ordem.stop is None and cfg.risco.exigir_stop:
        return Recusada(ordem, "Ordem de abertura sem stop (as Regras de risco exigem stop)")
    fora = _gatilhos_fora_da_referencia(ordem.stop, ordem.alvo, referencia)
    if fora is not None:
        return Recusada(ordem, fora)
    patrimonio = conta.patrimonio(precos)
    setor = visao.setor(ordem.ativo)
    ficam = [p for p in conta.posicoes.values() if p.ativo not in comprometido.fechando]
    exposicao = sum((p.quantidade * precos[p.ativo] for p in ficam), ZERO)
    limites = {
        # Uma posição por ativo (a de cima recusa a segunda): o teto por ativo é o do ativo inteiro.
        "teto por ativo": patrimonio * cfg.risco.teto_ativo,
        "teto de exposição bruta": patrimonio * cfg.risco.exposicao_bruta_max - exposicao - comprometido.total,
        "caixa livre": conta.caixa + comprometido.liberado - comprometido.total,
    }
    if setor is not None:
        no_setor = sum((p.quantidade * precos[p.ativo] for p in ficam if visao.setor(p.ativo) == setor), ZERO)
        limites["teto por setor"] = patrimonio * cfg.risco.teto_setor - no_setor - comprometido.no_setor(setor)
    dimensionada = dimensionar_acao(ordem, patrimonio=patrimonio, preco_referencia=referencia, limites=limites, cfg=cfg)
    if isinstance(dimensionada, Abertura):
        comprometido.compras[ordem.ativo] = Compra(setor, dimensionada.quantidade * referencia)
    return dimensionada
