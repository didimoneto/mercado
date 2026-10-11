"""Visão do revisor de uma Rodada (`runs/backtest/<rodada>/revisor/`), pela visibilidade por Split (ADR 0002, RF-37).

- **Treino**: `metricas.json` e `trades.parquet` (cada trade com a Tese, entrada, saída, motivo da saída, resultado,
  MFE/MAE e alvo antes do stop);
- **Validação**: só `metricas.json` (agregados: nenhum trade, execução, evento ou posição individual);
- **Teste**: nada (o diretório `revisor/` não existe, mesmo numa Rodada pedida com `--incluir-teste`).

A visão é montada a partir dos artefatos já gravados da Rodada (cópia dos arquivos permitidos, nunca um filtro sobre
eles): o que não está na lista do Split não chega ao revisor. Regravar a visão apaga a anterior.
"""

from __future__ import annotations

import shutil
from collections.abc import Mapping
from pathlib import Path

from mercado.backtest.splits import NomeSplit

DIR_REVISOR = "revisor"
VISIBILIDADE: Mapping[NomeSplit, tuple[str, ...]] = {
    "treino": ("metricas.json", "trades.parquet"),
    "validacao": ("metricas.json",),
    "teste": (),
}
"""Os artefatos da Rodada que o revisor vê, por Split (lista de permissões)."""


def gravar_visao_revisor(dir_rodada: Path, split: NomeSplit) -> Path | None:
    """Monta `revisor/` em `dir_rodada` com os artefatos permitidos ao revisor no `split` e devolve o caminho (None no
    Teste, que não tem visão). `ValueError` para um Split desconhecido (chamada com um texto qualquer, fora do
    `NomeSplit` que o mypy confere)."""
    if split not in VISIBILIDADE:
        raise ValueError(f"Split desconhecido {split!r} para a visão do revisor; use um de {list(VISIBILIDADE)}")
    destino = dir_rodada / DIR_REVISOR
    if destino.exists():
        shutil.rmtree(destino)
    permitidos = VISIBILIDADE[split]
    if not permitidos:
        return None
    destino.mkdir()
    for nome in permitidos:
        shutil.copyfile(dir_rodada / nome, destino / nome)
    return destino
