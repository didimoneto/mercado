"""Rodadas das Estratégias de referência (`mercado backtest referencia`) e a sanidade do motor (`mercado backtest
sanidade`), na base de `cfg_dados`.

Cada Rodada é gravada como qualquer outra (`rodada.rodar_estrategia_e_gravar`: artefatos em
`runs/backtest/<rodada>/`, `ordens.jsonl` com as Ordens decididas). A aleatória roda uma Rodada por semente
(`semente_inicial`, `semente_inicial + 1`, ...). A análise de sensibilidade roda as mesmas estratégias com os custos ×
(1 + `custos_sensibilidade`) (`execucao.multiplicador_custos` da configuração: outra configuração, outra Rodada).
A sanidade confere as tolerâncias (`backtest.sanidade`), grava o resultado e marca as Rodadas da mesma base e código.
"""

from __future__ import annotations

import time
from collections.abc import Callable
from dataclasses import dataclass
from decimal import Decimal
from pathlib import Path

from mercado.backtest import sanidade as sn
from mercado.backtest.config import CfgBacktest
from mercado.backtest.estrategias import SEMENTE_PADRAO, NomeEstrategia, criar_estrategia
from mercado.backtest.estrategias.config import MIN_SEMENTES_SANIDADE, CfgEstrategias, cfg_estrategias_padrao
from mercado.backtest.persistencia import RUNS_BACKTEST
from mercado.backtest.rodada import PedidoRodada, RodadaGravada, rodar_estrategia_e_gravar
from mercado.backtest.splits import NomeSplit, split_da_rodada
from mercado.config import Config, carregar_config
from mercado.pit.base_em import BaseEm
from mercado.regras.calendario import Calendario

_UM = Decimal(1)
Progresso = Callable[[str], None]


class SementesInvalidas(ValueError):
    """`sementes` fora da aleatória, ou menos de uma."""


@dataclass(frozen=True)
class RodadaReferencia:
    """Uma Rodada de Estratégia de referência gravada, com o tempo (painéis + simulação + gravação, em segundos).
    `multiplicador_custos` repete o da configuração gravada da Rodada só para a linha de progresso da sanidade
    distinguir as Rodadas da sensibilidade sem reabrir a configuração."""

    estrategia: NomeEstrategia
    split: NomeSplit
    semente: int | None
    multiplicador_custos: Decimal
    gravada: RodadaGravada
    segundos: float


def com_custos(cfg: CfgBacktest, multiplicador: Decimal) -> CfgBacktest:
    """A configuração com os custos × `multiplicador` (a versão ganha o sufixo `+custosx<multiplicador>`)."""
    if multiplicador == _UM:
        return cfg
    execucao = cfg.execucao.model_copy(update={"multiplicador_custos": multiplicador})
    return cfg.model_copy(update={"execucao": execucao, "versao": f"{cfg.versao}+custosx{multiplicador}"})


def rodar_referencia(
    nome: NomeEstrategia,
    split: str,
    *,
    cfg_estrategias: CfgEstrategias | None = None,
    sementes: int | None = None,
    semente_inicial: int = SEMENTE_PADRAO,
    multiplicador_custos: Decimal = _UM,
    incluir_teste: bool = False,
    runs: Path = RUNS_BACKTEST,
    cfg_dados: Config | None = None,
    calendario: Calendario | None = None,
    permitir_nao_apta: bool = False,
) -> list[RodadaReferencia]:
    """As Rodadas da estratégia `nome` no Split (uma; na aleatória, uma por semente: `sementes`, padrão o número da
    sanidade). `nome` já validado (`estrategias.nome_estrategia`, na borda: a CLI). Mesmas exceções de
    `rodada.rodar_e_gravar`, mais `SementesInvalidas` (antes de rodar qualquer coisa)."""
    cfg_estrategias = cfg_estrategias or cfg_estrategias_padrao()
    split_valido = split_da_rodada(split, incluir_teste=incluir_teste).nome
    if nome != "aleatoria" and sementes is not None:
        raise SementesInvalidas("--sementes só vale para a estratégia aleatória")
    if nome == "aleatoria":
        quantas = cfg_estrategias.sanidade.sementes if sementes is None else sementes
        if quantas < 1:
            raise SementesInvalidas(f"sementes precisa ser >= 1, veio {quantas}")
        lista: list[int | None] = list(range(semente_inicial, semente_inicial + quantas))
    else:
        lista = [None]
    cfg_dados = cfg_dados if cfg_dados is not None else carregar_config()
    rodadas = []
    for semente in lista:
        estrategia, cfg_motor = criar_estrategia(nome, cfg_estrategias, semente=semente)
        inicio = time.perf_counter()
        gravada = rodar_estrategia_e_gravar(
            estrategia,
            PedidoRodada(split_valido, incluir_teste=incluir_teste),
            com_custos(cfg_motor, multiplicador_custos),
            runs=runs,
            cfg_dados=cfg_dados,
            calendario=calendario,
            permitir_nao_apta=permitir_nao_apta,
        )
        rodadas.append(
            RodadaReferencia(nome, split_valido, semente, multiplicador_custos, gravada, time.perf_counter() - inicio)
        )
    return rodadas


@dataclass(frozen=True)
class _Contexto:
    """O que toda Rodada da sanidade compartilha (a configuração, onde gravar, a base e o aviso de progresso)."""

    cfg: CfgEstrategias
    runs: Path
    cfg_dados: Config
    calendario: Calendario | None
    permitir_nao_apta: bool
    avisar: Progresso


def _rodar(
    contexto: _Contexto,
    nome: NomeEstrategia,
    split: NomeSplit,
    *,
    sementes: int | None = None,
    multiplicador_custos: Decimal = _UM,
) -> list[RodadaReferencia]:
    """As Rodadas de `nome` no `split` da sanidade (`rodar_referencia`), avisando o progresso de cada uma."""
    feitas = rodar_referencia(
        nome,
        split,
        cfg_estrategias=contexto.cfg,
        sementes=sementes,
        multiplicador_custos=multiplicador_custos,
        runs=contexto.runs,
        cfg_dados=contexto.cfg_dados,
        calendario=contexto.calendario,
        permitir_nao_apta=contexto.permitir_nao_apta,
    )
    for r in feitas:
        contexto.avisar(_linha_de_progresso(r))
    return feitas


@dataclass(frozen=True)
class _Conjunto:
    """As Rodadas com custo da sanidade num Split, com um mesmo multiplicador de custos (a aleatória vazia quando não
    há sementes: a sensibilidade pode não rodá-la)."""

    bh: RodadaReferencia
    vc: RodadaReferencia
    aleatorias: list[RodadaReferencia]

    @property
    def todas(self) -> list[RodadaReferencia]:
        return [self.bh, self.vc, *self.aleatorias]


def _conjunto(contexto: _Contexto, split: NomeSplit, sementes: int, multiplicador_custos: Decimal) -> _Conjunto:
    return _Conjunto(
        bh=_rodar(contexto, "bh_bova11", split, multiplicador_custos=multiplicador_custos)[0],
        vc=_rodar(contexto, "venda_coberta", split, multiplicador_custos=multiplicador_custos)[0],
        aleatorias=(
            _rodar(contexto, "aleatoria", split, sementes=sementes, multiplicador_custos=multiplicador_custos)
            if sementes
            else []
        ),
    )


@dataclass(frozen=True)
class _RodadasDoSplit:
    """As Rodadas da sanidade num Split: o CDI e os dois conjuntos de mesmo formato, com os custos vigentes e com os
    custos × multiplicador (sensibilidade)."""

    cdi: RodadaReferencia
    vigentes: _Conjunto
    sensivel: _Conjunto

    @property
    def todas(self) -> list[RodadaReferencia]:
        return [self.cdi, *self.vigentes.todas, *self.sensivel.todas]


def _rodadas_do_split(contexto: _Contexto, split: NomeSplit) -> _RodadasDoSplit:
    sanidade = contexto.cfg.sanidade
    return _RodadasDoSplit(
        cdi=_rodar(contexto, "cdi", split)[0],
        vigentes=_conjunto(contexto, split, sanidade.sementes, _UM),
        sensivel=_conjunto(contexto, split, sanidade.sementes_sensibilidade, sanidade.multiplicador_sensibilidade),
    )


def rodar_sanidade(
    *,
    cfg_estrategias: CfgEstrategias | None = None,
    runs: Path = RUNS_BACKTEST,
    cfg_dados: Config | None = None,
    calendario: Calendario | None = None,
    permitir_nao_apta: bool = False,
    progresso: Progresso | None = None,
) -> sn.ResultadoSanidade:
    """Roda as Estratégias de referência em cada Split da sanidade, confere as tolerâncias, grava o resultado em
    `<runs>/sanidade/<chave>.json` (padrão `runs/backtest/sanidade/`) e marca as Rodadas da mesma base e código
    (ver `backtest.sanidade`)."""
    cfg = cfg_estrategias or cfg_estrategias_padrao()
    cfg_dados = cfg_dados if cfg_dados is not None else carregar_config()
    avisar = progresso or (lambda _texto: None)
    contexto = _Contexto(cfg, runs, cfg_dados, calendario, permitir_nao_apta, avisar)
    checagens: list[sn.Checagem] = []
    rodadas: list[RodadaReferencia] = []
    for split in cfg.sanidade.splits:
        do_split = _rodadas_do_split(contexto, split)
        rodadas.extend(do_split.todas)
        with BaseEm(split_da_rodada(split).fim, cfg=cfg_dados, permitir_nao_apta=permitir_nao_apta) as base:
            checagens.extend(_checagens_do_split(split, do_split, cfg, base))
    chave, base_apta = _chave_das_rodadas(rodadas)
    resultado = sn.ResultadoSanidade(
        chave=chave.texto or "sem-commit",
        carga_id=chave.carga_id,
        commit=chave.commit,
        diff_sha256=chave.diff_sha256,
        base_apta=base_apta,
        versao_estrategias=cfg.versao,
        checagens=tuple(checagens),
        rodadas=tuple(r.gravada.diretorio.name for r in rodadas),
    )
    sn.gravar_sanidade(runs, resultado)
    if chave.texto is not None:
        for diretorio in sn.marcar_rodadas(runs, resultado):
            avisar(f"suspeita atualizada: {diretorio.name}")
    return resultado


def _checagens_do_split(split: NomeSplit, r: _RodadasDoSplit, cfg: CfgEstrategias, base: BaseEm) -> list[sn.Checagem]:
    """As checagens da sanidade num Split, com as referências lidas direto da `base` (independentes do motor)."""
    tolerancias = cfg.sanidade
    vigentes, sensivel = r.vigentes, r.sensivel
    resultado_bh = vigentes.bh.gravada.resultado
    etf = sn.retorno_ajustado_da_base(base, cfg.bh_bova11.ativo, resultado_bh.inicio, resultado_bh.fim)
    cdi_base = sn.cdi_acumulado_da_base(base, [d.data for d in r.cdi.gravada.resultado.patrimonio])
    fechamentos = sn.fechamentos_da_base(base, cfg.venda_coberta.objeto, vigentes.vc.gravada.resultado.inicio)
    amostras = [sn.amostra_aleatoria(_semente(a), a.gravada.resultado, a.gravada.metricas) for a in vigentes.aleatorias]
    vencimentos, antecipados = sn.vencimentos_da_venda_coberta(vigentes.vc.gravada.resultado.fatos_opcoes, fechamentos)
    outras = {"venda_coberta": (_retorno(vigentes.vc), _retorno(sensivel.vc))}
    if sensivel.aleatorias:
        # As sementes da sensibilidade são um prefixo das vigentes (`CfgSanidade` garante que cabem): o zip pareia a
        # mesma semente com os custos vigentes e com os custos × multiplicador.
        pares = list(zip(vigentes.aleatorias, sensivel.aleatorias, strict=False))
        outras["aleatoria (média)"] = (
            sum(_retorno(a) for a, _ in pares) / len(pares),
            sum(_retorno(s) for _, s in pares) / len(pares),
        )
    return [
        sn.checar_bh(
            split,
            vigentes.bh.gravada.metricas.carteira.retorno_total,
            etf,
            sn.retornos_diarios(resultado_bh),
            tolerancias.bh_erro_anual_pp,
        ),
        sn.checar_cdi(split, r.cdi.gravada.metricas.carteira.retorno_total, cdi_base, tolerancias.cdi_erro),
        *sn.checar_aleatoria(split, amostras, tolerancias.aleatoria_desvios, MIN_SEMENTES_SANIDADE),
        sn.checar_venda_coberta(split, vencimentos, antecipados),
        sn.checar_desempenho(
            split, {x.gravada.diretorio.name: x.segundos for x in r.todas}, tolerancias.desempenho_max_segundos
        ),
        sn.checar_sensibilidade(
            split, tolerancias.multiplicador_sensibilidade, (_retorno(vigentes.bh), _retorno(sensivel.bh)), outras
        ),
    ]


def _linha_de_progresso(r: RodadaReferencia) -> str:
    semente = "" if r.semente is None else f" semente {r.semente}"
    custos = "" if r.multiplicador_custos == _UM else f" custos x{r.multiplicador_custos}"
    return (
        f"{r.split} {r.estrategia}{semente}{custos}: retorno {r.gravada.metricas.carteira.retorno_total:.4%} "
        f"({r.segundos:.1f} s) {r.gravada.diretorio.name}"
    )


def _semente(r: RodadaReferencia) -> int:
    if r.semente is None:  # a aleatória sempre roda com semente (`rodar_referencia`)
        raise RuntimeError(f"Rodada da aleatória sem semente: {r.gravada.diretorio.name}")
    return r.semente


def _retorno(r: RodadaReferencia) -> float:
    return r.gravada.metricas.carteira.retorno_total


def _chave_das_rodadas(rodadas: list[RodadaReferencia]) -> tuple[sn.ChaveSanidade, bool]:
    """A chave (base + código) das Rodadas da sanidade (todas iguais) e se a base estava apta em todas."""
    chaves = {r.gravada.chave for r in rodadas}
    if len(chaves) != 1:
        raise RuntimeError(f"Rodadas da sanidade com bases ou códigos diferentes: {sorted(map(str, chaves))}")
    return chaves.pop(), all(r.gravada.base_apta for r in rodadas)
