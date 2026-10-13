"""Estratégias de referência no Split de uma Rodada do analista (techspec "Monitoramento e Observabilidade": o
relatório compara a Rodada com elas no mesmo Split e período).

`medir_referencias(config, ...)` roda, com `backtest.referencia.rodar_referencia`, o CDI, o buy & hold de BOVA11, o
momentum, a venda coberta e a aleatória com `sementes_aleatoria()` sementes (as `sanidade.sementes_sensibilidade` de
`config/estrategias.yaml`), cada uma com as Regras de risco que declara (`config/estrategias.yaml`); as Rodadas ficam
em `runs/backtest/` como qualquer outra (nome pelo hash das entradas: rodar de novo regrava as mesmas). O resumo vai
para `referencias.json` na pasta da Rodada (`Referencias`), reaproveitado por `referencias_da_rodada` enquanto o
Split, o período, a base e as sementes forem os mesmos (o do par completo serve também: mesmas Datas e base). Uma
estratégia que falha na base (ou roda em outro período ou base) fica em
`Referencias.erros`, sem derrubar o relatório; um erro de código (fora de `ERROS_REFERENCIA`) sobe.

`Referencias.por_estrategia()` e `Referencias.metrica_alvo_por_estrategia()` (a aleatória pela média das sementes) são
a leitura única do resumo, usada pelo relatório e pela CLI.
"""

from __future__ import annotations

import contextlib
import logging
from collections.abc import Sequence
from datetime import date
from pathlib import Path

import duckdb
from pydantic import ValidationError

from mercado.arquivos import gravar_atomico
from mercado.backtest.estrategias import NOMES_ESTRATEGIAS
from mercado.backtest.estrategias.config import cfg_estrategias_padrao
from mercado.backtest.painel import PregaoAusente, SemPregoes
from mercado.backtest.referencia import rodar_referencia
from mercado.config import Config
from mercado.pit.base_em import BaseNaoApta
from mercado.rodada.modelos import ConfigRodada, ModeloRodada, RodadaInexistente, diretorio_da_rodada

logger = logging.getLogger(__name__)

ARQUIVO_REFERENCIAS = "referencias.json"
ERROS_REFERENCIA: tuple[type[Exception], ...] = (SemPregoes, PregaoAusente, BaseNaoApta, duckdb.Error, OSError)
"""O que uma Estratégia de referência pode levantar na base (Split sem pregões, pregão ausente no painel, base não
apta, erro do DuckDB, arquivo ausente; `SplitTravado` é `OSError`): vira uma linha de erro na comparação, sem derrubar
o relatório. Qualquer outra exceção é erro de código e sobe."""


def sementes_aleatoria() -> int:
    """Sementes da Estratégia aleatória na comparação (a média delas entra no relatório): as
    `sanidade.sementes_sensibilidade` de `config/estrategias.yaml`, um prefixo das sementes da sanidade."""
    return cfg_estrategias_padrao().sanidade.sementes_sensibilidade


def media(valores: Sequence[float | None]) -> float | None:
    """A média dos valores presentes (None se nenhum)."""
    presentes = [v for v in valores if v is not None]
    return None if not presentes else sum(presentes) / len(presentes)


class LadoReferencia(ModeloRodada):
    """Uma Rodada de Estratégia de referência no Split da Rodada."""

    estrategia: str
    semente: int | None
    rodada: str
    """O nome da Rodada em `runs/backtest/`."""
    metrica_alvo: float | None
    violacao_drawdown: bool
    drawdown_maximo: float
    retorno_total: float
    hit_rate: float | None
    trades_fechados: int


def semeada(lados: Sequence[LadoReferencia]) -> bool:
    """Se as Rodadas de uma estratégia são por semente (a aleatória: a comparação usa a média delas)."""
    return any(x.semente is not None for x in lados)


class Referencias(ModeloRodada):
    """O `referencias.json` da Rodada: as Estratégias de referência no mesmo Split e período, na mesma base."""

    split: str
    inicio: date
    fim: date
    carga_id: str | None
    incluir_teste: bool
    sementes_aleatoria: int
    rodadas: list[LadoReferencia]
    erros: dict[str, str] = {}
    """Estratégia → por que não rodou (ou rodou em outro período ou base)."""

    def por_estrategia(self) -> dict[str, list[LadoReferencia]]:
        """As Rodadas de cada estratégia que rodou (na ordem de `NOMES_ESTRATEGIAS`; a aleatória com uma por
        semente)."""
        grupos = {nome: [x for x in self.rodadas if x.estrategia == nome] for nome in NOMES_ESTRATEGIAS}
        return {nome: lados for nome, lados in grupos.items() if lados}

    def rotulo(self, nome: str) -> str:
        """O nome da estratégia `nome` na comparação, o mesmo no CLI e no relatório: a semeada (a aleatória: Rodadas
        com `semente`) diz de quantas sementes é a média, mesmo de uma só."""
        lados = self.por_estrategia()[nome]
        return f"{nome} (média de {len(lados)} sementes)" if semeada(lados) else nome

    def metrica_alvo_por_estrategia(self) -> dict[str, float | None]:
        """A Métrica-alvo de cada estratégia que rodou (a aleatória pela média das sementes; None sem valor)."""
        return {nome: media([x.metrica_alvo for x in lados]) for nome, lados in self.por_estrategia().items()}

    def serve_para(self, config: ConfigRodada, sementes: int) -> bool:
        return (self.split, self.inicio, self.fim, self.carga_id, self.incluir_teste, self.sementes_aleatoria) == (
            config.split,
            config.inicio,
            config.fim,
            config.carga_id,
            config.incluir_teste,
            sementes,
        )


def medir_referencias(
    config: ConfigRodada, *, runs_backtest: Path, cfg_dados: Config, sementes: int | None = None
) -> Referencias:
    """Roda as Estratégias de referência no Split de `config` (gravadas em `runs_backtest`) e resume cada Rodada. Uma
    estratégia que falha na base (`ERROS_REFERENCIA`), ou que roda em outro período ou outra base, fica em `erros`.
    `sementes` da aleatória: padrão `sementes_aleatoria()`."""
    sementes = sementes_aleatoria() if sementes is None else sementes
    lados: list[LadoReferencia] = []
    erros: dict[str, str] = {}
    for nome in NOMES_ESTRATEGIAS:
        try:
            feitas = rodar_referencia(
                nome,
                config.split,
                sementes=sementes if nome == "aleatoria" else None,
                incluir_teste=config.incluir_teste,
                runs=runs_backtest,
                cfg_dados=cfg_dados,
            )
        except ERROS_REFERENCIA as erro:
            erros[nome] = f"{type(erro).__name__}: {erro}"
            logger.warning("Estratégia de referência %s não rodou: %s", nome, erro)
            continue
        for r in feitas:
            g = r.gravada
            if (g.resultado.inicio, g.resultado.fim, g.chave.carga_id) != (config.inicio, config.fim, config.carga_id):
                erros[nome] = (
                    f"rodou em {g.resultado.inicio}..{g.resultado.fim} (base {g.chave.carga_id}), não no período e na "
                    f"base da Rodada ({config.inicio}..{config.fim}, base {config.carga_id})"
                )
                break
            m = g.metricas
            lados.append(
                LadoReferencia(
                    estrategia=nome,
                    semente=r.semente,
                    rodada=g.diretorio.name,
                    metrica_alvo=m.metrica_alvo.valor,
                    violacao_drawdown=m.metrica_alvo.violacao_drawdown,
                    drawdown_maximo=m.metrica_alvo.drawdown_maximo,
                    retorno_total=m.carteira.retorno_total,
                    hit_rate=m.trades.hit_rate,
                    trades_fechados=m.trades.fechados,
                )
            )
        if nome in erros:
            lados = [x for x in lados if x.estrategia != nome]
    return Referencias(
        split=config.split,
        inicio=config.inicio,
        fim=config.fim,
        carga_id=config.carga_id,
        incluir_teste=config.incluir_teste,
        sementes_aleatoria=sementes,
        rodadas=lados,
        erros=erros,
    )


def ler_referencias(pasta: Path) -> Referencias | None:
    """O `referencias.json` de `pasta` (None se não há ou se está fora do formato: é refeito)."""
    arquivo = pasta / ARQUIVO_REFERENCIAS
    if not arquivo.is_file():
        return None
    try:
        return Referencias.model_validate_json(arquivo.read_text(encoding="utf-8"))
    except ValidationError:
        logger.warning("%s fora do formato: as referências serão refeitas", arquivo)
        return None


def referencias_da_rodada(
    pasta: Path,
    config: ConfigRodada,
    *,
    runs: Path,
    runs_backtest: Path,
    cfg_dados: Config,
    sementes: int | None = None,
    refazer: bool = False,
) -> Referencias:
    """As referências da Rodada: as gravadas nela, as do par (mesmo Split, período e base) ou, sem nenhuma que sirva
    (ou com `refazer`), medidas agora; grava o `referencias.json` em `pasta` quando mudam. `sementes` da aleatória:
    padrão `sementes_aleatoria()`."""
    sementes = sementes_aleatoria() if sementes is None else sementes
    proprias = None if refazer else ler_referencias(pasta)
    candidatas: list[Referencias | None] = [proprias]
    if not refazer and config.par is not None:
        with contextlib.suppress(RodadaInexistente):
            candidatas.append(ler_referencias(diretorio_da_rodada(runs, config.par)))
    for gravadas in candidatas:
        if gravadas is not None and gravadas.serve_para(config, sementes):
            if gravadas != proprias:
                gravar_atomico(pasta / ARQUIVO_REFERENCIAS, gravadas.model_dump_json(indent=2) + "\n")
            return gravadas
    medidas = medir_referencias(config, runs_backtest=runs_backtest, cfg_dados=cfg_dados, sementes=sementes)
    gravar_atomico(pasta / ARQUIVO_REFERENCIAS, medidas.model_dump_json(indent=2) + "\n")
    return medidas
