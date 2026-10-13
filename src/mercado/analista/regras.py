"""A camada 2 da validação da Decisão (PRD RF-13, RF-14, RF-16) e a porta de validação (`validar`).

`regras` confere a Decisão contra a Conta e o mercado de D (`ContextoDecisao`) com as funções que o motor usa para
recusar Ordens (`backtest.risco`, `backtest.risco_opcoes`, `backtest.estruturas`), para que uma Decisão válida vire
Ordens que o motor aceita:

- toda posição aberta tem exatamente uma revisão, e só posições abertas são revisadas;
- `novo_stop`/`novo_alvo` só em `ajustar`, e `ajustar` traz pelo menos um deles;
- stop e alvo com no máximo 2 casas (tick de R$ 0,01) e do lado certo da referência de D para a direção da
  posição (`risco.gatilhos_fora_da_referencia`): o fechamento do ativo/objeto (`referencia_gatilho = "objeto"`) ou o
  prêmio (`"premio"`, só opções), pela `risco_opcoes.referencia_do_gatilho` do motor também no `ajustar` (cada perna
  da posição resolvida para a série viva de D, com a marcação de D; série que não resolve = erro explícito);
- stop de ação afrouxado só até o risco da operação da convicção da abertura (`risco.stop_afrouxado_demais`);
- `fechar` uma posição em ação só sem ações travadas por venda coberta (o motor só vende as livres e a recompra da
  venda coberta só executa no pregão seguinte: fecharia parte da posição, ou nada);
- instrumento permitido pelas Regras de risco (`ContextoDecisao.cfg`); ação/ETF no Universo de D, opções sobre objeto
  de opções do Universo;
- séries coerentes com o instrumento (quantidade de pernas, séries vivas em D do mesmo objeto pela
  `risco_opcoes.resolver_series`, desenho de `estruturas.montar_pernas`), sem séries repetidas e com prêmio de
  referência;
- uma posição por ativo em ações (nem duas novas no mesmo ativo, nem nova onde já há posição) e venda coberta só
  sobre ações livres já na carteira que não estão sendo fechadas.

Cada violação vira um `ErroDecisao` com o local (`novas[1]`, `revisao[0]`) e uma mensagem específica, que volta ao
analista na nova tentativa (RF-14). O dimensionamento (tetos, caixa, lote) continua sendo do motor: uma Ordem válida
pode sair menor ou ser recusada por falta de margem, com o motivo no registro da Rodada.

`validar` é a porta única: schema (camada 1, `decisao.ler_decisao`), o `Desanonimizador` do modo anonimizado (se
houver) e as regras; a `Validacao` que ela devolve (com o contexto de D usado) é o que `conversao.para_ordens`
converte (as regras rodam uma vez, e a conversão usa o mesmo contexto).
"""

from __future__ import annotations

from collections import Counter
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass
from datetime import date
from decimal import Decimal
from typing import Any, Protocol

from mercado.analista.decisao import (
    Decisao,
    DecisaoInvalida,
    ErroDecisao,
    OperacaoNova,
    RevisaoPosicao,
    em_reais,
    ler_decisao,
    lista_de_erros,
)
from mercado.arquivos import decimal_sem_zeros
from mercado.backtest.config import CfgBacktest
from mercado.backtest.estruturas import Sinal, montar_pernas
from mercado.backtest.marcacao import marcar
from mercado.backtest.ordens import PERNAS_NA_ABERTURA, ReferenciaGatilho
from mercado.backtest.painel import SerieOpcao, VisaoPregao
from mercado.backtest.risco import gatilhos_fora_da_referencia, risco_da_operacao, stop_afrouxado_demais
from mercado.backtest.risco_opcoes import referencia_do_gatilho, resolver_series
from mercado.snapshot.conta import ContaView, PosicaoView

# --- contexto de D -------------------------------------------------------------------------------------------------


class RegrasDivergentes(ValueError):
    """A `ContaView` (ou o contexto de D) foi montada com outras Regras de risco que as esperadas."""


@dataclass(frozen=True)
class ContextoDecisao:
    """O que a validação precisa saber de D além da Decisão: a Conta (somente leitura), o Universo, como achar
    preços e séries como o motor os acha no passo 10 do pregão D e as Regras de risco da Versão.

    `preco(ativo)` é o último fechamento até D (o preço de referência do motor); `serie(ticker)` é a série viva em D
    com esse ticker (`VisaoPregao.serie_opcao`); `premio(serie)` é o prêmio de referência da série em D (a marcação
    do motor). Nulo = não há. `cfg` é a fonte única das Regras de risco (as mesmas da `ContaView` e do motor; a
    construção recusa uma `ContaView` cujo quadro de risco não sai dessas Regras, `RiscoView.das_regras`)."""

    conta: ContaView
    universo: frozenset[str]
    """Ações/ETFs do Universo de D."""
    objetos_opcoes: frozenset[str]
    """Objetos de opções do Universo de D."""
    preco: Callable[[str], Decimal | None]
    serie: Callable[[str], SerieOpcao | None]
    premio: Callable[[SerieOpcao], Decimal | None]
    cfg: CfgBacktest

    def __post_init__(self) -> None:
        if not self.conta.risco.das_regras(self.cfg):
            raise RegrasDivergentes("a ContaView foi montada com outras Regras de risco que as do contexto (cfg)")

    @property
    def d(self) -> date:
        return self.conta.d

    @property
    def instrumentos_permitidos(self) -> tuple[str, ...]:
        return tuple(self.cfg.risco.instrumentos_permitidos)

    @classmethod
    def de_tabelas(
        cls,
        conta: ContaView,
        *,
        universo: Sequence[str],
        objetos_opcoes: Sequence[str] = (),
        precos: Mapping[str, Decimal],
        series: Sequence[SerieOpcao] = (),
        premios: Mapping[str, Decimal] | None = None,
        cfg: CfgBacktest,
    ) -> ContextoDecisao:
        """O contexto a partir de tabelas prontas: `precos` por ativo, as `series` vivas em D, os `premios` por
        ticker da série e as Regras `cfg` (as mesmas com que a `conta` foi montada)."""
        por_ticker = {s.ticker: s for s in series}
        premios = dict(premios or {})
        return cls(
            conta=conta,
            universo=frozenset(universo),
            objetos_opcoes=frozenset(objetos_opcoes),
            preco=precos.get,
            serie=por_ticker.get,
            premio=lambda s: premios.get(s.ticker),
            cfg=cfg,
        )


def contexto_do_pregao(visao: VisaoPregao, conta: ContaView, cfg: CfgBacktest) -> ContextoDecisao:
    """O contexto de D a partir da visão do motor no pregão (`VisaoPregao` do PainelPIT, ADR 0010): Universo, último
    fechamento, série viva e marcação do prêmio exatamente como o risco do motor os vê."""
    if visao.t != conta.d:
        raise ValueError(f"visão do pregão {visao.t} com a Conta de {conta.d}")

    def preco(ativo: str) -> Decimal | None:
        barra = visao.ultima_barra(ativo)
        return None if barra is None else barra.fechamento

    def premio(serie: SerieOpcao) -> Decimal | None:
        try:
            return marcar(serie, visao, cfg.opcoes).preco
        except RuntimeError:  # objeto sem preço até D: sem marcação
            return None

    return ContextoDecisao(
        conta=conta,
        universo=visao.universo(),
        objetos_opcoes=visao.objetos_opcoes(),
        preco=preco,
        serie=visao.serie_opcao,
        premio=premio,
        cfg=cfg,
    )


# --- revisão da carteira -------------------------------------------------------------------------------------------


def _centavos(valor: float | None, local: str, campo: str, erros: list[ErroDecisao]) -> Decimal | None:
    if valor is None:
        return None
    try:
        return em_reais(valor)
    except ValueError as erro:
        erros.append(ErroDecisao(f"{local}.{campo}", str(erro)))
        return None


def _legivel(valor: Decimal) -> Decimal:
    """O mesmo número com casas legíveis na mensagem (`39.6400000000` → `39.64`); o valor não muda."""
    centavos = valor.quantize(Decimal("0.01"))
    return centavos if centavos == valor else decimal_sem_zeros(valor)


def _descricao_referencia(referencia: ReferenciaGatilho, valor: Decimal, d: date) -> str:
    alvo = "o fechamento do objeto/ativo" if referencia == "objeto" else "o prêmio de referência"
    return f"referência = {alvo} em {d.isoformat()}: {valor}"


def _referencia_da_posicao(p: PosicaoView, ctx: ContextoDecisao) -> tuple[Decimal, bool] | str:
    """O preço de referência dos gatilhos da posição em D e se ela ganha com a alta dele, como o motor calcula no
    `ajustar`: ação = o fechamento de D (`risco._avaliar_ajuste`); estrutura = `risco_opcoes.referencia_do_gatilho`
    com cada perna resolvida para a série viva de D e o prêmio da marcação de D (`_avaliar_ajuste_estrutura`). Um
    texto = o motivo de não haver como conferir."""
    d = ctx.d.isoformat()
    if p.instrumento == "acao":
        return p.preco, True
    pernas: list[tuple[SerieOpcao, Sinal]] = []
    premios: dict[str, Decimal] = {}
    for perna in p.pernas:
        ticker = perna.lstrip("+-")
        serie = ctx.serie(ticker)
        if serie is None:
            return f"série {ticker} da posição sem negócio até {d} (ou já vencida): não há como conferir o ajuste"
        sinal: Sinal = -1 if perna.startswith("-") else 1
        pernas.append((serie, sinal))
        premio = ctx.premio(serie)
        if premio is None and p.referencia_gatilho == "premio":
            return f"série {ticker} da posição sem prêmio de referência em {d}: não há como conferir o ajuste"
        if premio is not None:
            premios[serie.chave] = premio
    objeto = ctx.preco(p.ativo)
    if objeto is None:
        return f"{p.ativo} sem preço até {d}: não há como conferir o ajuste"
    return referencia_do_gatilho(p.instrumento, p.referencia_gatilho, tuple(pernas), premios, objeto)


def _regra_ajuste(r: RevisaoPosicao, p: PosicaoView, ctx: ContextoDecisao, local: str) -> list[ErroDecisao]:
    erros: list[ErroDecisao] = []
    novo_stop = _centavos(r.novo_stop, local, "novo_stop", erros)
    novo_alvo = _centavos(r.novo_alvo, local, "novo_alvo", erros)
    if erros:
        return erros
    stop = p.stop if novo_stop is None else novo_stop
    alvo = p.alvo if novo_alvo is None else novo_alvo
    resolvida = _referencia_da_posicao(p, ctx)
    if isinstance(resolvida, str):
        return [ErroDecisao(local, resolvida)]
    referencia, alta = _legivel(resolvida[0]), resolvida[1]
    if p.instrumento == "acao" and novo_stop is not None and p.stop is not None:
        risco = risco_da_operacao(ctx.conta.risco.patrimonio, p.conviccao, ctx.cfg)
        afrouxado = stop_afrouxado_demais(
            p.quantidade, referencia, p.stop, novo_stop, conviccao=p.conviccao, risco=risco
        )
        if afrouxado is not None:
            erros.append(ErroDecisao(local, f"{afrouxado}; afrouxe menos ou feche a posição"))
    fora = gatilhos_fora_da_referencia(stop, alvo, referencia, alta=alta)
    if fora is not None:
        lado = "alta" if alta else "queda"
        descricao = _descricao_referencia(p.referencia_gatilho, referencia, ctx.d)
        erros.append(
            ErroDecisao(local, f"{fora} ({descricao}; a posição {p.instrumento} ganha com a {lado} da referência)")
        )
    return erros


def _regra_fechamento(p: PosicaoView, ctx: ContextoDecisao, local: str) -> list[ErroDecisao]:
    """Fechar ações que cobrem venda coberta: o motor só vende as livres (`risco.avaliar_ordem`), e a recompra da
    venda coberta na mesma Decisão só executa no pregão seguinte."""
    if p.instrumento != "acao":
        return []
    cobertas = p.acoes_cobertas  # do motor (`Conta.acoes_cobertas`), gravado na ContaView
    if cobertas <= 0:
        return []
    ids = ", ".join(v.id_posicao for v in ctx.conta.vendas_cobertas(p.ativo))
    return [
        ErroDecisao(
            local,
            f"fechar {p.ativo}: {cobertas} das {p.quantidade} ações cobrem a venda coberta {ids}; recompre a venda "
            "coberta antes (fechá-la nesta Decisão só executa no pregão seguinte) ou mantenha as ações",
        )
    ]


def _regras_revisao(dec: Decisao, ctx: ContextoDecisao) -> list[ErroDecisao]:
    erros: list[ErroDecisao] = []
    abertas = {p.id_posicao: p for p in ctx.conta.posicoes}
    contagem = Counter(r.id_posicao for r in dec.revisao)
    for i, r in enumerate(dec.revisao):
        local = f"revisao[{i}]"
        posicao = abertas.get(r.id_posicao)
        if posicao is None:
            ids = ", ".join(abertas) or "nenhuma"
            erros.append(ErroDecisao(local, f"{r.id_posicao!r} não é posição aberta em D (abertas: {ids})"))
            continue
        if r.acao != "ajustar":
            if r.novo_stop is not None or r.novo_alvo is not None:
                erros.append(ErroDecisao(local, f"novo_stop/novo_alvo só valem com acao 'ajustar' (veio {r.acao!r})"))
            elif r.acao == "fechar":
                erros += _regra_fechamento(posicao, ctx, local)
            continue
        if r.novo_stop is None and r.novo_alvo is None:
            erros.append(ErroDecisao(local, "ajustar sem novo_stop nem novo_alvo: para não mudar nada, use 'manter'"))
            continue
        erros += _regra_ajuste(r, posicao, ctx, local)
    for id_posicao, vezes in contagem.items():
        if vezes > 1 and id_posicao in abertas:
            erros.append(
                ErroDecisao(
                    "revisao", f"posição {id_posicao!r} revisada {vezes} vezes: exatamente uma revisão por posição"
                )
            )
    for id_posicao, p in abertas.items():
        if id_posicao not in contagem:
            erros.append(
                ErroDecisao(
                    "revisao",
                    f"posição aberta {id_posicao!r} ({p.instrumento} {p.ativo}) sem revisão: "
                    "toda posição aberta precisa de manter, ajustar ou fechar",
                )
            )
    return erros


# --- operações novas -----------------------------------------------------------------------------------------------


@dataclass(frozen=True)
class _Carteira:
    """O que as operações novas precisam saber da carteira e das revisões da mesma Decisão."""

    fechando: frozenset[str]
    """Ativos cujas ações a Decisão fecha."""
    repetidas: Mapping[str, int]
    """Ativo → quantas operações novas em ação o abrem."""


def _carteira(dec: Decisao, ctx: ContextoDecisao) -> _Carteira:
    fechadas = {r.id_posicao for r in dec.revisao if r.acao == "fechar"}
    fechando = frozenset(p.ativo for p in ctx.conta.posicoes if p.instrumento == "acao" and p.id_posicao in fechadas)
    repetidas = Counter(op.ativo for op in dec.novas if op.instrumento == "acao")
    return _Carteira(fechando, repetidas)


def _gatilhos_da_nova(
    op: OperacaoNova, referencia: Decimal, alta: bool, ctx: ContextoDecisao, local: str
) -> list[ErroDecisao]:
    erros: list[ErroDecisao] = []
    stop = _centavos(op.stop, local, "stop", erros)
    alvo = _centavos(op.alvo, local, "alvo", erros)
    if erros:
        return erros
    referencia = _legivel(referencia)
    fora = gatilhos_fora_da_referencia(stop, alvo, referencia, alta=alta)
    if fora is None:
        return []
    lado = "alta" if alta else "queda"
    descricao = _descricao_referencia(op.referencia_gatilho, referencia, ctx.d)
    return [ErroDecisao(local, f"{fora} ({descricao}; {op.instrumento} ganha com a {lado} da referência)")]


def _regras_nova_acao(op: OperacaoNova, ctx: ContextoDecisao, local: str, carteira: _Carteira) -> list[ErroDecisao]:
    erros: list[ErroDecisao] = []
    if op.series:
        erros.append(ErroDecisao(f"{local}.series", "operação em ação não leva séries de opção"))
    if op.referencia_gatilho == "premio":
        erros.append(ErroDecisao(f"{local}.referencia_gatilho", "gatilho pelo prêmio só vale para opções"))
    if op.ativo not in ctx.universo:
        erros.append(ErroDecisao(f"{local}.ativo", f"{op.ativo} fora do Universo em {ctx.d.isoformat()}"))
        return erros
    existente = ctx.conta.acao(op.ativo)
    if existente is not None:
        erros.append(
            ErroDecisao(
                f"{local}.ativo",
                f"já há posição em {op.ativo} ({existente.id_posicao}): uma posição por ativo; "
                "ajuste a existente (fechar e reabrir no mesmo dia não vale)",
            )
        )
    vezes = carteira.repetidas[op.ativo]
    if vezes > 1:
        erros.append(ErroDecisao(f"{local}.ativo", f"{vezes} operações novas abrem {op.ativo}: uma posição por ativo"))
    if erros:
        return erros
    referencia = ctx.preco(op.ativo)
    if referencia is None:
        return [ErroDecisao(f"{local}.ativo", f"{op.ativo} sem preço até {ctx.d.isoformat()}")]
    return _gatilhos_da_nova(op, referencia, True, ctx, local)


def _regra_venda_coberta(op: OperacaoNova, ctx: ContextoDecisao, local: str, carteira: _Carteira) -> list[ErroDecisao]:
    """A venda coberta trava ações livres do objeto que já estão na carteira e ficam nela (`risco_opcoes` dimensiona
    pelas ações livres)."""
    acoes = ctx.conta.acao(op.ativo)
    if acoes is None or op.ativo in carteira.fechando:
        return [
            ErroDecisao(
                f"{local}.instrumento",
                f"venda coberta exige ações de {op.ativo} na carteira (que não estejam sendo fechadas nesta Decisão)",
            )
        ]
    if ctx.conta.acoes_livres(op.ativo) <= 0:
        ids = ", ".join(v.id_posicao for v in ctx.conta.vendas_cobertas(op.ativo))
        return [
            ErroDecisao(
                f"{local}.instrumento",
                f"venda coberta sem ações livres de {op.ativo}: as {acoes.quantidade} ações já "
                f"cobrem a venda coberta {ids}",
            )
        ]
    return []


def _regras_nova_opcoes(op: OperacaoNova, ctx: ContextoDecisao, local: str, carteira: _Carteira) -> list[ErroDecisao]:
    d = ctx.d
    if op.ativo not in ctx.objetos_opcoes:
        return [ErroDecisao(f"{local}.ativo", f"{op.ativo} não é objeto de opções do Universo em {d.isoformat()}")]
    pernas_esperadas = PERNAS_NA_ABERTURA[op.instrumento]
    if len(op.series) != pernas_esperadas:
        return [
            ErroDecisao(
                f"{local}.series",
                f"{op.instrumento} exige {pernas_esperadas} série(s) de opção, vieram {len(op.series)}",
            )
        ]
    if len(set(op.series)) != len(op.series):
        return [ErroDecisao(f"{local}.series", "séries repetidas")]
    series, motivos = resolver_series(op.series, op.ativo, ctx.serie, d)
    if motivos:
        return [ErroDecisao(f"{local}.series", m) for m in motivos]
    pernas = montar_pernas(op.instrumento, series)
    if isinstance(pernas, str):
        return [ErroDecisao(f"{local}.series", pernas)]
    if op.instrumento == "venda_coberta":
        cobertura = _regra_venda_coberta(op, ctx, local, carteira)
        if cobertura:
            return cobertura
    erros: list[ErroDecisao] = []
    premios: dict[str, Decimal] = {}
    for serie, _ in pernas:
        premio = ctx.premio(serie)
        if premio is None or premio <= 0:
            erros.append(ErroDecisao(f"{local}.series", f"série {serie.ticker} sem prêmio de referência em D"))
        else:
            premios[serie.chave] = premio
    objeto = ctx.preco(op.ativo)
    if objeto is None:
        erros.append(ErroDecisao(f"{local}.ativo", f"{op.ativo} sem preço até {d.isoformat()}"))
    if erros or objeto is None:
        return erros
    referencia, alta = referencia_do_gatilho(op.instrumento, op.referencia_gatilho, pernas, premios, objeto)
    return _gatilhos_da_nova(op, referencia, alta, ctx, local)


def _regras_novas(dec: Decisao, ctx: ContextoDecisao) -> list[ErroDecisao]:
    erros: list[ErroDecisao] = []
    carteira = _carteira(dec, ctx)
    for i, op in enumerate(dec.novas):
        local = f"novas[{i}]"
        if op.instrumento not in ctx.instrumentos_permitidos:
            permitidos = ", ".join(ctx.instrumentos_permitidos)
            erros.append(
                ErroDecisao(f"{local}.instrumento", f"{op.instrumento} não é permitido (permitidos: {permitidos})")
            )
        elif op.instrumento == "acao":
            erros += _regras_nova_acao(op, ctx, local, carteira)
        else:
            erros += _regras_nova_opcoes(op, ctx, local, carteira)
    return erros


def regras(dec: Decisao, ctx: ContextoDecisao) -> tuple[ErroDecisao, ...]:
    """As violações da camada 2 (vazio = Decisão válida em D): revisão da carteira e operações novas."""
    return (*_regras_revisao(dec, ctx), *_regras_novas(dec, ctx))


# --- a porta de validação ------------------------------------------------------------------------------------------


class Desanonimizador(Protocol):
    """O modo anonimizado na validação e na nova tentativa (implementação: `analista.conversao.Desanonimizacao`).

    `desfazer` devolve a Decisão nos ativos, séries, Teses e preços reais (códigos `A01…`/`O01…`, séries e Teses
    codificadas, preços na escala base 100 traduzidos de volta) antes das regras e da conversão; um código que não é
    do Snapshot de D (inclusive um ticker real escrito pelo analista) é `DecisaoInvalida`. `anonimizar_erros` e
    `anonimizar_texto` escrevem o que volta ao analista na nova tentativa (as mensagens das regras citam tickers,
    datas e preços reais; a Decisão recusada é o texto do próprio analista) sem nada que identifique empresa ou
    época."""

    def desfazer(self, decisao: Decisao) -> Decisao: ...

    def anonimizar_erros(self, texto: str) -> str: ...

    def anonimizar_texto(self, texto: str) -> str: ...


@dataclass(frozen=True)
class Validacao:
    """O resultado das duas camadas: a Decisão lida (já desanonimizada; nula se fora do schema), as violações e o
    contexto de D contra o qual ela foi validada (é com ele que `conversao.para_ordens` converte: nunca com outro)."""

    decisao: Decisao | None
    erros: tuple[ErroDecisao, ...]
    ctx: ContextoDecisao

    @property
    def valida(self) -> bool:
        return self.decisao is not None and not self.erros

    def mensagem(self) -> str:
        """Os erros, um por linha, para a nova tentativa do analista."""
        return lista_de_erros(self.erros)

    def exigir(self) -> Decisao:
        """A Decisão válida; `DecisaoInvalida` com os erros se não for."""
        if self.decisao is None or self.erros:
            raise DecisaoInvalida(self.erros)
        return self.decisao


def validar(
    bruto: str | bytes | Mapping[str, Any] | Decisao, ctx: ContextoDecisao, anon: Desanonimizador | None = None
) -> Validacao:
    """Camada 1 (schema); se ela passa, o `anon` (modo anonimizado: a Decisão volta aos ativos e preços reais; um
    código desconhecido é violação, como as do schema) e a camada 2 (regras de D) sobre a Decisão real."""
    try:
        decisao = ler_decisao(bruto)
        if anon is not None:
            decisao = anon.desfazer(decisao)
    except DecisaoInvalida as erro:
        return Validacao(None, erro.erros, ctx)
    return Validacao(decisao, regras(decisao, ctx), ctx)
