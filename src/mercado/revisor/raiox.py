"""Raio-X do Treino (PRD `revisor` RF-01/RF-02; techspec `revisor/raiox.py`): o diagnóstico quantitativo de uma Rodada
de Treino, pré-calculado em Python para o revisor interpretar sem ler tudo → `raiox.json` + `raiox.md`.

Entrada: a Rodada de Treino concluída, pela visão do revisor (`revisor.treino.ler_treino`: Rodada de outro Split é
`RodadaForaDoTreino`), e o regime/setor de cada Data de decisão (`revisor.regimes`, por `BaseEm(D)`).

Convenções (as mesmas do `metricas.json` do motor):

- as estatísticas de resultado usam só os trades **fechados** (os abertos no fim da Rodada são contados à parte);
- **acerto** = trade com resultado líquido (`pnl_liquido`, com custos e proventos) > 0; **retorno** = o do trade
  (`pnl_liquido / valor_entrada`); a média é simples, sobre os trades com retorno;
- **grupos**: por instrumento, convicção (a **calibração**: acerto e retorno médio por nível, e se crescem com ela),
  prazo planejado da Tese (`prazo_pregoes` da operação nova, nas faixas de `config/ciclo.yaml`), motivo de saída,
  setor do ativo (FCA vigente na Data de decisão), e por regime da Data de decisão de entrada (tendência e
  volatilidade do IBOV, ciclo da Selic);
- **MFE/MAE**: as médias da excursão favorável e adversa (`trades.parquet`), em todos os fechados, nos ganhos e nas
  perdas; "devolvido" = MFE − retorno nos ganhos (o que a saída deixou na mesa; negativo quando os proventos, que
  entram no retorno e não no MFE, superam o que foi devolvido);
- **alvo antes do stop**: entre os fechados pelo alvo ou pelo stop, a fração pelo alvo;
- **stop afrouxado**: uma revisão `ajustar` que moveu o stop para longe do alvo (para baixo numa Tese com alvo acima
  do stop, para cima na inversa) e manteve a posição. A comparação é na escala do stop da Ordem: um evento
  corporativo que o motor ajustou no meio (desdobramento) pode aparecer como afrouxamento;
- **Teses cuja invalidação ocorreu e a posição não foi fechada** (`teses_invalidadas`): o texto da invalidação é livre
  (o revisor o julga lendo a amostra); o raio-X marca o sinal mecânico — stop afrouxado **e** o preço rompeu o stop
  original com a posição aberta (`stop_rompido`). Numa ação, pela excursão adversa: `mae` ≤ stop original / preço de
  entrada − 1 (comprada; espelhado na vendida). O stop original vale até o afrouxamento, então o rompimento só pode
  ter vindo depois dele: a posição sobreviveu porque o stop foi afrouxado. Sem rompimento, a Tese vai para
  `stops_afrouxados_preventivamente`; numa estrutura de opções (stop na escala do objeto ou do prêmio, MAE no fluxo
  da estrutura) ou sem `mae`/preço de entrada, o rompimento não é medido (`stop_rompido` nulo) e ela também fica lá;
- **overtrading**: trades e resultado por mês da Data de decisão de entrada e pelo número de operações novas da
  Decisão; tempo médio em posição (pregões, contando a entrada e a saída), nos ganhos e nas perdas;
- **Estratégias de referência**: a Métrica-alvo da Rodada e a de cada Estratégia no mesmo Split e período
  (`referencias.json` da Rodada; a aleatória pela média das sementes), com indefinida = 0 como na seleção
  (`selecao.valor_comparavel`).

Parâmetros (faixas dos regimes e do prazo) da seção `raiox` do `CfgCiclo` passado (`config/ciclo.yaml` por padrão em
`gravar_raiox`); `RaioX.parametros` é a `versao` desse mesmo `CfgCiclo`.

Nada aqui depende do relógio: o mesmo Treino dá os mesmos bytes.
"""

from __future__ import annotations

from collections import defaultdict
from collections.abc import Callable, Iterable, Mapping, Sequence
from dataclasses import dataclass
from datetime import date
from decimal import Decimal
from pathlib import Path
from typing import Literal

from mercado.arquivos import gravacao_atomica, texto_json
from mercado.backtest.ordens import CONVICCOES, INSTRUMENTO_ACAO
from mercado.backtest.trades import Trade, trades_fechados
from mercado.config import Config
from mercado.revisor.config import CfgCiclo, cfg_ciclo_padrao
from mercado.revisor.modelos import ModeloRevisor
from mercado.revisor.regimes import ContextoD, Regime, contextos
from mercado.revisor.selecao import valor_comparavel
from mercado.revisor.treino import Revisao, TradeDoTreino, TreinoGravado, ler_treino
from mercado.rodada.referencias import Referencias
from mercado.snapshot import formato as f

ARQUIVO_RAIOX_JSON = "raiox.json"
ARQUIVO_RAIOX_MD = "raiox.md"
SEM_VALOR = "n/d"
ZERO = Decimal(0)


@dataclass(frozen=True)
class TradeAnotado:
    """Um trade ligado à Decisão de entrada (`TradeDoTreino`) com o setor do ativo e o regime em D."""

    ligado: TradeDoTreino
    setor: str | None
    regime: Regime | None

    @classmethod
    def de(cls, x: TradeDoTreino, contexto: ContextoD | None) -> TradeAnotado:
        """`x` com o setor do ativo e o regime do `contexto` da Data de decisão de entrada (None sem ele)."""
        if contexto is None:
            return cls(x, None, None)
        return cls(x, contexto.setores.get(x.trade.ativo), contexto.regime)

    @property
    def trade(self) -> Trade:
        return self.ligado.trade


# --- modelos do raiox.json ------------------------------------------------------------------------------------------


class Grupo(ModeloRevisor):
    """O resultado dos trades fechados de um grupo."""

    chave: str
    trades: int
    acertos: int
    taxa_acerto: float | None
    retorno_medio: float | None
    pnl_liquido: Decimal


class Calibracao(ModeloRevisor):
    por_nivel: list[Grupo]
    acerto_cresce: bool | None
    """Se a taxa de acerto cresce (ou fica igual) com a convicção, nos níveis com trade (None com menos de dois)."""
    retorno_cresce: bool | None


class Excursoes(ModeloRevisor):
    mfe_medio: float | None
    mae_medio: float | None
    mfe_medio_ganhos: float | None
    mae_medio_ganhos: float | None
    mfe_medio_perdas: float | None
    mae_medio_perdas: float | None
    devolvido_medio_ganhos: float | None
    """MFE − retorno nos ganhos."""


class AlvoAntesDoStop(ModeloRevisor):
    alvo: int
    stop: int
    taxa: float | None


class TempoEmPosicao(ModeloRevisor):
    medio: float | None
    medio_ganhos: float | None
    medio_perdas: float | None


class Overtrading(ModeloRevisor):
    por_mes: list[Grupo]
    """Pelo mês da Data de decisão de entrada (`aaaa-mm`)."""
    por_operacoes_na_decisao: list[Grupo]
    decisoes_com_entrada: int
    trades_por_decisao: float | None
    """Trades (abertos inclusive) por Decisão que abriu algum."""


class Afrouxamento(ModeloRevisor):
    d: date
    stop_antes: Decimal
    stop_novo: Decimal
    justificativa: str


class StopAfrouxado(ModeloRevisor):
    """Uma Tese com o stop afrouxado numa revisão (ver o módulo)."""

    id_tese: str
    ativo: str
    d: date | None
    invalidacao: str | None
    stop_original: Decimal
    afrouxamentos: list[Afrouxamento]
    stop_rompido: bool | None
    """Se o preço rompeu o stop original com a posição aberta (None: não medido, como numa estrutura)."""
    aberto: bool
    motivo_saida: str | None
    pnl_liquido: Decimal


class LinhaReferencia(ModeloRevisor):
    nome: str
    metrica_alvo: float | None


class ComparacaoReferencias(ModeloRevisor):
    metrica_alvo_rodada: float | None
    estrategias: list[LinhaReferencia]
    """Vazio: as referências não foram medidas nesta Rodada."""
    erros: dict[str, str]
    acima_de: list[str]
    """As Estratégias que a Rodada superou na Métrica-alvo (indefinida = 0, como na seleção)."""


class RegimeDaData(ModeloRevisor):
    d: date
    regime: Regime


class RaioX(ModeloRevisor):
    rodada: str
    versao: str
    split: str
    inicio: date
    fim: date
    carga_id: str | None
    parametros: str
    """A `versao` do `CfgCiclo` de onde saíram as faixas dos regimes e do prazo."""
    trades: int
    fechados: int
    abertos: int
    total: Grupo
    por_instrumento: list[Grupo]
    calibracao: Calibracao
    por_prazo: list[Grupo]
    por_motivo_saida: list[Grupo]
    por_setor: list[Grupo]
    por_tendencia_ibov: list[Grupo]
    por_volatilidade_ibov: list[Grupo]
    por_ciclo_selic: list[Grupo]
    excursoes: Excursoes
    alvo_antes_do_stop: AlvoAntesDoStop
    tempo_em_posicao: TempoEmPosicao
    overtrading: Overtrading
    teses_invalidadas: list[StopAfrouxado]
    """Stop afrouxado e o stop original rompido com a posição aberta: a invalidação ocorreu e a posição seguiu."""
    stops_afrouxados_preventivamente: list[StopAfrouxado]
    """Stop afrouxado sem o stop original rompido (ou sem como medir)."""
    referencias: ComparacaoReferencias
    regimes: list[RegimeDaData]


# --- estatísticas (puras) -------------------------------------------------------------------------------------------


def _media(valores: Iterable[float | int | None]) -> float | None:
    presentes = [float(v) for v in valores if v is not None]
    return None if not presentes else sum(presentes) / len(presentes)


def acertou(t: Trade) -> bool:
    return t.pnl_liquido > 0


def grupo(chave: str, trades: Sequence[Trade]) -> Grupo:
    """O resultado dos trades (fechados) de um grupo."""
    acertos = sum(1 for t in trades if acertou(t))
    return Grupo(
        chave=chave,
        trades=len(trades),
        acertos=acertos,
        taxa_acerto=None if not trades else acertos / len(trades),
        retorno_medio=_media(t.retorno for t in trades),
        pnl_liquido=sum((t.pnl_liquido for t in trades), ZERO),
    )


def agrupar(
    anotados: Sequence[TradeAnotado], chave: Callable[[TradeAnotado], str], ordem: Sequence[str] = ()
) -> list[Grupo]:
    """Os grupos dos trades fechados pela `chave`: primeiro na `ordem` dada (os que existem), depois os demais em
    ordem alfabética. Um grupo só de trades abertos não aparece."""
    todos: dict[str, list[Trade]] = defaultdict(list)
    for a in anotados:
        todos[chave(a)].append(a.trade)
    por = {c: fechados for c, lista in todos.items() if (fechados := trades_fechados(lista))}
    chaves = [c for c in ordem if c in por] + sorted(c for c in por if c not in ordem)
    return [grupo(c, por[c]) for c in chaves]


def _cresce(valores: Sequence[float | None]) -> bool | None:
    presentes = [v for v in valores if v is not None]
    if len(presentes) < 2:
        return None
    return all(b >= a for a, b in zip(presentes, presentes[1:], strict=False))


def calibracao(anotados: Sequence[TradeAnotado]) -> Calibracao:
    """Acerto e retorno médio por nível de convicção (`CONVICCOES`; "sem convicção" por último)."""
    niveis = agrupar(
        anotados,
        lambda a: "sem convicção" if a.trade.conviccao is None else str(a.trade.conviccao),
        ordem=[str(n) for n in sorted(CONVICCOES)],
    )
    numericos = [g for g in niveis if g.chave.isdigit()]
    return Calibracao(
        por_nivel=niveis,
        acerto_cresce=_cresce([g.taxa_acerto for g in numericos]),
        retorno_cresce=_cresce([g.retorno_medio for g in numericos]),
    )


def faixa_de_prazo(prazo: int | None, faixas: Sequence[int]) -> str:
    """O rótulo da faixa do prazo planejado (`≤ 5`, `6–20`, `> 60`; "sem prazo" sem operação nova)."""
    if prazo is None:
        return "sem prazo"
    anterior = 0
    for limite in faixas:
        if prazo <= limite:
            return f"≤ {limite}" if anterior == 0 else f"{anterior + 1}–{limite}"
        anterior = limite
    return f"> {faixas[-1]}"


def rotulos_de_prazo(faixas: Sequence[int]) -> list[str]:
    return [faixa_de_prazo(p, faixas) for p in [*faixas, faixas[-1] + 1]]


def excursoes(fechados: Sequence[Trade]) -> Excursoes:
    ganhos = [t for t in fechados if acertou(t)]
    perdas = [t for t in fechados if not acertou(t)]
    return Excursoes(
        mfe_medio=_media(t.mfe for t in fechados),
        mae_medio=_media(t.mae for t in fechados),
        mfe_medio_ganhos=_media(t.mfe for t in ganhos),
        mae_medio_ganhos=_media(t.mae for t in ganhos),
        mfe_medio_perdas=_media(t.mfe for t in perdas),
        mae_medio_perdas=_media(t.mae for t in perdas),
        devolvido_medio_ganhos=_media(t.mfe - t.retorno for t in ganhos if t.mfe is not None and t.retorno is not None),
    )


def alvo_antes_do_stop(fechados: Sequence[Trade]) -> AlvoAntesDoStop:
    alvo = sum(1 for t in fechados if t.alvo_antes_do_stop is True)
    stop = sum(1 for t in fechados if t.alvo_antes_do_stop is False)
    return AlvoAntesDoStop(alvo=alvo, stop=stop, taxa=None if alvo + stop == 0 else alvo / (alvo + stop))


def tempo_em_posicao(fechados: Sequence[Trade]) -> TempoEmPosicao:
    return TempoEmPosicao(
        medio=_media(t.pregoes for t in fechados),
        medio_ganhos=_media(t.pregoes for t in fechados if acertou(t)),
        medio_perdas=_media(t.pregoes for t in fechados if not acertou(t)),
    )


def overtrading(anotados: Sequence[TradeAnotado]) -> Overtrading:
    """Trades e resultado por mês e pelo tamanho da Decisão de entrada (ver o módulo)."""
    por_decisao: dict[date, int] = defaultdict(int)
    for a in anotados:
        if a.ligado.d is not None:
            por_decisao[a.ligado.d] += 1
    return Overtrading(
        por_mes=agrupar(anotados, lambda a: "sem Decisão" if a.ligado.d is None else a.ligado.d.strftime("%Y-%m")),
        por_operacoes_na_decisao=agrupar(
            anotados, lambda a: "n/d" if a.ligado.operacoes_na_decisao is None else str(a.ligado.operacoes_na_decisao)
        ),
        decisoes_com_entrada=len(por_decisao),
        trades_por_decisao=_media(por_decisao.values()),
    )


def sentido(trade: Trade) -> Literal[1, -1] | None:
    """O sentido da Tese pela Ordem de abertura: 1 com o alvo acima do stop, −1 na inversa; None sem stop e alvo
    distintos."""
    stop, alvo = trade.stop, trade.alvo
    if stop is None or alvo is None or alvo == stop:
        return None
    return 1 if alvo > stop else -1


@dataclass(frozen=True)
class Afrouxados:
    """Os afrouxamentos do stop de um trade e o stop original (o da Ordem de abertura)."""

    stop_original: Decimal
    afrouxamentos: list[Afrouxamento]


def afrouxamentos(trade: Trade, revisoes: Iterable[Revisao]) -> Afrouxados | None:
    """As revisões que afrouxaram o stop do trade (ver o módulo), na ordem; None se nenhuma afrouxou ou se a Ordem
    não tem stop e alvo distintos."""
    lado, stop = sentido(trade), trade.stop
    if lado is None or stop is None:
        return None
    vigente = stop
    saida: list[Afrouxamento] = []
    for r in revisoes:
        if r.revisao.acao != "ajustar" or r.revisao.novo_stop is None:
            continue
        novo = Decimal(str(r.revisao.novo_stop))
        if (novo - vigente) * lado < 0:
            saida.append(Afrouxamento(d=r.d, stop_antes=vigente, stop_novo=novo, justificativa=r.revisao.justificativa))
        vigente = novo
    return Afrouxados(stop, saida) if saida else None


def stop_rompido(trade: Trade, stop_original: Decimal) -> bool | None:
    """Se o preço rompeu o `stop_original` com a posição aberta, pela excursão adversa (ver o módulo); None numa
    estrutura de opções ou sem `mae`/preço de entrada."""
    lado = sentido(trade)
    if trade.instrumento != INSTRUMENTO_ACAO or trade.mae is None or not trade.preco_entrada or lado is None:
        return None
    limite = lado * float(stop_original / trade.preco_entrada - 1)
    return trade.mae <= limite


def stops_afrouxados(anotados: Sequence[TradeAnotado]) -> list[StopAfrouxado]:
    """As Teses com stop afrouxado (abertas ou fechadas), na ordem dos trades, com o rompimento do stop original."""
    saida: list[StopAfrouxado] = []
    for a in anotados:
        afrouxados = afrouxamentos(a.trade, a.ligado.revisoes)
        if afrouxados is None:
            continue
        saida.append(
            StopAfrouxado(
                id_tese=a.trade.id_tese,
                ativo=a.trade.ativo,
                d=a.ligado.d,
                invalidacao=a.ligado.invalidacao,
                stop_original=afrouxados.stop_original,
                afrouxamentos=afrouxados.afrouxamentos,
                stop_rompido=stop_rompido(a.trade, afrouxados.stop_original),
                aberto=a.trade.aberto,
                motivo_saida=a.trade.motivo_saida,
                pnl_liquido=a.trade.pnl_liquido,
            )
        )
    return saida


def comparar_referencias(metrica_alvo: float | None, referencias: Referencias | None) -> ComparacaoReferencias:
    if referencias is None:
        return ComparacaoReferencias(metrica_alvo_rodada=metrica_alvo, estrategias=[], erros={}, acima_de=[])
    valores = referencias.metrica_alvo_por_estrategia()
    linhas = [LinhaReferencia(nome=referencias.rotulo(nome), metrica_alvo=v) for nome, v in valores.items()]
    rodada = valor_comparavel(metrica_alvo)
    return ComparacaoReferencias(
        metrica_alvo_rodada=metrica_alvo,
        estrategias=linhas,
        erros=dict(referencias.erros),
        acima_de=[x.nome for x in linhas if rodada > valor_comparavel(x.metrica_alvo)],
    )


def chave_de_regime(campo: Callable[[Regime], str]) -> Callable[[TradeAnotado], str]:
    """A chave de `agrupar` por um campo do regime da Data de decisão de entrada ("sem regime" sem ele)."""
    return lambda a: "sem regime" if a.regime is None else campo(a.regime)


def calcular(treino: TreinoGravado, ctx: Mapping[date, ContextoD], ciclo: CfgCiclo) -> RaioX:
    """O raio-X do `treino` com o contexto (setor e regime) de cada Data de decisão de entrada, as faixas de
    `ciclo.raiox` e `parametros` = `ciclo.versao` (as duas do mesmo objeto)."""
    cfg = ciclo.raiox
    anotados = anotar(treino, ctx)
    trades = [a.trade for a in anotados]
    fechados = trades_fechados(trades)
    afrouxados = stops_afrouxados(anotados)
    config = treino.config
    return RaioX(
        rodada=config.id,
        versao=config.versao,
        split=config.split,
        inicio=config.inicio,
        fim=config.fim,
        carga_id=config.carga_id,
        parametros=ciclo.versao,
        trades=len(trades),
        fechados=len(fechados),
        abertos=len(trades) - len(fechados),
        total=grupo("total", fechados),
        por_instrumento=agrupar(anotados, lambda a: a.trade.instrumento),
        calibracao=calibracao(anotados),
        por_prazo=agrupar(
            anotados,
            lambda a: faixa_de_prazo(a.ligado.prazo, cfg.faixas_prazo_pregoes),
            rotulos_de_prazo(cfg.faixas_prazo_pregoes),
        ),
        por_motivo_saida=agrupar(anotados, lambda a: a.trade.motivo_saida or "sem motivo"),
        por_setor=agrupar(anotados, lambda a: a.setor or "sem setor"),
        por_tendencia_ibov=agrupar(
            anotados, chave_de_regime(lambda r: r.tendencia_ibov), ["alta", "baixa", "indefinida"]
        ),
        por_volatilidade_ibov=agrupar(
            anotados, chave_de_regime(lambda r: r.volatilidade_ibov), ["baixa", "media", "alta", "indefinida"]
        ),
        por_ciclo_selic=agrupar(
            anotados, chave_de_regime(lambda r: r.ciclo_selic), ["alta", "estavel", "queda", "indefinido"]
        ),
        excursoes=excursoes(fechados),
        alvo_antes_do_stop=alvo_antes_do_stop(fechados),
        tempo_em_posicao=tempo_em_posicao(fechados),
        overtrading=overtrading(anotados),
        teses_invalidadas=[x for x in afrouxados if x.stop_rompido is True],
        stops_afrouxados_preventivamente=[x for x in afrouxados if x.stop_rompido is not True],
        referencias=comparar_referencias(treino.metricas.metrica_alvo.valor, treino.referencias),
        regimes=[RegimeDaData(d=d, regime=c.regime) for d, c in sorted(ctx.items())],
    )


# --- montagem a partir da Rodada ------------------------------------------------------------------------------------


def datas_e_ativos(treino: TreinoGravado) -> dict[date, set[str]]:
    """Os ativos dos trades por Data de decisão de entrada (o que o contexto precisa ler)."""
    por: dict[date, set[str]] = defaultdict(set)
    for x in treino.trades:
        if x.d is not None:
            por[x.d].add(x.trade.ativo)
    return dict(por)


def anotar(treino: TreinoGravado, ctx: Mapping[date, ContextoD]) -> list[TradeAnotado]:
    """Os trades do `treino` com o setor e o regime da Data de decisão de entrada (na ordem dos trades)."""
    return [TradeAnotado.de(x, None if x.d is None else ctx.get(x.d)) for x in treino.trades]


def raiox_da_rodada(diretorio: Path, *, cfg_dados: Config, ciclo: CfgCiclo) -> RaioX:
    """O raio-X da Rodada de Treino em `diretorio` (`RodadaForaDoTreino` para outro Split), com a seção `raiox` de
    `ciclo` (e `parametros` = `ciclo.versao`)."""
    treino = ler_treino(diretorio)
    return calcular(treino, contextos(datas_e_ativos(treino), cfg_dados=cfg_dados, cfg=ciclo.raiox), ciclo)


def gravar_raiox(diretorio: Path, destino: Path, *, cfg_dados: Config, ciclo: CfgCiclo | None = None) -> RaioX:
    """Calcula o raio-X da Rodada em `diretorio` (com `config/ciclo.yaml` sem `ciclo`) e grava `destino/raiox.json`
    e `destino/raiox.md` numa troca atômica do diretório `destino` (os dois juntos ou nenhum)."""
    raio = raiox_da_rodada(diretorio, cfg_dados=cfg_dados, ciclo=ciclo if ciclo is not None else cfg_ciclo_padrao())
    with gravacao_atomica(destino) as temporario:
        (temporario / ARQUIVO_RAIOX_JSON).write_text(texto_json(raio.model_dump(mode="json")), encoding="utf-8")
        (temporario / ARQUIVO_RAIOX_MD).write_text(raiox_md(raio), encoding="utf-8")
    return raio


# --- raiox.md -------------------------------------------------------------------------------------------------------


def _tabela_grupos(titulo: str, grupos: Sequence[Grupo]) -> list[str]:
    if not grupos:
        return [f"## {titulo}", "", "Nenhum trade fechado.", ""]
    linhas = [
        [f.texto(g.chave), str(g.trades), str(g.acertos), f.pct(g.taxa_acerto), f.pct_sinal(g.retorno_medio, 2),
         f.reais(g.pnl_liquido)]
        for g in grupos
    ]  # fmt: skip
    cabecalho = ["Grupo", "Trades", "Acertos", "Acerto", "Retorno médio", "Resultado líquido (R$)"]
    return [f"## {titulo}", "", f.tabela(cabecalho, linhas), ""]


def _tabela_afrouxados(lista: Sequence[StopAfrouxado], vazio: str) -> list[str]:
    if not lista:
        return [vazio, ""]
    tabela = [
        [f.texto(x.id_tese), f.data(x.d), f.num(x.stop_original), f.texto(", ".join(
            f"{f.data(a.d)}: {f.num(a.stop_antes)} → {f.num(a.stop_novo)}" for a in x.afrouxamentos)),
         _sim_nao(x.stop_rompido), "aberta" if x.aberto else f.texto(x.motivo_saida), f.reais(x.pnl_liquido),
         f.texto(x.invalidacao, 120)]
        for x in lista
    ]  # fmt: skip
    cab = ["Tese", "Decisão", "Stop original", "Afrouxamentos", "Rompeu o original", "Saída", "Resultado (R$)",
           "Invalidação declarada"]  # fmt: skip
    return [f.tabela(cab, tabela), ""]


def _sim_nao(valor: bool | None) -> str:
    return SEM_VALOR if valor is None else ("sim" if valor else "não")


def raiox_md(r: RaioX) -> str:
    """O `raiox.md` legível (o mesmo conteúdo do `raiox.json`)."""
    ex, aas, tp, ov, ref = r.excursoes, r.alvo_antes_do_stop, r.tempo_em_posicao, r.overtrading, r.referencias
    linhas = [
        f"# Raio-X do Treino — Rodada {r.rodada}",
        "",
        "Simulação para estudo: nada aqui é recomendação de investimento.",
        "",
        f"Versão {r.versao}, Split {r.split} ({f.data(r.inicio)} a {f.data(r.fim)}), base {r.carga_id or SEM_VALOR}, "
        f"parâmetros do raio-X {r.parametros}.",
        "",
        f"Trades: {r.trades} ({r.fechados} fechados, {r.abertos} aberto(s) no fim; as estatísticas usam só os "
        f"fechados). Acerto = resultado líquido > 0.",
        "",
        *_tabela_grupos("Resultado total", [r.total]),
        "## Comparação com as Estratégias de referência (mesmo Split e período)",
        "",
    ]
    if ref.estrategias:
        tabela = [["**Rodada**", f.num(ref.metrica_alvo_rodada, 2)]]
        tabela += [[f.texto(x.nome), f.num(x.metrica_alvo, 2)] for x in ref.estrategias]
        linhas += [f.tabela(["Quem", "Sharpe sobre o CDI"], tabela), ""]
        superadas = ", ".join(ref.acima_de) if ref.acima_de else "nenhuma"
        linhas += [f"A Rodada supera: {superadas}.", ""]
    else:
        linhas += [f"Referências não medidas nesta Rodada (Sharpe sobre o CDI da Rodada: "
                   f"{f.num(ref.metrica_alvo_rodada, 2)}).", ""]  # fmt: skip
    linhas += [f"- {nome}: não entrou na comparação ({f.texto(erro)})" for nome, erro in ref.erros.items()]
    if ref.erros:
        linhas.append("")
    linhas += _tabela_grupos("Por instrumento", r.por_instrumento)
    linhas += _tabela_grupos("Calibração da convicção", r.calibracao.por_nivel)
    linhas += [
        f"Acerto cresce com a convicção: {_sim_nao(r.calibracao.acerto_cresce)}; retorno médio cresce: "
        f"{_sim_nao(r.calibracao.retorno_cresce)}.",
        "",
    ]
    linhas += _tabela_grupos("Por prazo planejado (pregões)", r.por_prazo)
    linhas += _tabela_grupos("Por motivo de saída", r.por_motivo_saida)
    linhas += _tabela_grupos("Por setor (FCA na Data de decisão)", r.por_setor)
    linhas += _tabela_grupos("Por tendência do IBOV na Data de decisão", r.por_tendencia_ibov)
    linhas += _tabela_grupos("Por volatilidade do IBOV na Data de decisão", r.por_volatilidade_ibov)
    linhas += _tabela_grupos("Por ciclo da Selic na Data de decisão", r.por_ciclo_selic)
    linhas += [
        "## Excursões (MFE/MAE, sobre o valor de entrada)",
        "",
        f.tabela(
            ["Trades", "MFE médio", "MAE médio"],
            [
                ["todos os fechados", f.pct_sinal(ex.mfe_medio, 2), f.pct_sinal(ex.mae_medio, 2)],
                ["ganhos", f.pct_sinal(ex.mfe_medio_ganhos, 2), f.pct_sinal(ex.mae_medio_ganhos, 2)],
                ["perdas", f.pct_sinal(ex.mfe_medio_perdas, 2), f.pct_sinal(ex.mae_medio_perdas, 2)],
            ],
        ),
        "",
        f"Devolvido nos ganhos (MFE − retorno, média; negativo quando os proventos do retorno superam o devolvido): "
        f"{f.pct(ex.devolvido_medio_ganhos, 2)}.",
        "",
        "## Alvo antes do stop",
        "",
        f"Saídas pelo alvo: {aas.alvo}; pelo stop: {aas.stop}; taxa de alvo antes do stop: {f.pct(aas.taxa)}.",
        "",
        "## Teses cuja invalidação ocorreu e a posição não foi fechada",
        "",
        "Stop afrouxado numa revisão e o preço rompeu o stop original com a posição aberta (ação: excursão adversa "
        "além do stop original).",
        "",
        *_tabela_afrouxados(r.teses_invalidadas, "Nenhuma Tese rompeu o stop original depois de afrouxá-lo."),
        "## Stop afrouxado preventivamente",
        "",
        "Stop afrouxado sem o preço romper o stop original (ou sem como medir: estrutura de opções, sem excursão).",
        "",
        *_tabela_afrouxados(r.stops_afrouxados_preventivamente, "Nenhuma."),
        "O texto da invalidação é livre: confira na amostra se ela ocorreu antes da saída.",
        "",
        "## Overtrading e tempo em posição",
        "",
        f"Decisões que abriram trades: {ov.decisoes_com_entrada}; trades (abertos inclusive) por Decisão que abriu: "
        f"{f.num(ov.trades_por_decisao, 2)}. Tempo médio em posição (pregões): {f.num(tp.medio, 1)} "
        f"(ganhos {f.num(tp.medio_ganhos, 1)}, perdas {f.num(tp.medio_perdas, 1)}).",
        "",
    ]
    linhas += _tabela_grupos("Por mês da Data de decisão", ov.por_mes)
    linhas += _tabela_grupos("Por número de operações novas na Decisão", ov.por_operacoes_na_decisao)
    linhas += ["## Regime em cada Data de decisão com entrada", ""]
    if r.regimes:
        tabela_reg = [
            [f.data(x.d), x.regime.tendencia_ibov, x.regime.volatilidade_ibov, f.pct(x.regime.volatilidade),
             x.regime.ciclo_selic, f.num(x.regime.selic_meta)]
            for x in r.regimes
        ]  # fmt: skip
        cab_reg = ["Data", "Tendência IBOV", "Volatilidade IBOV", "Vol. a.a.", "Ciclo Selic", "Selic meta"]
        linhas += [f.tabela(cab_reg, tabela_reg), ""]
    else:
        linhas += ["Nenhuma.", ""]
    return f.documento(linhas)
