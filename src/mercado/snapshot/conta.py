"""`ContaView`: a Conta simulada no fechamento de D como o Snapshot a mostra, somente leitura.

O Snapshot nunca recebe a `Conta` do motor (mutável): recebe esta fotografia imutável, com cada posição (id, Tese,
instrumento, quantidade, custo, valor e P&L no fechamento de D, dias em aberto, stop/alvo/prazo e convicção) e o
quadro das Regras de risco (patrimônio, caixa livre e reservado, exposição bruta e o que ainda cabe nos tetos de
`config/backtest.yaml`). `conta_view` monta a visão a partir da Conta e dos preços de fechamento de D do motor
(`EstadoMotor.precos_fechamento`: um por ativo com posição e um por chave de série das estruturas); `ContaView.vazia`
é a Conta nova (só o capital inicial), usada pelo Snapshot isolado.

Margens pela camada canônica do motor (`backtest.risco.limites_da_conta`, a mesma que `_avaliar_abertura` e
`risco_opcoes` usam para dimensionar): exposição bruta = soma do valor das posições em ações; prêmios investidos =
débito líquido das estruturas (`estruturas.premio_investido`); margens, tetos e o risco da operação de convicção 5
(`risco_da_operacao`, com o fator da convicção 5) vêm de `LimitesConta`.
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from datetime import date
from decimal import Decimal
from typing import TypedDict

from mercado.backtest.config import CfgBacktest
from mercado.backtest.conta import ZERO, Conta, Posicao
from mercado.backtest.estruturas import Estrutura, premio_investido
from mercado.backtest.ordens import CONVICCOES, Instrumento, ReferenciaGatilho
from mercado.backtest.risco import limites_da_conta


@dataclass(frozen=True)
class PosicaoView:
    """Uma posição aberta em D (ação ou estrutura de opções), identificada pela Tese que a abriu."""

    id_posicao: str
    """O id da Tese da posição: é por ele que a Decisão revisa a posição."""
    instrumento: Instrumento
    ativo: str
    """O ativo (ação/ETF) ou o objeto das opções."""
    pernas: tuple[str, ...]
    """Nas estruturas, cada perna como `+TICKER` (comprada) ou `-TICKER` (vendida); vazio numa ação."""
    quantidade: int
    custo: Decimal
    """O que a posição custou (com os custos de compra); numa estrutura, o prêmio líquido pago (negativo se
    recebido)."""
    valor: Decimal
    """Valor de mercado no fechamento de D (perna vendida negativa)."""
    preco: Decimal
    """Fechamento de D (ação) ou prêmio líquido por unidade no fechamento de D (estrutura)."""
    aberta_em: date
    dias_em_aberto: int
    """Pregões de `aberta_em` até D, os dois inclusive (como o prazo do motor conta)."""
    stop: Decimal | None
    alvo: Decimal | None
    prazo_pregoes: int | None
    referencia_gatilho: ReferenciaGatilho
    conviccao: int
    tese: str | None
    vencimento: date | None
    """O vencimento das opções da estrutura (nulo numa ação)."""
    acoes_cobertas: int
    """Numa ação: quantas das ações estão travadas como cobertura de vendas cobertas, pelo motor
    (`Conta.acoes_cobertas`, calculado na montagem da visão); zero numa estrutura."""

    @property
    def resultado(self) -> Decimal:
        """P&L não realizado em reais (valor − custo)."""
        return self.valor - self.custo

    @property
    def resultado_pct(self) -> Decimal | None:
        """P&L sobre o custo (nulo com custo zero)."""
        return None if self.custo == 0 else self.resultado / abs(self.custo)


@dataclass(frozen=True)
class RiscoView:
    """Os números das Regras de risco em D: o que a Conta tem e o que ainda cabe em cada teto."""

    patrimonio: Decimal
    caixa: Decimal
    caixa_reservado: Decimal
    caixa_livre: Decimal
    ir_a_pagar: Decimal
    exposicao_bruta: Decimal
    margem_exposicao: Decimal
    teto_ativo: Decimal
    teto_setor_pct: Decimal
    premios_investidos: Decimal
    margem_premios: Decimal
    premio_max_operacao: Decimal
    risco_por_operacao: Decimal
    """Perda máxima até o stop de uma operação de convicção `CONVICCAO_MAXIMA` (`risco_da_operacao`); as demais
    convicções: proporcional aos `fatores_conviccao`."""
    fatores_conviccao: tuple[Decimal, ...]
    exigir_stop: bool
    instrumentos_permitidos: tuple[str, ...]

    @property
    def exposicao_pct(self) -> Decimal:
        return ZERO if self.patrimonio == 0 else self.exposicao_bruta / self.patrimonio

    def das_regras(self, cfg: CfgBacktest) -> bool:
        """Se este quadro foi montado com as Regras de risco de `cfg`: confere cada número que vem das Regras
        (recalculado por `_numeros_das_regras`, a mesma função que `conta_view` usa para montar o quadro, sobre o
        patrimônio e o que está investido) e as Regras copiadas."""
        esperado = _numeros_das_regras(self.patrimonio, self.exposicao_bruta, self.premios_investidos, cfg)
        return all(getattr(self, campo) == valor for campo, valor in esperado.items())


class _NumerosDasRegras(TypedDict):
    """Os campos de `RiscoView` que vêm das Regras de risco (mesmos nomes e tipos; o mypy confere o `**` em
    `conta_view`)."""

    margem_exposicao: Decimal
    teto_ativo: Decimal
    teto_setor_pct: Decimal
    margem_premios: Decimal
    premio_max_operacao: Decimal
    risco_por_operacao: Decimal
    fatores_conviccao: tuple[Decimal, ...]
    exigir_stop: bool
    instrumentos_permitidos: tuple[str, ...]


def _numeros_das_regras(
    patrimonio: Decimal, exposicao: Decimal, investido: Decimal, cfg: CfgBacktest
) -> _NumerosDasRegras:
    """Os campos de `RiscoView` que vêm das Regras de risco de `cfg` (margens e tetos de `limites_da_conta` sobre o
    `patrimonio`, a `exposicao` bruta e os prêmios `investido`s, e as Regras copiadas). Fonte única: `conta_view` monta
    o quadro com ela e `RiscoView.das_regras` confere o quadro contra ela."""
    r = cfg.risco
    tetos = limites_da_conta(patrimonio, cfg)
    return _NumerosDasRegras(
        margem_exposicao=tetos.margem_exposicao(exposicao),
        teto_ativo=tetos.teto_ativo,
        teto_setor_pct=r.teto_setor,
        margem_premios=tetos.margem_premios(investido),
        premio_max_operacao=tetos.premio_max_operacao,
        risco_por_operacao=tetos.risco_da_operacao(CONVICCAO_MAXIMA),
        fatores_conviccao=tuple(r.fator_conviccao),
        exigir_stop=r.exigir_stop,
        instrumentos_permitidos=tuple(r.instrumentos_permitidos),
    )


@dataclass(frozen=True)
class ContaView:
    """A Conta em D, somente leitura: as posições ordenadas pelo id e o quadro de risco."""

    d: date
    posicoes: tuple[PosicaoView, ...]
    risco: RiscoView

    def acao(self, ativo: str) -> PosicaoView | None:
        """A posição em ação aberta em `ativo` (uma por ativo), se houver."""
        return next((p for p in self.posicoes if p.instrumento == "acao" and p.ativo == ativo), None)

    def vendas_cobertas(self, ativo: str) -> tuple[PosicaoView, ...]:
        """As vendas cobertas abertas sobre `ativo` (para citar os ids nas mensagens; a contagem das ações travadas é a
        do motor, `acoes_cobertas`)."""
        return tuple(p for p in self.posicoes if p.instrumento == "venda_coberta" and p.ativo == ativo)

    def acoes_cobertas(self, ativo: str) -> int:
        """Ações de `ativo` travadas como cobertura (`Conta.acoes_cobertas` do motor, gravado na montagem da visão)."""
        p = self.acao(ativo)
        return 0 if p is None else p.acoes_cobertas

    def acoes_livres(self, ativo: str) -> int:
        """Ações de `ativo` na carteira que não cobrem nenhuma venda coberta (`Conta.acoes_livres` do motor)."""
        p = self.acao(ativo)
        return 0 if p is None else p.quantidade - p.acoes_cobertas

    @classmethod
    def vazia(cls, d: date, cfg: CfgBacktest) -> ContaView:
        """A Conta nova em D: só o capital inicial de `cfg` em caixa."""
        return conta_view(Conta.nova(cfg.capital_inicial), d, {}, cfg, pregoes=(d,))


CONVICCAO_MAXIMA = max(CONVICCOES)
"""A convicção cujo risco por operação o quadro mostra (`RiscoView.risco_por_operacao`)."""


class PrecoAusente(KeyError):
    """Falta o preço de fechamento de D de uma posição (ativo ou chave de série)."""


def conta_view(
    conta: Conta,
    d: date,
    precos: Mapping[str, Decimal],
    cfg: CfgBacktest,
    *,
    pregoes: Sequence[date],
    teses: Mapping[str, str] | None = None,
) -> ContaView:
    """A visão da `conta` no fechamento de `d` com os `precos` de fechamento de D (os do motor), as Regras de `cfg`,
    os `pregoes` até D (para os dias em aberto) e o texto das `teses` por id (o que a Decisão de abertura escreveu)."""
    teses = teses or {}
    try:
        posicoes = [
            _posicao_acao(p, d, precos, pregoes, teses, cobertas=conta.acoes_cobertas(p.ativo))
            for p in conta.posicoes.values()
        ]
        posicoes += [_posicao_estrutura(e, d, precos, pregoes, teses) for e in conta.estruturas.values()]
        valor_posicoes = conta.valor_posicoes(precos)
        exposicao = sum((p.quantidade * precos[p.ativo] for p in conta.posicoes.values()), ZERO)
        investido = sum((premio_investido(e, precos) for e in conta.estruturas.values()), ZERO)
    except KeyError as erro:
        raise PrecoAusente(f"sem preço de fechamento de {d} para {erro.args[0]}") from erro
    patrimonio = conta.caixa + valor_posicoes
    risco = RiscoView(
        patrimonio=patrimonio,
        caixa=conta.caixa,
        caixa_reservado=conta.caixa_reservado,
        caixa_livre=conta.caixa_livre,
        ir_a_pagar=conta.ir_a_pagar,
        exposicao_bruta=exposicao,
        premios_investidos=investido,
        **_numeros_das_regras(patrimonio, exposicao, investido, cfg),
    )
    return ContaView(d=d, posicoes=tuple(sorted(posicoes, key=lambda p: p.id_posicao)), risco=risco)


def _dias(aberta_em: date, d: date, pregoes: Sequence[date]) -> int:
    return sum(1 for p in pregoes if aberta_em <= p <= d)


def _posicao_acao(
    p: Posicao,
    d: date,
    precos: Mapping[str, Decimal],
    pregoes: Sequence[date],
    teses: Mapping[str, str],
    *,
    cobertas: int,
) -> PosicaoView:
    preco = precos[p.ativo]
    return PosicaoView(
        id_posicao=p.id_tese,
        instrumento="acao",
        ativo=p.ativo,
        pernas=(),
        quantidade=p.quantidade,
        custo=p.quantidade * p.custo_medio,
        valor=p.quantidade * preco,
        preco=preco,
        aberta_em=p.aberta_em,
        dias_em_aberto=_dias(p.aberta_em, d, pregoes),
        stop=p.gatilhos.stop,
        alvo=p.gatilhos.alvo,
        prazo_pregoes=p.gatilhos.prazo_pregoes,
        referencia_gatilho=p.gatilhos.referencia_gatilho,
        conviccao=p.conviccao,
        tese=teses.get(p.id_tese),
        vencimento=None,
        acoes_cobertas=cobertas,
    )


def _posicao_estrutura(
    e: Estrutura, d: date, precos: Mapping[str, Decimal], pregoes: Sequence[date], teses: Mapping[str, str]
) -> PosicaoView:
    valor = e.valor(precos)
    return PosicaoView(
        id_posicao=e.id_tese,
        instrumento=e.instrumento,
        ativo=e.objeto,
        pernas=tuple(("+" if perna.comprada else "-") + perna.serie.ticker for perna in e.pernas),
        quantidade=e.quantidade,
        custo=sum((perna.sinal * e.quantidade * perna.premio_medio for perna in e.pernas), ZERO),
        valor=valor,
        preco=valor / e.quantidade,
        aberta_em=e.aberta_em,
        dias_em_aberto=_dias(e.aberta_em, d, pregoes),
        stop=e.gatilhos.stop,
        alvo=e.gatilhos.alvo,
        prazo_pregoes=e.gatilhos.prazo_pregoes,
        referencia_gatilho=e.gatilhos.referencia_gatilho,
        conviccao=e.conviccao,
        tese=teses.get(e.id_tese),
        vencimento=e.vencimento,
        acoes_cobertas=0,
    )
