"""Reuso das Decisões gravadas (techspec "Integridade da Avaliação", reprodutibilidade; `mercado rodada rodar
--reusar-decisoes <id>`): refaz o backtest de uma Rodada concluída a partir das Decisões gravadas, **sem chamar o
LLM**, e confere se o resultado é o original byte a byte. Serve para mostrar que o backtest sai das Decisões gravadas
(o LLM não é determinístico) e para depurar o motor.

`reusar_decisoes(rodada_id, amb)` roda o Split da Rodada no motor (`backtest.rodada.rodar_decisor_e_gravar`, o mesmo
caminho da Rodada) com um decisor que, em cada Data de decisão, devolve as Ordens do `decisoes/<D>/ordens.jsonl`
gravado e nada nas "sem novas posições"; nos outros pregões, nada. As Ordens de cada Data saem pela mesma regra da
Rodada (`rodada.registro.ordens_da_decisao`), e os pregões e o `carga_id` da base, pela mesma consulta
(`orquestrador.pregoes_do_split`). Os artefatos vão para `runs/<id>/reuso/` (ou `destino`), com a visão do revisor das
Decisões (`rodada.decisoes.exportar_ao_revisor`), e são comparados arquivo a arquivo (sha256) com os do `backtest/` da
Rodada: `DesfechoReuso.identico`. O `config.json` leva o código da execução, então um commit novo desde a Rodada
aparece como diferença nele (e só nele, se o motor não mudou o resultado); o `metricas.json` também pode diferir só
pela `suspeita`, se a sanidade do motor (`runs/backtest/sanidade/`) mudou desde a Rodada.

Conferências antes de rodar (recusas, nada é gravado): a Rodada existe e está `concluida` (todas as Datas com Decisão
concluída); a Versão está congelada e intacta (as Regras de risco são as dela); a base tem o mesmo `carga_id` e os
mesmos pregões e Datas do `rodada.yaml` (`orquestrador.divergencia_da_base`, a mesma conferência da retomada). O Vault
não é conferido: nenhum Snapshot nem cópia do Vault é gerado. A Rodada fica travada (`runs/.<id>.lock`) durante o reuso:
nada muda nas Decisões enquanto o motor as lê.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date
from pathlib import Path

from mercado.analista.chamar import ler_registro
from mercado.analista.versao import carregar_versao, conferir_congelada
from mercado.backtest.motor import Decisor
from mercado.backtest.ordens import Ordem
from mercado.backtest.persistencia import hashes_dos_artefatos
from mercado.backtest.rodada import AberturaDaRodada, RodadaGravada, rodar_decisor_e_gravar
from mercado.backtest.rodada import PedidoRodada as PedidoBacktest
from mercado.backtest.splits import split_da_rodada
from mercado.config import Config
from mercado.rodada.datas import datas_de_decisao, hash_das_datas
from mercado.rodada.decisoes import exportar_ao_revisor
from mercado.rodada.modelos import (
    PASTA_BACKTEST,
    PASTA_DECISOES,
    RodadaDivergente,
    RodadaRecusada,
    diretorio_da_rodada,
    ler_config,
    ler_estado,
    trava_da_rodada,
)
from mercado.rodada.orquestrador import divergencia_da_base, pregoes_do_split
from mercado.rodada.registro import ordens_da_decisao

PASTA_REUSO = "reuso"
ARQUIVO_CONFIG_BACKTEST = "config.json"
"""O artefato do motor que leva o código da execução (`DesfechoReuso.so_procedencia`)."""


@dataclass(frozen=True)
class DesfechoReuso:
    rodada: str
    original: Path
    """O `backtest/` da Rodada."""
    destino: Path
    gravada: RodadaGravada
    diferentes: tuple[str, ...]
    """Artefatos (caminho relativo) com conteúdo diferente do original."""
    so_no_original: tuple[str, ...]
    so_no_reuso: tuple[str, ...]

    @property
    def identico(self) -> bool:
        return not (self.diferentes or self.so_no_original or self.so_no_reuso)

    @property
    def so_procedencia(self) -> bool:
        """Só a procedência do código mudou: o único artefato diferente é o `config.json` (que leva o código da
        execução), com os mesmos arquivos dos dois lados; trades e métricas são os do original."""
        return self.diferentes == (ARQUIVO_CONFIG_BACKTEST,) and not (self.so_no_original or self.so_no_reuso)


def _ordens_das_decisoes(pasta: Path, datas: tuple[date, ...]) -> dict[date, list[Ordem]]:
    """As Ordens gravadas de cada Data de decisão (`RodadaRecusada` se alguma Data não tem Decisão concluída;
    `RodadaDivergente` pela regra da Rodada, `registro.ordens_da_decisao`)."""
    ordens: dict[date, list[Ordem]] = {}
    for d in datas:
        registro = pasta / PASTA_DECISOES / d.isoformat()
        lido = ler_registro(registro)
        if lido is None or not lido.concluida:
            situacao = "sem registro completo" if lido is None else lido.resumo.status
            raise RodadaRecusada(f"a Decisão de {d} não está concluída ({situacao}): não há o que reusar")
        ordens[d] = ordens_da_decisao(registro, lido.resumo.status)
    return ordens


def reusar_decisoes(
    rodada_id: str,
    *,
    runs: Path,
    versoes: Path,
    runs_backtest: Path,
    cfg_dados: Config,
    destino: Path | None = None,
) -> DesfechoReuso:
    """Refaz o backtest da Rodada `rodada_id` com as Decisões gravadas (ver o módulo). Recusas: `RodadaInexistente`,
    `RodadaEmUso`, `RodadaRecusada` (não concluída, base mudou), `VersaoInvalida`/`VersaoAlterada`;
    `RodadaDivergente` se as Ordens gravadas não são legíveis."""
    pasta = diretorio_da_rodada(runs, rodada_id)
    config = ler_config(pasta)
    with trava_da_rodada(pasta):
        estado = ler_estado(pasta)
        if estado.status != "concluida":
            raise RodadaRecusada(
                f"a Rodada {rodada_id} está {estado.status}: só uma Rodada concluída tem todas as Decisões para reusar"
            )
        versao = carregar_versao(config.versao, versoes)
        conferir_congelada(versao)
        split = split_da_rodada(config.split, incluir_teste=config.incluir_teste)
        carga_id, pregoes, _ = pregoes_do_split(split, cfg_dados)  # a mesma consulta da Rodada
        datas = datas_de_decisao(pregoes, config.tipo)
        motivo = divergencia_da_base(config, carga_id, pregoes, datas)
        if motivo is not None:
            raise RodadaRecusada(f"a base mudou desde a Rodada {rodada_id} ({motivo}): o backtest não seria o mesmo")
        ordens = _ordens_das_decisoes(pasta, datas)
        pregoes_gravados = config.pregoes_sha256

        def fabrica(abertura: AberturaDaRodada) -> Decisor:
            if hash_das_datas(abertura.motor.painel.pregoes) != pregoes_gravados:
                raise RodadaDivergente("o painel do motor não tem os pregões do Split gravados na Rodada")
            return lambda t, _conta: list(ordens.get(t, ()))

        saida = destino if destino is not None else pasta / PASTA_REUSO
        gravada = rodar_decisor_e_gravar(
            fabrica,
            PedidoBacktest(config.split, incluir_teste=config.incluir_teste),
            versao.cfg(),
            runs=runs_backtest,
            destino=saida,
            cfg_dados=cfg_dados,
        )
        exportar_ao_revisor(pasta, config, saida)
    original = pasta / (estado.backtest or PASTA_BACKTEST)
    antes, depois = hashes_dos_artefatos(original), hashes_dos_artefatos(saida)
    return DesfechoReuso(
        rodada=rodada_id,
        original=original,
        destino=saida,
        gravada=gravada,
        diferentes=tuple(sorted(k for k in antes.keys() & depois.keys() if antes[k] != depois[k])),
        so_no_original=tuple(sorted(antes.keys() - depois.keys())),
        so_no_reuso=tuple(sorted(depois.keys() - antes.keys())),
    )
