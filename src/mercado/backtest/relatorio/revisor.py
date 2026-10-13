"""Visão do revisor de uma Rodada (`<rodada>/revisor/`), pela visibilidade por Split (ADR 0002, RF-37 do backtest;
RF-25 do analista).

Artefatos do motor (`gravar_visao_revisor`, chamada por `persistencia.gravar_rodada` em toda Rodada):

- **Treino**: `metricas.json` e `trades.parquet` (cada trade com a Tese, entrada, saída, motivo da saída, resultado,
  MFE/MAE e alvo antes do stop);
- **Validação**: só `metricas.json` (agregados: nenhum trade, execução, evento ou posição individual);
- **Teste**: nada (o diretório `revisor/` não existe, mesmo numa Rodada pedida com `--incluir-teste`).

Decisões de uma Rodada do analista (`gravar_decisoes_revisor`, chamada pela Rodada do analista depois de os artefatos
do motor estarem gravados, no mesmo `revisor/`):

- **Treino**: os agregados das Decisões (`decisoes.json`) e, por Data de decisão, `decisoes/<D>/` com `decisao.json`
  (se houve Decisão válida), `decisao.md`, `notas_lidas.json` e `snapshot.json` (a referência ao Snapshot: o arquivo
  compactado na Rodada e o sha256 dele, sem o Snapshot);
- **Validação**: só os agregados (`decisoes.json`: contagens de validade e falhas por categoria; nenhuma Decisão, data,
  nota, duração ou uso individual);
- **Teste**: nada.

A visão é montada a partir dos artefatos já gravados da Rodada (cópia dos arquivos permitidos, nunca um filtro sobre
eles): o que não está na lista do Split não chega ao revisor. Regravar a visão apaga a anterior. Este módulo não
conhece o formato do registro das Decisões (`analista.chamar`) nem os modelos da Rodada (`mercado.rodada`): recebe as
pastas, os nomes permitidos e os modelos pydantic a gravar (a referência ao Snapshot e os agregados).
"""

from __future__ import annotations

import shutil
from collections import Counter
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from datetime import date
from pathlib import Path

from pydantic import BaseModel

from mercado.arquivos import gravacao_atomica, texto_json
from mercado.backtest.splits import NomeSplit

DIR_REVISOR = "revisor"
DIR_DECISOES = "decisoes"
ARQUIVO_AGREGADOS = "decisoes.json"
ARQUIVO_REFERENCIA_SNAPSHOT = "snapshot.json"


@dataclass(frozen=True)
class VisaoSplit:
    """O que o revisor vê de uma Rodada num Split (listas de permissões)."""

    motor: tuple[str, ...]
    """Os artefatos do motor (vazio: o Split não tem visão, nem `revisor/`)."""
    decisoes: tuple[str, ...]
    """Os arquivos do registro de cada Decisão (um arquivo da lista que não existe na Decisão, como o `decisao.json`
    de uma "sem novas posições", fica de fora; vazio: nenhuma Decisão individual)."""
    agregados: bool
    """Se o revisor vê os agregados das Decisões (`decisoes.json`)."""


VISIBILIDADE: Mapping[NomeSplit, VisaoSplit] = {
    "treino": VisaoSplit(
        motor=("metricas.json", "trades.parquet"),
        decisoes=("decisao.json", "decisao.md", "notas_lidas.json"),
        agregados=True,
    ),
    "validacao": VisaoSplit(motor=("metricas.json",), decisoes=(), agregados=True),
    "teste": VisaoSplit(motor=(), decisoes=(), agregados=False),
}
"""O que o revisor vê, por Split."""


def _visao(split: NomeSplit) -> VisaoSplit:
    """A visão do `split` (`ValueError` para um Split desconhecido: chamada com um texto qualquer, fora do
    `NomeSplit` que o mypy confere)."""
    if split not in VISIBILIDADE:
        raise ValueError(f"Split desconhecido {split!r} para a visão do revisor; use um de {list(VISIBILIDADE)}")
    return VISIBILIDADE[split]


def _texto_modelo(modelo: BaseModel) -> str:
    return texto_json(modelo.model_dump(mode="json"))


def gravar_visao_revisor(dir_rodada: Path, split: NomeSplit) -> Path | None:
    """Monta `revisor/` em `dir_rodada` com os artefatos permitidos ao revisor no `split` e devolve o caminho (None no
    Teste, que não tem visão). `ValueError` para um Split desconhecido."""
    visao = _visao(split)
    destino = dir_rodada / DIR_REVISOR
    if destino.exists():
        shutil.rmtree(destino)
    if not visao.motor:
        return None
    destino.mkdir()
    for nome in visao.motor:
        shutil.copyfile(dir_rodada / nome, destino / nome)
    return destino


@dataclass(frozen=True)
class DecisaoParaRevisor:
    """Uma Decisão da Rodada do analista: a Data, a pasta do registro e a referência ao Snapshot (um modelo pydantic,
    gravado como `snapshot.json`)."""

    d: date
    registro: Path
    snapshot: BaseModel


def gravar_decisoes_revisor(
    dir_rodada: Path,
    split: NomeSplit,
    decisoes: Sequence[DecisaoParaRevisor],
    agregados: BaseModel,
) -> Path | None:
    """Acrescenta à visão do revisor de `dir_rodada` (já montada por `gravar_visao_revisor`) o que o `split` permite
    das Decisões (ver o módulo) e devolve `revisor/` (None no Teste, que não tem visão). Regrava a parte das Decisões
    (apaga a anterior) numa troca atômica do `revisor/` inteiro: um erro no meio deixa a visão como estava.
    `ValueError` para um Split desconhecido ou uma Data repetida em `decisoes`; `FileNotFoundError` se a visão do
    motor não existe num Split que a tem."""
    visao = _visao(split)
    destino = dir_rodada / DIR_REVISOR
    if not visao.motor:
        return None
    if not destino.is_dir():
        raise FileNotFoundError(f"{destino} não existe: monte antes a visão do motor (gravar_visao_revisor)")
    repetidas = sorted(d for d, n in Counter(x.d for x in decisoes).items() if n > 1)
    if repetidas:
        raise ValueError(f"Decisões repetidas para o revisor (uma por Data): {', '.join(map(str, repetidas))}")
    with gravacao_atomica(destino, copiar_atual=True) as temporario:
        dir_decisoes = temporario / DIR_DECISOES
        if dir_decisoes.exists():
            shutil.rmtree(dir_decisoes)
        (temporario / ARQUIVO_AGREGADOS).unlink(missing_ok=True)
        if visao.agregados:
            (temporario / ARQUIVO_AGREGADOS).write_text(_texto_modelo(agregados), encoding="utf-8")
        if visao.decisoes:
            for decisao in sorted(decisoes, key=lambda x: x.d):
                pasta = dir_decisoes / decisao.d.isoformat()
                pasta.mkdir(parents=True)
                for nome in visao.decisoes:
                    if (decisao.registro / nome).is_file():
                        shutil.copyfile(decisao.registro / nome, pasta / nome)
                (pasta / ARQUIVO_REFERENCIA_SNAPSHOT).write_text(_texto_modelo(decisao.snapshot), encoding="utf-8")
    return destino
