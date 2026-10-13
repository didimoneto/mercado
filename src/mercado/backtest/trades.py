"""Trades da Rodada (techspec "Modelos de Dados", `trades.parquet`) e a qualidade da Tese por trade (RF-32).

Um trade é a vida de uma posição, montada depois da simulação a partir das execuções, das posições no fechamento de
cada pregão (`resultado.PosicaoDia`), dos créditos de proventos e dos ajustes corporativos:

- **ação**: a chave é o ticker. O trade abre na primeira execução do ativo sem trade aberto e fecha no primeiro
  pregão (a partir da última execução vista) em cujo fechamento a Conta não tem mais posição no ativo; as execuções
  do ativo até esse pregão são dele (compras que se somam à posição, como a entrega do objeto num exercício,
  inclusive). Desdobramentos e grupamentos não quebram o trade (a quantidade muda sem execução). Uma posição que
  some sem venda (fração de evento corporativo sem ação inteira) fecha com motivo `evento_corporativo`;
- **estrutura de opções**: a chave é a Tese (uma estrutura por Tese). As execuções das pernas (`classe` "opcao")
  da Tese até o primeiro fechamento sem as pernas dela são do trade. O objeto entregue ou recebido num exercício é
  uma execução de ação e fica no trade da ação.

O que muda entre os dois tipos (chave, entrada, quantidade, preços, proventos, frações, descrição) fica numa regra
por tipo (`_RegrasAcao`, `_RegrasEstrutura`), escolhida uma vez por segmento pela classe da execução.

**Exercício a valor econômico**: no caixa, o exercício encerra a perna a zero e compra/vende o objeto ao strike K.
Para o resultado de cada trade refletir a Tese (uma call exercida não é uma perda do prêmio inteiro), a entrega é
transferida entre os dois trades ao fechamento do objeto S usado na decisão do exercício, que a própria execução do
objeto traz (`Execucao.entrega_exercicio`, gravada pelo `backtest.exercicio` e em `execucoes.parquet`): a estrutura
recebe `(S − K) × q` na compra do objeto e `(K − S) × q` na venda, e o trade da ação usa S no lugar de K (preço,
valor de entrada, resultado). A soma dos dois trades é o fluxo de caixa real. Como o valor está na execução, os
trades saem iguais de um resultado remontado (cópia, disco, estado persistido).

Valores do trade (dinheiro em reais, `Decimal`):

- `pnl_bruto` = vendas − compras (financeiro, sem custos) + frações de evento em dinheiro + o valor de mercado no
  último fechamento, se o trade ainda está aberto no fim da Rodada; `custos` = emolumentos das execuções;
  `proventos` = créditos líquidos de proventos com data-com na vida da posição (da entrada até antes do pregão da
  saída); `pnl_liquido` = `pnl_bruto` − `custos` + `proventos` (o IR é mensal e não entra no trade);
- `valor_entrada` = o valor das execuções de entrada com custos, em módulo (débito pago, ou crédito recebido numa
  estrutura vendida); `retorno` = `pnl_liquido` / `valor_entrada`;
- preços: ação, preço médio (financeiro / quantidade) das entradas e das saídas; estrutura, o fluxo líquido por
  unidade (entrada positiva = débito pago, negativa = crédito recebido; saída positiva = recebido no encerramento).

Qualidade da Tese (RF-32):

- `alvo_antes_do_stop`: True se a saída foi pelo alvo, False pelo stop, None se nenhum dos dois foi atingido (o motor
  executa o primeiro gatilho tocado, com o stop prioritário no mesmo pregão: o motivo de saída é o gatilho que
  veio primeiro);
- `mfe` / `mae` (excursão favorável e adversa máximas): o maior e o menor resultado da posição (fluxo de caixa até o
  pregão, com custos, + valor de mercado no fechamento) ao longo da vida, sobre `valor_entrada`. O valor de mercado
  de uma ação usa a máxima do pregão no favorável e a mínima no adverso (os mesmos preços que os gatilhos olham);
  o de uma perna de opção usa a marcação do fechamento (sem caminho intradiário). O resultado final do trade
  (`pnl_liquido` sem proventos) também conta. Um day trade (sem fechamento com posição) só tem o resultado final.

Uma posição herdada de uma Conta recebida (Paper trading), sem execução de entrada na Rodada, vira um trade sem preço
de entrada, `valor_entrada` 0 e sem `retorno`/`mfe`/`mae`.
"""

from __future__ import annotations

import bisect
from abc import ABC, abstractmethod
from collections import defaultdict
from collections.abc import Callable, Iterable, Mapping, Sequence
from dataclasses import dataclass
from datetime import date
from decimal import Decimal
from typing import ClassVar

from mercado.backtest.conta import ZERO
from mercado.backtest.eventos import AjusteCorporativo, Credito
from mercado.backtest.execucao import Execucao
from mercado.backtest.ordens import INSTRUMENTO_ACAO, Ordem
from mercado.backtest.painel import CLASSE_OPCAO
from mercado.backtest.resultado import PosicaoDia, ResultadoRodada

MOTIVO_EVENTO_CORPORATIVO = "evento_corporativo"
"""Motivo de saída de uma posição que sumiu num evento corporativo (fração sem ação inteira), sem execução."""
_CASAS_PRECO = Decimal("0.000001")


@dataclass(frozen=True)
class Trade:
    """Um trade (ver o módulo). `data_saida`, `preco_saida` e `motivo_saida` são None num trade aberto no fim."""

    id_tese: str
    tese: str | None
    """O texto da Tese da Ordem de abertura (None numa entrada que não veio de Ordem, como a entrega de exercício)."""
    instrumento: str
    ativo: str
    """O ticker da ação ou o objeto da estrutura."""
    pernas: str
    """As pernas da estrutura (`chave:+1;chave:-1`, na ordem da execução); vazio numa ação."""
    conviccao: int | None
    stop: Decimal | None
    alvo: Decimal | None
    referencia_gatilho: str | None
    data_entrada: date
    quantidade: int
    """Quantidade das entradas (ação) ou de cada perna na abertura (estrutura)."""
    preco_entrada: Decimal | None
    data_saida: date | None
    preco_saida: Decimal | None
    motivo_saida: str | None
    aberto: bool
    day_trade: bool
    pregoes: int
    """Pregões da entrada à saída (ou ao fim da Rodada), contando os dois: 1 num day trade."""
    valor_entrada: Decimal
    pnl_bruto: Decimal
    custos: Decimal
    proventos: Decimal
    pnl_liquido: Decimal
    retorno: float | None
    mfe: float | None
    mae: float | None
    alvo_antes_do_stop: bool | None


def trades_fechados(trades: Iterable[Trade]) -> list[Trade]:
    """Os trades encerrados na Rodada (os abertos no fim ficam fora das estatísticas)."""
    return [t for t in trades if not t.aberto]


# --- valor econômico da entrega de exercício -------------------------------------------------------------------------


def _transferencia(x: Execucao) -> Decimal:
    """O que a estrutura exercida recebe (negativo: paga) pela entrega do objeto em `x` a valor econômico (zero numa
    execução que não é entrega de exercício)."""
    entrega = x.entrega_exercicio
    if entrega is None:
        return ZERO
    sinal = 1 if x.lado == "compra" else -1
    return sinal * (entrega.preco_referencia - x.preco) * x.quantidade


def _fluxo(x: Execucao) -> Decimal:
    """O fluxo da execução no trade: na entrega de um exercício, ao fechamento S em vez do strike."""
    return x.fluxo - _transferencia(x)


def _financeiro(x: Execucao) -> Decimal:
    t = _transferencia(x)
    return x.financeiro + (t if x.lado == "compra" else -t)


# --- regras por tipo de trade ----------------------------------------------------------------------------------------


@dataclass(frozen=True)
class _Janela:
    """A vida de uma posição: a chave, a entrada, o último pregão do trade (a saída ou o fim da Rodada) e o pregão em
    cujo fechamento a posição já não existe (None: aberta no fim)."""

    chave: str
    inicio: date
    ultimo: date
    fim: date | None


@dataclass(frozen=True)
class _Descricao:
    instrumento: str
    ativo: str
    pernas: str


class _Regras(ABC):
    """O que muda entre o trade de uma ação e o de uma estrutura de opções (escolhida uma vez por segmento). As regras
    concretas implementam os métodos abstratos; `recebido`, `proventos` e `fracoes` têm o padrão de nada a somar."""

    tipo: ClassVar[str]

    @abstractmethod
    def chave(self, item: Execucao | PosicaoDia) -> str: ...

    @abstractmethod
    def e_entrada(self, x: Execucao) -> bool: ...

    @abstractmethod
    def quantidade(self, entradas: Sequence[Execucao]) -> int: ...

    @abstractmethod
    def preco_entrada(self, entradas: Sequence[Execucao], quantidade: int) -> Decimal | None: ...

    @abstractmethod
    def preco_saida(self, saidas: Sequence[Execucao], quantidade: int, janela: _Janela) -> Decimal | None: ...

    def recebido(self, janela: _Janela) -> Decimal:
        """O que o trade recebe pelas entregas de exercício (valor econômico) na janela."""
        return ZERO

    def proventos(self, creditos: Sequence[Credito], janela: _Janela) -> Decimal:
        return ZERO

    def fracoes(self, ajustes: Sequence[AjusteCorporativo], janela: _Janela) -> list[AjusteCorporativo]:
        return []

    @abstractmethod
    def descricao(
        self, janela: _Janela, ordem: Ordem | None, entradas: Sequence[Execucao], vida: Sequence[PosicaoDia]
    ) -> _Descricao: ...


class _RegrasAcao(_Regras):
    """Ação: a chave é o ticker; toda compra é entrada; preço médio; proventos e frações de evento da posição."""

    tipo = INSTRUMENTO_ACAO

    def chave(self, item: Execucao | PosicaoDia) -> str:
        return item.ativo

    def e_entrada(self, x: Execucao) -> bool:
        return x.lado == "compra"

    def quantidade(self, entradas: Sequence[Execucao]) -> int:
        return sum(x.quantidade for x in entradas)

    def preco_entrada(self, entradas: Sequence[Execucao], quantidade: int) -> Decimal | None:
        return _preco_medio(entradas) if quantidade > 0 else None

    def preco_saida(self, saidas: Sequence[Execucao], quantidade: int, janela: _Janela) -> Decimal | None:
        return _preco_medio(saidas) if quantidade > 0 else None

    def proventos(self, creditos: Sequence[Credito], janela: _Janela) -> Decimal:
        """Créditos de um direito da posição: data-com da entrada até antes do pregão da saída."""
        return sum(
            (
                c.liquido
                for c in creditos
                if c.ativo == janela.chave
                and janela.inicio <= c.data_com
                and (janela.fim is None or c.data_com < janela.fim)
            ),
            ZERO,
        )

    def fracoes(self, ajustes: Sequence[AjusteCorporativo], janela: _Janela) -> list[AjusteCorporativo]:
        return [
            a for a in ajustes if a.fracionamento.ativo == janela.chave and janela.inicio <= a.data <= janela.ultimo
        ]

    def descricao(
        self, janela: _Janela, ordem: Ordem | None, entradas: Sequence[Execucao], vida: Sequence[PosicaoDia]
    ) -> _Descricao:
        return _Descricao(INSTRUMENTO_ACAO if ordem is None else ordem.instrumento, janela.chave, "")


class _RegrasEstrutura(_Regras):
    """Estrutura de opções: a chave é a Tese; entrada = a execução que abre a perna (sem `resultado`: o prêmio só
    realiza no encerramento); preços pelo fluxo líquido por unidade; recebe as entregas dos exercícios dela."""

    tipo = "estrutura"

    def __init__(self, entregas: Mapping[str, Sequence[Execucao]]):
        self._entregas = entregas
        """As execuções de entrega de exercício (`Execucao.entrega_exercicio`) pela Tese da estrutura exercida."""

    def chave(self, item: Execucao | PosicaoDia) -> str:
        return item.id_tese

    def e_entrada(self, x: Execucao) -> bool:
        return x.resultado is None

    def quantidade(self, entradas: Sequence[Execucao]) -> int:
        return entradas[0].quantidade if entradas else 0  # pernas casadas: a mesma quantidade em cada perna

    def preco_entrada(self, entradas: Sequence[Execucao], quantidade: int) -> Decimal | None:
        """O débito pago por unidade (negativo: crédito recebido)."""
        if not entradas or quantidade <= 0:
            return None
        return (-sum((x.fluxo for x in entradas), ZERO) / quantidade).quantize(_CASAS_PRECO)

    def preco_saida(self, saidas: Sequence[Execucao], quantidade: int, janela: _Janela) -> Decimal | None:
        """O recebido por unidade no encerramento, com as entregas de exercício a valor econômico."""
        if not saidas or quantidade <= 0:
            return None
        fluxo = sum((x.fluxo for x in saidas), ZERO) + self.recebido(janela)
        return (fluxo / quantidade).quantize(_CASAS_PRECO)

    def recebido(self, janela: _Janela) -> Decimal:
        return sum(
            (
                _transferencia(x)
                for x in self._entregas.get(janela.chave, ())
                if janela.inicio <= x.data <= janela.ultimo
            ),
            ZERO,
        )

    def descricao(
        self, janela: _Janela, ordem: Ordem | None, entradas: Sequence[Execucao], vida: Sequence[PosicaoDia]
    ) -> _Descricao:
        if ordem is None:
            return _Descricao("estrutura", _objeto(vida), _pernas(entradas))
        return _Descricao(ordem.instrumento, ordem.ativo, _pernas(entradas))


def _preco_medio(execucoes: Sequence[Execucao]) -> Decimal | None:
    """Financeiro (a valor econômico) / quantidade das execuções."""
    q = sum(x.quantidade for x in execucoes)
    if not execucoes or q <= 0:
        return None
    return (sum((_financeiro(x) for x in execucoes), ZERO) / q).quantize(_CASAS_PRECO)


# --- montagem --------------------------------------------------------------------------------------------------------


@dataclass
class _Segmento:
    """As execuções de uma chave (ticker ou Tese) do início ao fim de uma posição."""

    regras: _Regras
    chave: str
    execucoes: list[Execucao]
    fim: date | None
    """O pregão em cujo fechamento a posição já não existe (None: aberta no fim da Rodada)."""


def trades_da_rodada(resultado: ResultadoRodada) -> list[Trade]:
    """Os trades da Rodada, na ordem da primeira execução de cada um."""
    return montar_trades(
        execucoes=resultado.execucoes,
        posicoes=resultado.posicoes,
        pregoes=[p.data for p in resultado.patrimonio],
        creditos=resultado.creditos,
        ajustes=resultado.ajustes_corporativos,
    )


def montar_trades(
    *,
    execucoes: Sequence[Execucao],
    posicoes: Sequence[PosicaoDia],
    pregoes: Sequence[date],
    creditos: Sequence[Credito] = (),
    ajustes: Sequence[AjusteCorporativo] = (),
) -> list[Trade]:
    """Os trades a partir das execuções (na ordem do motor) e das posições no fechamento de cada pregão da Rodada."""
    if not pregoes:
        return []
    entregas: dict[str, list[Execucao]] = defaultdict(list)
    for x in execucoes:
        if x.entrega_exercicio is not None:
            entregas[x.entrega_exercicio.id_tese].append(x)
    acao, estrutura = _RegrasAcao(), _RegrasEstrutura(entregas)

    def regras(classe: str) -> _Regras:
        return estrutura if classe == CLASSE_OPCAO else acao

    presentes: dict[tuple[str, str], set[date]] = defaultdict(set)
    linhas: dict[tuple[str, str], list[PosicaoDia]] = defaultdict(list)
    for p in posicoes:
        r = regras(p.classe)
        presentes[(r.tipo, r.chave(p))].add(p.data)
        linhas[(r.tipo, r.chave(p))].append(p)
    # Os segmentos nascem na ordem das execuções (cronológica): a ordem de entrada dos trades.
    return [
        _trade(s, linhas[(s.regras.tipo, s.chave)], pregoes, creditos, ajustes)
        for s in _segmentos(execucoes, regras, presentes, pregoes)
    ]


def _segmentos(
    execucoes: Sequence[Execucao],
    regras: Callable[[str], _Regras],
    presentes: dict[tuple[str, str], set[date]],
    pregoes: Sequence[date],
) -> list[_Segmento]:
    abertos: dict[tuple[str, str], _Segmento] = {}
    todos: list[_Segmento] = []
    for x in execucoes:
        r = regras(x.classe)
        chave = (r.tipo, r.chave(x))
        segmento = abertos.get(chave)
        if segmento is not None and segmento.fim is not None and x.data > segmento.fim:
            segmento = None
        if segmento is None:
            segmento = _Segmento(r, chave[1], [], _fim_da_posicao(presentes[chave], pregoes, x.data))
            abertos[chave] = segmento
            todos.append(segmento)
        segmento.execucoes.append(x)
    return todos


def _fim_da_posicao(presente: set[date], pregoes: Sequence[date], desde: date) -> date | None:
    """O primeiro pregão a partir de `desde` em cujo fechamento a posição não existe (None se existe até o fim)."""
    for t in pregoes[bisect.bisect_left(pregoes, desde) :]:
        if t not in presente:
            return t
    return None


def _trade(
    s: _Segmento,
    linhas: Sequence[PosicaoDia],
    pregoes: Sequence[date],
    creditos: Sequence[Credito],
    ajustes: Sequence[AjusteCorporativo],
) -> Trade:
    regras = s.regras
    entradas = [x for x in s.execucoes if regras.e_entrada(x)]
    saidas = [x for x in s.execucoes if not regras.e_entrada(x)]
    primeira = s.execucoes[0]
    inicio = entradas[0].data if entradas else primeira.data
    janela = _Janela(s.chave, inicio, s.fim if s.fim is not None else pregoes[-1], s.fim)
    vida = [p for p in linhas if inicio <= p.data and (s.fim is None or p.data < s.fim)]
    fracoes = regras.fracoes(ajustes, janela)
    valor_final = ZERO
    if s.fim is None and vida:
        valor_final = sum((p.valor for p in vida if p.data == vida[-1].data), ZERO)
    custos = sum((x.custo for x in s.execucoes), ZERO)
    fluxo = sum((_fluxo(x) for x in s.execucoes), ZERO)
    em_dinheiro = sum((a.fracionamento.valor_fracao for a in fracoes), ZERO)
    pnl_bruto = fluxo + custos + regras.recebido(janela) + em_dinheiro + valor_final
    proventos = regras.proventos(creditos, janela)
    pnl_liquido = pnl_bruto - custos + proventos
    valor_entrada = abs(sum((_fluxo(x) for x in entradas), ZERO))
    ordem = next((x.ordem for x in entradas if x.ordem is not None), None)
    quantidade = regras.quantidade(entradas)
    motivo = _motivo_saida(saidas, s.fim, fracoes)
    caminho = _caminho(s, entradas, vida, pnl_liquido - proventos)
    descricao = regras.descricao(janela, ordem, entradas, vida)
    fechado = s.fim is not None
    return Trade(
        id_tese=ordem.id_tese if ordem is not None else primeira.id_tese,
        tese=None if ordem is None else ordem.tese,
        instrumento=descricao.instrumento,
        ativo=descricao.ativo,
        pernas=descricao.pernas,
        conviccao=None if ordem is None else ordem.conviccao,
        stop=None if ordem is None else ordem.stop,
        alvo=None if ordem is None else ordem.alvo,
        referencia_gatilho=None if ordem is None else ordem.referencia_gatilho,
        data_entrada=inicio,
        quantidade=quantidade,
        preco_entrada=regras.preco_entrada(entradas, quantidade),
        data_saida=None if s.fim is None else (saidas[-1].data if saidas else s.fim),
        preco_saida=regras.preco_saida(saidas, quantidade, janela) if fechado else None,
        motivo_saida=motivo if fechado else None,
        aberto=not fechado,
        day_trade=any(x.day_trade for x in saidas),
        pregoes=_contar(pregoes, inicio, (saidas[-1].data if saidas and fechado else janela.ultimo)),
        valor_entrada=valor_entrada,
        pnl_bruto=pnl_bruto,
        custos=custos,
        proventos=proventos,
        pnl_liquido=pnl_liquido,
        retorno=_fracao(pnl_liquido, valor_entrada),
        mfe=None if not caminho else _fracao(max(caminho), valor_entrada),
        mae=None if not caminho else _fracao(min(caminho), valor_entrada),
        alvo_antes_do_stop={"alvo": True, "stop": False}.get(motivo or "") if fechado else None,
    )


def _motivo_saida(saidas: Sequence[Execucao], fim: date | None, fracoes: Sequence[AjusteCorporativo]) -> str | None:
    for x in saidas:
        if x.motivo_saida is not None:
            return x.motivo_saida
    if fim is not None and any(a.fracionamento.quantidade_depois == 0 for a in fracoes):
        return MOTIVO_EVENTO_CORPORATIVO
    return None


def _pernas(entradas: Sequence[Execucao]) -> str:
    """As pernas da abertura: ticker da série e o sinal (compra +1, venda −1)."""
    return ";".join(f"{x.ativo}:{'+1' if x.lado == 'compra' else '-1'}" for x in entradas)


def _objeto(vida: Sequence[PosicaoDia]) -> str:
    return next((p.objeto for p in vida if p.objeto is not None), "")


def _caminho(
    s: _Segmento, entradas: Sequence[Execucao], vida: Sequence[PosicaoDia], resultado_final: Decimal
) -> list[Decimal]:
    """O resultado da posição no fechamento de cada pregão da vida (favorável e adverso) e o resultado final."""
    if not entradas:
        return []
    por_dia: dict[date, list[PosicaoDia]] = defaultdict(list)
    for p in vida:
        por_dia[p.data].append(p)
    pontos: list[Decimal] = []
    for t in sorted(por_dia):
        fluxo = sum((_fluxo(x) for x in s.execucoes if x.data <= t), ZERO)
        favoravel = sum((p.quantidade * (p.maxima if p.quantidade > 0 else p.minima) for p in por_dia[t]), ZERO)
        adverso = sum((p.quantidade * (p.minima if p.quantidade > 0 else p.maxima) for p in por_dia[t]), ZERO)
        pontos += [fluxo + favoravel, fluxo + adverso]
    if s.fim is not None:
        pontos.append(resultado_final)
    return pontos


def _fracao(valor: Decimal, base: Decimal) -> float | None:
    return None if base == 0 else float(valor / base)


def _contar(pregoes: Sequence[date], de: date, ate: date) -> int:
    return bisect.bisect_right(pregoes, ate) - bisect.bisect_left(pregoes, de)
