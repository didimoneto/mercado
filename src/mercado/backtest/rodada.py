"""Uma Rodada sobre um Split: abre a base em D = fim do Split (`BaseEm`, recusada se a base não está apta), monta o
`PainelPIT` dos pregões do Split com o calendário da B3 da base (`calendario_da_base`: os pregões gravados, inclusive
os depois do Split, que dizem se o último pregão do Split é o último do mês) e roda o motor com as Ordens.

O Teste só roda com `incluir_teste=True` (ADR 0002). `rodar_e_gravar` roda e grava os artefatos da Rodada
(`backtest.persistencia`: trades, métricas, visão do revisor, `config.json` com o `carga_id` da base e o commit) em
`runs/backtest/<rodada>/`, com o log do motor capturado sem data/hora.

`rodar_decisor_e_gravar(fabrica, ...)` é a Rodada com um decisor que decide pregão a pregão, no fechamento: a
`FabricaDecisor` recebe a `AberturaDaRodada` (o Split, o calendário, o motor já criado e `painel()` sobre a `BaseEm`
ainda aberta, que não fica exposta: ela fecha assim que a fábrica volta) e devolve o decisor, que roda depois de a base
fechar; as Ordens que ele decide viram o `ordens.jsonl` da Rodada (rodá-lo
de novo reproduz a Rodada). As duas fábricas do projeto: `fabrica_da_estrategia(e)` (uma Estratégia de referência,
`backtest.estrategias`, que lê um `PainelPIT` próprio aberto na mesma `BaseEm`; `rodar_estrategia_e_gravar` é o
atalho) e o analista das Rodadas de `mercado.rodada`, que precisa do motor para persistir a Conta a cada fechamento.
Os artefatos podem ir para um `destino` fora de `runs/backtest/` (o `backtest/` da Rodada do analista).

`metricas.json["suspeita"]` (`backtest.sanidade`): a Rodada sai marcada quando a base não está apta (só com
`permitir_nao_apta`, para exploração) ou quando a sanidade do mesmo `carga_id` e código (commit + mudanças locais)
reprovou. É o único campo dos artefatos que lê estado de fora das entradas da Rodada: a reprodução byte a byte vale
com o mesmo estado da sanidade (`runs/backtest/sanidade/`).
"""

from __future__ import annotations

import logging
from collections.abc import Callable, Iterable, Sequence
from dataclasses import dataclass, field
from datetime import date
from pathlib import Path

from mercado.backtest import sanidade
from mercado.backtest.config import CfgBacktest
from mercado.backtest.conta import Conta
from mercado.backtest.estrategias.base import Estrategia
from mercado.backtest.metricas import Metricas, calcular_metricas
from mercado.backtest.motor import Decisor, Motor
from mercado.backtest.ordens import Ordem
from mercado.backtest.painel import ATIVO_REFERENCIA, HISTORICO_DIAS, PainelPIT, SemPregoes, painel_da_base
from mercado.backtest.persistencia import (
    RUNS_BACKTEST,
    Procedencia,
    capturar_log_do_motor,
    gravar_rodada,
    procedencia_do_codigo,
)
from mercado.backtest.resultado import ResultadoRodada
from mercado.backtest.splits import NomeSplit, Split, split_da_rodada
from mercado.backtest.trades import Trade, trades_da_rodada
from mercado.config import Config, carregar_config
from mercado.pit.base_em import BaseEm
from mercado.regras.calendario import Calendario, calendario_da_base

log = logging.getLogger(__name__)


def _painel(
    base: BaseEm,
    split: Split,
    calendario: Calendario | None,
    *,
    historico_dias: int = HISTORICO_DIAS,
    opcoes_de: Iterable[str] | None = None,
) -> PainelPIT:
    return painel_da_base(
        base,
        split.inicio,
        fim=split.fim,
        extras=(ATIVO_REFERENCIA,),
        calendario=calendario,
        historico_dias=historico_dias,
        opcoes_de=opcoes_de,
    )


@dataclass(frozen=True)
class AberturaDaRodada:
    """O que a `FabricaDecisor` recebe enquanto a `BaseEm` (no fim do Split) está aberta: `painel()` abre outros painéis
    da mesma base; o decisor devolvido roda depois de ela fechar, com o `motor` já criado. A `BaseEm` fica privada
    (`_base`): ela fecha assim que a fábrica volta, então nenhum decisor pode guardá-la para ler depois."""

    _base: BaseEm = field(repr=False)
    split: Split
    calendario: Calendario | None
    """O calendário da B3 da base (None se a base não tem pregões)."""
    motor: Motor

    def painel(self, *, historico_dias: int = HISTORICO_DIAS, opcoes_de: Iterable[str] | None = None) -> PainelPIT:
        """Um `PainelPIT` próprio dos pregões do Split (o do motor não pode ser lido de fora: `acessos_painel`)."""
        return _painel(self._base, self.split, self.calendario, historico_dias=historico_dias, opcoes_de=opcoes_de)


FabricaDecisor = Callable[[AberturaDaRodada], Decisor]
"""Dá o decisor da Rodada (ver o módulo)."""


def fabrica_da_estrategia(estrategia: Estrategia) -> FabricaDecisor:
    """A fábrica do decisor de uma Estratégia de referência: ela decide com a visão em t de um painel próprio
    (`historico_dias` e `opcoes_de` dela)."""

    def fabrica(abertura: AberturaDaRodada) -> Decisor:
        visoes = abertura.painel(historico_dias=estrategia.historico_dias, opcoes_de=estrategia.opcoes_de)
        decide = estrategia.decidir
        return lambda t, conta: decide(visoes.em(t), conta)

    return fabrica


@dataclass(frozen=True)
class PedidoRodada:
    split: str
    incluir_teste: bool = False


@dataclass(frozen=True)
class RodadaGravada:
    diretorio: Path
    resultado: ResultadoRodada
    trades: tuple[Trade, ...]
    metricas: Metricas
    chave: sanidade.ChaveSanidade
    """Base + código da Rodada (o `carga_id` e o commit gravados no `config.json`), a chave da sanidade."""
    base_apta: bool
    """Se a base estava apta (False só com `permitir_nao_apta`)."""
    ordens: tuple[Ordem, ...]
    """As Ordens gravadas em `ordens.jsonl` (as recebidas e, depois delas, as que o decisor decidiu)."""


def executar_rodada(
    ordens: Iterable[Ordem],
    pedido: PedidoRodada,
    cfg: CfgBacktest,
    *,
    cfg_dados: Config | None = None,
    calendario: Calendario | None = None,
) -> ResultadoRodada:
    """Roda as Ordens no Split pedido (`SplitTravado`, `SplitDesconhecido`, `BaseNaoApta`; `SemPregoes` se a base
    não cobre o Split). `calendario` (padrão: `calendario_da_base` da base de `cfg_dados`) diz os últimos pregões
    dos meses."""
    return _simular(ordens, pedido, cfg, cfg_dados=cfg_dados, calendario=calendario).resultado


def rodar_e_gravar(
    ordens: Sequence[Ordem],
    pedido: PedidoRodada,
    cfg: CfgBacktest,
    *,
    runs: Path = RUNS_BACKTEST,
    cfg_dados: Config | None = None,
    calendario: Calendario | None = None,
    ordens_invalidas: int = 0,
    permitir_nao_apta: bool = False,
) -> RodadaGravada:
    """`executar_rodada` + trades, métricas e artefatos em `runs/backtest/<rodada>/` (mesmas exceções).
    `ordens_invalidas` são as linhas do arquivo de Ordens recusadas na leitura (fora do contrato), que o motor não
    chega a ver. `permitir_nao_apta` roda numa base não apta, só para exploração (a Rodada sai `suspeita`)."""
    return _rodar_e_gravar(
        tuple(ordens),
        None,
        pedido,
        cfg,
        runs=runs,
        cfg_dados=cfg_dados,
        calendario=calendario,
        ordens_invalidas=ordens_invalidas,
        permitir_nao_apta=permitir_nao_apta,
    )


def rodar_estrategia_e_gravar(
    estrategia: Estrategia,
    pedido: PedidoRodada,
    cfg: CfgBacktest,
    *,
    runs: Path = RUNS_BACKTEST,
    cfg_dados: Config | None = None,
    calendario: Calendario | None = None,
    permitir_nao_apta: bool = False,
) -> RodadaGravada:
    """Uma Rodada da Estratégia de referência `estrategia`: `rodar_decisor_e_gravar(fabrica_da_estrategia(...))`."""
    return rodar_decisor_e_gravar(
        fabrica_da_estrategia(estrategia),
        pedido,
        cfg,
        runs=runs,
        cfg_dados=cfg_dados,
        calendario=calendario,
        permitir_nao_apta=permitir_nao_apta,
    )


def rodar_decisor_e_gravar(
    fabrica: FabricaDecisor,
    pedido: PedidoRodada,
    cfg: CfgBacktest,
    *,
    runs: Path = RUNS_BACKTEST,
    destino: Path | None = None,
    cfg_dados: Config | None = None,
    calendario: Calendario | None = None,
    permitir_nao_apta: bool = False,
) -> RodadaGravada:
    """Uma Rodada com o decisor da `fabrica` (ver o módulo; chamado no fechamento de todo pregão, com a Conta de lá),
    gravada como `rodar_e_gravar` em `destino` (padrão `runs/<rodada>/`; `runs` também é onde a sanidade é
    procurada). Uma exceção da fábrica ou do decisor sobe sem gravar nada. Mesmas exceções de `rodar_e_gravar`."""
    return _rodar_e_gravar(
        (),
        fabrica,
        pedido,
        cfg,
        runs=runs,
        cfg_dados=cfg_dados,
        calendario=calendario,
        ordens_invalidas=0,
        permitir_nao_apta=permitir_nao_apta,
        destino=destino,
    )


def _rodar_e_gravar(
    ordens: tuple[Ordem, ...],
    fabrica: FabricaDecisor | None,
    pedido: PedidoRodada,
    cfg: CfgBacktest,
    *,
    runs: Path,
    cfg_dados: Config | None,
    calendario: Calendario | None,
    ordens_invalidas: int,
    permitir_nao_apta: bool,
    destino: Path | None = None,
) -> RodadaGravada:
    with capturar_log_do_motor() as log_motor:
        simulacao = _simular(
            ordens,
            pedido,
            cfg,
            cfg_dados=cfg_dados,
            calendario=calendario,
            fabrica=fabrica,
            permitir_nao_apta=permitir_nao_apta,
        )
        resultado = simulacao.resultado
        trades = tuple(trades_da_rodada(resultado))
        metricas = calcular_metricas(resultado, trades, split=simulacao.split, ordens_invalidas=ordens_invalidas)
        # O resumo do motor só vê as Ordens entregues a ele; esta linha fecha a conta com o `metricas.json`.
        log.info(
            "Ordens da Rodada: %d recebidas (%d entregues ao motor + %d recusadas na leitura), %d recusadas, "
            "%d não executadas",
            metricas.ordens.recebidas,
            resultado.ordens_recebidas,
            ordens_invalidas,
            metricas.ordens.recusadas,
            metricas.ordens.nao_executadas,
        )
    commit, codigo_diff = procedencia_do_codigo()
    procedencia = Procedencia(simulacao.split, pedido.incluir_teste, simulacao.carga_id, commit, codigo_diff)
    chave = sanidade.ChaveSanidade(simulacao.carga_id, commit, codigo_diff)
    suspeita = sanidade.suspeita_da_rodada(runs, chave, base_apta=simulacao.base_apta)
    if suspeita is not None:
        metricas = metricas.model_copy(update={"suspeita": suspeita})
    diretorio = gravar_rodada(
        runs,
        resultado,
        ordens=simulacao.ordens,
        trades=trades,
        metricas=metricas,
        procedencia=procedencia,
        log_motor=log_motor.getvalue(),
        destino=destino,
    )
    return RodadaGravada(diretorio, resultado, trades, metricas, chave, simulacao.base_apta, simulacao.ordens)


@dataclass(frozen=True)
class _Simulacao:
    """O que `_simular` devolve: o resultado do motor, o `carga_id` da base usada, o nome (validado) do Split, as
    Ordens da Rodada (as recebidas e, depois delas, as que a estratégia decidiu, em ordem de decisão) e se a base
    estava apta."""

    resultado: ResultadoRodada
    carga_id: str | None
    split: NomeSplit
    ordens: tuple[Ordem, ...]
    base_apta: bool


def _simular(
    ordens: Iterable[Ordem],
    pedido: PedidoRodada,
    cfg: CfgBacktest,
    *,
    cfg_dados: Config | None,
    calendario: Calendario | None,
    fabrica: FabricaDecisor | None = None,
    permitir_nao_apta: bool = False,
) -> _Simulacao:
    split = split_da_rodada(pedido.split, incluir_teste=pedido.incluir_teste)
    cfg_dados = cfg_dados if cfg_dados is not None else carregar_config()
    recebidas = tuple(ordens)
    with BaseEm(split.fim, cfg=cfg_dados, permitir_nao_apta=permitir_nao_apta) as base:
        carga_id = None if base.estado is None else base.estado.carga_id
        base_apta = base.motivo_nao_apta is None
        if calendario is None:
            calendario = calendario_da_base(cfg_dados.parquet_dir)
        try:
            motor = Motor.novo(_painel(base, split, calendario), cfg)
            decide = None if fabrica is None else fabrica(AberturaDaRodada(base, split, calendario, motor))
        except SemPregoes as erro:
            raise SemPregoes(f"a base não tem pregões no Split {split.nome} ({split.inicio} a {split.fim})") from erro
    decididas: list[Ordem] = []
    decisor = None if decide is None else _registrando(decide, decididas)
    resultado = motor.rodar(recebidas, decisor=decisor)
    return _Simulacao(resultado, carga_id, split.nome, (*recebidas, *decididas), base_apta)


def _registrando(decide: Decisor, decididas: list[Ordem]) -> Decisor:
    """`decide`, acrescentando a `decididas` as Ordens de cada pregão (em ordem de decisão)."""

    def decisor(t: date, conta: Conta) -> list[Ordem]:
        do_dia = list(decide(t, conta))
        decididas.extend(do_dia)
        return do_dia

    return decisor
