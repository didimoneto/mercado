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
Instrumento fora de `instrumentos_permitidos` é recusado (as proibições do contrato, como venda a descoberto e opção
vendida descoberta, já barram na leitura da Ordem). Ações cobertas por uma venda coberta não entram num fechamento
(só as livres) e o caixa reservado não conta como caixa livre.

**Opções**: a validação e o dimensionamento das estruturas ficam em `backtest.risco_opcoes`; os tipos e o
`Comprometido` são os deste módulo.

`avaliar_ordem` devolve uma variante por desfecho: `Abertura`, `Fechamento`, `AberturaEstrutura` e
`FechamentoEstrutura` vão para a fila do pregão seguinte, `Ajuste` (posição em ação) e `AjusteEstrutura` (estrutura
de opções) trazem os gatilhos finais (o motor os aplica já em D) e `Recusada` traz o motivo.

Ajuste (`ajustar`): campo nulo **mantém** o gatilho atual da posição (um ajuste só de stop não apaga alvo nem
prazo; não há como remover um gatilho por ajuste). Os gatilhos resultantes passam pelas mesmas Regras da abertura,
com o fechamento de D como referência: stop obrigatório se `exigir_stop`, stop abaixo e alvo acima da referência.
Um stop igual ou mais apertado (maior) que o atual é sempre aceito, assim como o primeiro stop de uma posição sem
stop; um stop afrouxado só se a perda até ele, quantidade × (referência − stop), couber no risco da operação da
convicção da **abertura** (`Posicao.conviccao`, RF-09): a convicção de um `ajustar` não renova o orçamento de risco
(abrir com convicção 1 e afrouxar com convicção 5 é recusado se passar do risco da convicção 1).
"""

from __future__ import annotations

from collections.abc import Callable, Mapping
from dataclasses import dataclass, field, replace
from decimal import ROUND_FLOOR, Decimal
from typing import Literal, NamedTuple

from mercado.backtest.config import CfgBacktest, CfgLote
from mercado.backtest.conta import ZERO, Conta, Posicao
from mercado.backtest.estruturas import Sinal
from mercado.backtest.ordens import CONVICCOES, Gatilhos, Ordem
from mercado.backtest.painel import SerieOpcao, VisaoPregao


@dataclass(frozen=True)
class Abertura:
    """Compra aceita no passo 10, na fila para o leilão do pregão seguinte."""

    ordem: Ordem
    quantidade: int
    referencia: Decimal
    """Preço de referência do dimensionamento (fechamento de D)."""
    ajustes: tuple[str, ...] = ()
    """Reduções feitas pelos tetos, com o motivo."""
    tipo: Literal["abertura"] = field(default="abertura", kw_only=True, repr=False)
    """Etiqueta da fila no `estado.json` do Paper trading (`backtest.estado`)."""


@dataclass(frozen=True)
class Fechamento:
    """Venda da posição inteira aceita no passo 10, na fila para o leilão do pregão seguinte."""

    ordem: Ordem
    quantidade: int
    tipo: Literal["fechamento"] = field(default="fechamento", kw_only=True, repr=False)
    """Etiqueta da fila no `estado.json` do Paper trading (`backtest.estado`)."""


@dataclass(frozen=True)
class Ajuste:
    """Gatilhos finais da posição depois de um `ajustar` aceito (campos nulos da Ordem já resolvidos)."""

    ordem: Ordem
    gatilhos: Gatilhos


@dataclass(frozen=True)
class Recusada:
    ordem: Ordem
    motivo: str


@dataclass(frozen=True)
class AberturaEstrutura:
    """Abertura de uma estrutura de opções aceita no passo 10 (`backtest.estruturas`), na fila para o leilão do
    pregão seguinte: as pernas (série, sinal), a quantidade de cada uma e os prêmios de referência (a marcação de D)."""

    ordem: Ordem
    quantidade: int
    pernas: tuple[tuple[SerieOpcao, Sinal], ...]
    referencias: tuple[Decimal, ...]
    """Prêmio de referência de cada perna (na ordem de `pernas`)."""
    reserva_unitaria: Decimal = ZERO
    ajustes: tuple[str, ...] = ()
    tipo: Literal["abertura_estrutura"] = field(default="abertura_estrutura", kw_only=True, repr=False)
    """Etiqueta da fila no `estado.json` do Paper trading (`backtest.estado`)."""


@dataclass(frozen=True)
class FechamentoEstrutura:
    """Encerramento de todas as pernas da estrutura da Tese da Ordem, na fila para o leilão do pregão seguinte."""

    ordem: Ordem
    quantidade: int
    tipo: Literal["fechamento_estrutura"] = field(default="fechamento_estrutura", kw_only=True, repr=False)
    """Etiqueta da fila no `estado.json` do Paper trading (`backtest.estado`)."""


@dataclass(frozen=True)
class AjusteEstrutura:
    """Gatilhos finais da estrutura da Tese da Ordem depois de um `ajustar` aceito (o motor os aplica já em D, pelo
    orquestrador de opções)."""

    ordem: Ordem
    gatilhos: Gatilhos


NaFila = Abertura | Fechamento | AberturaEstrutura | FechamentoEstrutura
"""O que vai para o leilão do pregão seguinte."""
Avaliacao = Abertura | Fechamento | AberturaEstrutura | FechamentoEstrutura | Ajuste | AjusteEstrutura | Recusada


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
    caixa_opcoes: Decimal = ZERO
    """Caixa que as aberturas de estruturas aceitas no pregão tomam (débito e reserva, nas referências de D)."""
    premios: Decimal = ZERO
    """Débito em prêmios das estruturas aceitas no pregão (para o teto de prêmios)."""
    cobertas: dict[str, int] = field(default_factory=dict)
    """Objeto → ações que as vendas cobertas aceitas no pregão vão travar."""
    estruturas: set[str] = field(default_factory=set)
    """Teses com abertura ou fechamento de estrutura aceito no pregão."""

    @property
    def total(self) -> Decimal:
        return sum((compra.valor for compra in self.compras.values()), ZERO)

    @property
    def liberado(self) -> Decimal:
        return sum(self.fechando.values(), ZERO)

    def caixa_livre(self, conta: Conta) -> Decimal:
        """O caixa livre da Conta com o que os fechamentos aceitos liberam e as compras e estruturas aceitas tomam."""
        return conta.caixa_livre + self.liberado - self.total - self.caixa_opcoes

    def no_setor(self, setor: str) -> Decimal:
        return sum((compra.valor for compra in self.compras.values() if compra.setor == setor), ZERO)


def arredondar_ao_lote(quantidade: Decimal | int, lote: CfgLote) -> int:
    """Maior quantidade negociável até `quantidade`: inteira com fracionário, senão múltipla do lote padrão."""
    inteira = int(Decimal(quantidade).to_integral_value(rounding=ROUND_FLOOR))
    if inteira <= 0:
        return 0
    return inteira if lote.fracionario else inteira - inteira % lote.padrao


def arredondar_ao_lote_de_opcoes(quantidade: Decimal | int, lote: int) -> int:
    """Maior múltiplo do `lote` de opções até `quantidade` (0 se não chega a um lote)."""
    inteira = int(Decimal(quantidade).to_integral_value(rounding=ROUND_FLOOR))
    return max(inteira - inteira % lote, 0)


RISCO_DA_OPERACAO = "risco da operação"
"""O limite do dimensionamento que vem do stop e da convicção (os demais são tetos)."""


class _Dimensionada(NamedTuple):
    quantidade: int
    """Já arredondada ao lote."""
    limite: str
    """O limite que decidiu a quantidade (o menor)."""
    ajustes: tuple[str, ...]
    """A redução pelo teto, se um teto ficou abaixo do risco da operação."""


def dimensionar(limites: Mapping[str, Decimal], arredondar: Callable[[Decimal], int]) -> _Dimensionada:
    """A quantidade pelo menor dos `limites` (nome → quantidade máxima; negativo vale zero), arredondada ao lote; se
    há `RISCO_DA_OPERACAO` e um teto o cortou, o ajuste com a quantidade que o risco daria. Em empate, vale o limite
    que veio primeiro."""
    if not limites:
        raise ValueError("dimensionar precisa de pelo menos um limite")
    nome, maxima = min(((n, max(v, ZERO)) for n, v in limites.items()), key=lambda par: par[1])
    final = arredondar(maxima)
    ajustes: tuple[str, ...] = ()
    if RISCO_DA_OPERACAO in limites and nome != RISCO_DA_OPERACAO:
        ajustes = (f"reduzida pelo {nome}: de {arredondar(limites[RISCO_DA_OPERACAO])} para {final}",)
    return _Dimensionada(final, nome, ajustes)


def risco_da_operacao(patrimonio: Decimal, conviccao: int, cfg: CfgBacktest) -> Decimal:
    """Perda máxima até o stop, em reais (patrimônio × 1% × fator da convicção)."""
    return patrimonio * cfg.risco.risco_por_operacao * cfg.risco.fator(conviccao)


@dataclass(frozen=True)
class LimitesConta:
    """Os tetos das Regras de risco em reais para um patrimônio (`limites_da_conta`): a fonte única das contas que o
    motor usa para dimensionar (`_avaliar_abertura`, `risco_opcoes`) e que o Snapshot mostra (`snapshot.conta`). Só
    valores derivados, nada da configuração."""

    teto_ativo: Decimal
    """Patrimônio × `teto_ativo`: o máximo num ativo (uma posição por ativo)."""
    teto_setor: Decimal
    """Patrimônio × `teto_setor`."""
    teto_exposicao: Decimal
    """Patrimônio × `exposicao_bruta_max`."""
    teto_premios: Decimal
    """Patrimônio × `teto_premio_opcoes`: o máximo em prêmios investidos em opções."""
    premio_max_operacao: Decimal
    """Patrimônio × `premio_opcao_max`: o débito máximo de uma estrutura."""
    riscos_por_conviccao: tuple[Decimal, ...]
    """A perda máxima até o stop de cada convicção (1 a 5, nessa ordem): `risco_da_operacao` do patrimônio."""

    def margem_exposicao(self, exposicao: Decimal) -> Decimal:
        """O que ainda cabe no teto de exposição bruta com `exposicao` (soma das posições em ações) já tomada."""
        return self.teto_exposicao - exposicao

    def margem_premios(self, investido: Decimal) -> Decimal:
        """O que ainda cabe no teto de prêmios com `investido` (débito líquido das estruturas) já tomado."""
        return self.teto_premios - investido

    def risco_da_operacao(self, conviccao: int) -> Decimal:
        """Perda máxima até o stop de uma operação com `conviccao` (1 a 5; fora disso, `ValueError`)."""
        if conviccao not in CONVICCOES:
            raise ValueError(f"convicção fora de 1 a 5: {conviccao}")
        return self.riscos_por_conviccao[conviccao - 1]


def limites_da_conta(patrimonio: Decimal, cfg: CfgBacktest) -> LimitesConta:
    """Os tetos das Regras de risco de `cfg` em reais para `patrimonio`."""
    r = cfg.risco
    return LimitesConta(
        teto_ativo=patrimonio * r.teto_ativo,
        teto_setor=patrimonio * r.teto_setor,
        teto_exposicao=patrimonio * r.exposicao_bruta_max,
        teto_premios=patrimonio * r.teto_premio_opcoes,
        premio_max_operacao=patrimonio * r.premio_opcao_max,
        riscos_por_conviccao=tuple(risco_da_operacao(patrimonio, c, cfg) for c in CONVICCOES),
    )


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
    em_acoes: dict[str, Decimal] = {}
    if ordem.stop is not None:
        em_acoes[RISCO_DA_OPERACAO] = risco_da_operacao(patrimonio, ordem.conviccao, cfg) / (
            preco_referencia - ordem.stop
        )
    em_acoes.update((nome, livre / preco_referencia) for nome, livre in limites.items())
    final, limite, ajustes = dimensionar(em_acoes, lambda q: arredondar_ao_lote(q, cfg.lote))
    if final < cfg.lote.minimo:
        motivo = f"abaixo do lote mínimo ({cfg.lote.minimo})"
        return Recusada(ordem, motivo if limite == RISCO_DA_OPERACAO else f"{motivo}, limitada pelo {limite}")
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
    if ordem.instrumento != "acao":
        # Import tardio: `risco_opcoes` usa os tipos e os limites deste módulo (o ciclo fica só aqui).
        from mercado.backtest.risco_opcoes import avaliar_estrutura

        return avaliar_estrutura(ordem, visao, conta, cfg, precos=precos, comprometido=comprometido)
    posicao = conta.posicoes.get(ordem.ativo)
    match ordem.acao:
        case "abrir":
            return _avaliar_abertura(ordem, visao, conta, cfg, precos=precos, comprometido=comprometido)
        case "fechar":
            if posicao is None:
                return Recusada(ordem, f"sem posição em {ordem.ativo} para fechar")
            if ordem.ativo in comprometido.fechando:
                return Recusada(ordem, f"já há fechamento de {ordem.ativo} na fila")
            livres = conta.acoes_livres(ordem.ativo)
            if livres <= 0:
                return Recusada(ordem, f"as {posicao.quantidade} ações de {ordem.ativo} cobrem venda coberta")
            comprometido.fechando[ordem.ativo] = livres * precos[ordem.ativo]
            return Fechamento(ordem, livres)
        case "ajustar":
            if posicao is None:
                return Recusada(ordem, f"sem posição em {ordem.ativo} para ajustar")
            return _avaliar_ajuste(ordem, posicao, conta, cfg, precos=precos)


def gatilhos_fora_da_referencia(
    stop: Decimal | None, alvo: Decimal | None, referencia: Decimal, *, alta: bool = True
) -> str | None:
    """Stop e alvo do lado certo da referência: quem ganha com a alta tem o stop abaixo e o alvo acima."""
    if alta:
        if stop is not None and stop >= referencia:
            return f"stop {stop} não fica abaixo do preço de referência {referencia}"
        if alvo is not None and alvo <= referencia:
            return f"alvo {alvo} não fica acima do preço de referência {referencia}"
        return None
    if stop is not None and stop <= referencia:
        return f"stop {stop} não fica acima do preço de referência {referencia}"
    if alvo is not None and alvo >= referencia:
        return f"alvo {alvo} não fica abaixo do preço de referência {referencia}"
    return None


def stop_afrouxado_demais(
    quantidade: int, referencia: Decimal, stop_atual: Decimal, novo_stop: Decimal, *, conviccao: int, risco: Decimal
) -> str | None:
    """O motivo de recusa de um stop de ação afrouxado (`novo_stop` abaixo de `stop_atual`) cuja perda até ele,
    `quantidade` × (`referencia` − `novo_stop`), passa do `risco` da operação da `conviccao` da abertura; nulo se o
    stop não afrouxa ou se a perda cabe. Fonte única do motor (`_avaliar_ajuste`) e da validação da Decisão do
    analista (`analista.regras`)."""
    if novo_stop >= stop_atual:
        return None
    perda = quantidade * (referencia - novo_stop)
    if perda <= risco:
        return None
    return (
        f"stop afrouxado de {stop_atual} para {novo_stop}: perda até o stop ({perda:.2f}) passa do risco da "
        f"operação da convicção da abertura ({conviccao}: {risco:.2f})"
    )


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
        risco = risco_da_operacao(conta.patrimonio(precos), posicao.conviccao, cfg)
        afrouxado = stop_afrouxado_demais(
            posicao.quantidade, referencia, atual.stop, stop, conviccao=posicao.conviccao, risco=risco
        )
        if afrouxado is not None:
            return Recusada(ordem, afrouxado)
    fora = gatilhos_fora_da_referencia(stop, gatilhos.alvo, referencia)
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
    fora = gatilhos_fora_da_referencia(ordem.stop, ordem.alvo, referencia)
    if fora is not None:
        return Recusada(ordem, fora)
    patrimonio = conta.patrimonio(precos)
    tetos = limites_da_conta(patrimonio, cfg)
    setor = visao.setor(ordem.ativo)
    ficam = [p for p in conta.posicoes.values() if p.ativo not in comprometido.fechando]
    exposicao = sum((p.quantidade * precos[p.ativo] for p in ficam), ZERO)
    limites = {
        # Uma posição por ativo (a de cima recusa a segunda): o teto por ativo é o do ativo inteiro.
        "teto por ativo": tetos.teto_ativo,
        "teto de exposição bruta": tetos.margem_exposicao(exposicao) - comprometido.total,
        "caixa livre": comprometido.caixa_livre(conta),
    }
    if setor is not None:
        no_setor = sum((p.quantidade * precos[p.ativo] for p in ficam if visao.setor(p.ativo) == setor), ZERO)
        limites["teto por setor"] = tetos.teto_setor - no_setor - comprometido.no_setor(setor)
    dimensionada = dimensionar_acao(ordem, patrimonio=patrimonio, preco_referencia=referencia, limites=limites, cfg=cfg)
    if isinstance(dimensionada, Abertura):
        comprometido.compras[ordem.ativo] = Compra(setor, dimensionada.quantidade * referencia)
    return dimensionada
