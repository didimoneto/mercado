"""O `Ambiente` de uma Rodada do analista: onde ela lê e grava (os padrões do projeto) e as dependências injetáveis
nos testes. Fica fora de `rodada.modelos` (os contratos em disco) para que eles não dependam do analista, do motor
nem da configuração do projeto; o orquestrador, o fechamento, o par e a CLI tipam com ele daqui."""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

from mercado.analista.chamar import TIMEOUT_DECISAO_S
from mercado.backtest.persistencia import RUNS_BACKTEST
from mercado.config import COPIAS_VAULT_PADRAO, RUNS_PADRAO, VAULT_PADRAO, VERSOES_PADRAO, Config, carregar_config


@dataclass(frozen=True)
class Ambiente:
    """Onde a Rodada lê e grava (padrões do projeto) e as dependências injetáveis nos testes."""

    runs: Path = RUNS_PADRAO
    versoes: Path = VERSOES_PADRAO
    vault: Path = VAULT_PADRAO
    copias: Path = COPIAS_VAULT_PADRAO
    """Cache das cópias do Vault (no mesmo sistema de arquivos que `runs`: o workspace usa hardlinks)."""
    runs_backtest: Path = RUNS_BACKTEST
    """Onde a sanidade do motor é procurada (`metricas.json["suspeita"]`)."""
    cfg_dados: Config | None = None
    repo: Path | None = None
    """Repositório cujo `git status` a guarda de escrita confere durante cada chamada (None: só o `ws/`)."""
    timeout_s: float = TIMEOUT_DECISAO_S

    def dados(self) -> Config:
        return self.cfg_dados if self.cfg_dados is not None else carregar_config()
